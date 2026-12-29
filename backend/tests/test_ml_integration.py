"""The local ML server is optional: each feature uses it when enabled and falls back when it is not."""

import pytest

from app import embeddings, ml_client
from app.config import get_settings
from app.tools import privacy, similarity


class FakeServer:
    """Stands in for ml/awaazbench/serve.py; records every call."""

    def __init__(self, up: bool = True):
        self.up = up
        self.calls: list[str] = []
        self.payloads: list[dict] = []

    async def __call__(self, path, payload):
        self.calls.append(path)
        self.payloads.append(payload)
        if not self.up:
            return None
        if path == "/tag":
            out = []
            for t in payload["texts"]:
                spans = []
                for name, label in (("Imran", "PERSON"), ("Zarnab Textiles", "ORG"), ("12 March", "DATE")):
                    i = t.find(name)
                    if i >= 0:
                        spans.append({"start": i, "end": i + len(name), "label": label, "text": name})
                out.append(spans)
            return {"spans": out}
        if path == "/classify":
            return {"results": [{"harassment_type": "workplace", "harassment_type_confidence": 0.91, "urgency": "ongoing",
                                 "urgency_confidence": 0.8}]}
        if path == "/embed":
            return {"model": "local:e5-ft", "vectors": [[1.0, 0.0] if "work" in t else [0.0, 1.0] for t in payload["texts"]]}
        if path == "/rerank":
            return {"scores": [0.9 if "Workplace" in d else 0.1 for d in payload["docs"]]}
        if path == "/rewrite":
            return {"description": "A woman in Lahore reports that a senior colleague at a private company harassed her."}
        return None


@pytest.fixture
def server(monkeypatch):
    fake = FakeServer()
    monkeypatch.setenv("ML_SERVER_URL", "http://127.0.0.1:8100")
    get_settings.cache_clear()
    monkeypatch.setattr(ml_client, "_post", fake)
    return fake


def use(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()


async def test_everything_is_off_without_a_server_url():
    assert not ml_client.enabled()
    assert await ml_client.tag(["Imran called"]) is None
    assert await ml_client.classify("text") is None


async def test_tagger_backend_finds_identifiers_without_the_hosted_model(monkeypatch, server):
    use(monkeypatch, PII_BACKEND="tagger", PRIVACY_LLM_REVIEW="true")

    async def hosted_must_not_run(*a, **k):
        raise AssertionError("PII_BACKEND=tagger must not send the case to the hosted model")

    monkeypatch.setattr(privacy, "_hosted_identifiers", hosted_must_not_run)
    items = await privacy.extract_identifiers("s1", {"accused": "Imran from Zarnab Textiles", "city_area": "Lahore"}, "")
    assert {"value": "Imran", "kind": "person"} in items
    assert {"value": "Zarnab Textiles", "kind": "org"} in items
    assert not any(i["value"] == "12 March" for i in items)  # dates are not identifiers for the scanner


async def test_full_check_blocks_what_the_tagger_finds_and_allows_dates(monkeypatch, server):
    use(monkeypatch, PII_BACKEND="tagger", PRIVACY_LLM_REVIEW="false")
    res = await privacy.full_check("s1", "A colleague named Imran harassed her at work in Lahore.", [])
    assert not res.clean and res.findings[0]["type"] == "local_tagger"
    ok = await privacy.full_check("s1", "On 12 March a senior colleague harassed her at work in Lahore.", [])
    assert ok.clean


async def test_full_check_fails_closed_when_the_tagger_is_down(monkeypatch, server):
    use(monkeypatch, PII_BACKEND="tagger", PRIVACY_LLM_REVIEW="false")
    server.up = False
    res = await privacy.full_check("s1", "A senior colleague harassed her at work in Lahore.", [])
    assert not res.clean and "unavailable" in res.findings[0]["match"]


async def test_regex_backend_never_calls_the_server(monkeypatch, server):
    use(monkeypatch, PII_BACKEND="regex", PRIVACY_LLM_REVIEW="false")
    res = await privacy.full_check("s1", "A colleague named Imran harassed her.", [])
    assert res.clean and server.calls == []  # the regex scanner alone cannot see a bare first name


async def test_local_embeddings_and_hash_fallback(monkeypatch, server):
    use(monkeypatch, EMBEDDING_PROVIDER="local")
    embeddings.reset_provider()
    name, vecs = await embeddings.embed_with_fallback(["harassed at work"])
    assert name == "local:e5-ft" and vecs == [[1.0, 0.0]]
    server.up = False
    name, _ = await embeddings.embed_with_fallback(["harassed at work"])
    assert name.startswith("hash")
    embeddings.reset_provider()


async def test_thresholds_follow_the_provider(monkeypatch):
    use(monkeypatch, MATCH_THRESHOLD_LOCAL="0.61", MATCH_THRESHOLD_RERANK="0.4")
    assert similarity.effective_threshold([{"provider": "local:e5-ft", "score": 1}]) == 0.61
    assert similarity.effective_threshold([{"provider": "local:e5-ft+rerank", "score": 1}]) == 0.4
    assert similarity.effective_threshold([{"provider": "hash:bow512", "score": 1}]) == get_settings().match_threshold_hash


async def test_rerank_reorders_and_keeps_order_when_unavailable(monkeypatch, server):
    scored = [{"name": "Street Watch", "description": "x", "score": 0.7, "provider": "local:e5-ft"},
              {"name": "Workplace Rights", "description": "y", "score": 0.6, "provider": "local:e5-ft"}]
    out = await similarity.rerank("harassed at work", [dict(s) for s in scored])
    assert out[0]["name"] == "Workplace Rights" and out[0]["provider"].endswith("+rerank")
    server.up = False
    same = await similarity.rerank("harassed at work", [dict(s) for s in scored])
    assert [s["name"] for s in same] == ["Street Watch", "Workplace Rights"]


async def test_classifier_fills_unknown_type_only(monkeypatch, server):
    from app.workflows import report
    use(monkeypatch, CLASSIFY_REPORTS="true")
    rec = {"harassment_type": "other", "incident_summary": "my manager keeps touching me"}
    await report.fill_labels("s1", {"transcript": []}, rec)
    assert rec["harassment_type"] == "workplace" and rec["urgency_estimate"] == "ongoing"
    known = {"harassment_type": "online", "incident_summary": "x"}
    await report.fill_labels("s1", {"transcript": []}, known)
    assert known["harassment_type"] == "online"  # the intake's own answer is never overwritten


def test_local_llm_routing_needs_no_hosted_key(monkeypatch):
    from app import llm
    use(monkeypatch, LOCAL_LLM_AGENTS="intake_agent,drafting_agent", LOCAL_LLM_MODEL="qwen3:14b")
    m = llm.get_chat_model("intake_agent")  # OPENROUTER_API_KEY is empty in tests
    assert m.model_name == "qwen3:14b" and "11434" in str(m.openai_api_base)
    with pytest.raises(llm.LLMNotConfigured):
        llm.get_chat_model("matching_agent")  # not listed: still hosted, and no key is set
    use(monkeypatch, LOCAL_LLM_AGENTS="", MODEL_DEFAULT="local:qwen3:14b")
    assert llm.get_chat_model("alert_agent").model_name == "qwen3:14b"


def test_emergency_agents_never_go_local_by_list(monkeypatch):
    from app import llm
    use(monkeypatch, LOCAL_LLM_AGENTS="*", LOCAL_LLM_MODEL="qwen3:14b", MODEL_DEFAULT="deepseek/deepseek-v4-flash")
    assert llm.model_name_for("intake_agent") == "local:qwen3:14b"
    assert llm.model_name_for("location_agent") == "deepseek/deepseek-v4-flash"
    assert llm.model_name_for("alert_agent") == "deepseek/deepseek-v4-flash"


async def test_local_drafts_use_the_rewriter_and_the_record(monkeypatch, server):
    from app.workflows import report
    rec = {"complainant_name": "Ayesha", "incident_summary": "Imran harassed me at Zarnab Textiles", "city_area": "Lahore"}
    drafts = await report.local_drafts(rec, {"transcript": [{"role": "user", "text": "Imran harassed me"}]}, None)
    assert "Complainant: Ayesha" in drafts["police_text"]
    assert drafts["public_text"].startswith("A woman in Lahore") and drafts["public_clean"] is False
    server.up = False
    held = await report.local_drafts(rec, {"transcript": []}, None)
    assert held["public_text"] == ""  # no rewriter: the public text is held, never sent unchecked


async def test_duplicate_linking_asks_for_the_duplicate_encoder(monkeypatch, server):
    use(monkeypatch, EMBEDDING_PROVIDER="local")
    embeddings.reset_provider()
    provider, _ = await embeddings.embed_with_fallback(["the same story"], kind="duplicate")
    assert provider.startswith("local") and server.payloads[-1]["kind"] == "duplicate"
    embeddings.reset_provider()
