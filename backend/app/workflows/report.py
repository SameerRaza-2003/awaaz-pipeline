"""Report workflow (deterministic): intake -> drafting -> survivor review -> police + communities in parallel."""

import asyncio
import json
import secrets
from collections import defaultdict
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from sqlalchemy import select

from app import language, ml_client
from app.abuse import cases, limits, review
from app.agents.drafting import drafting_agent
from app.agents.gmail import EMAIL_KIND, gmail_agent, template_email
from app.agents.intake import MAX_TURNS, build_record, fallback_turn, intake_agent
from app.agents.matching import matching_agent
from app.agents.police_agents import police_dispatch_agent, submit_complaint
from app.agents.runner import AgentFailed, runner, wrap_data
from app.config import get_settings, normalize_recipient
from app.db import DispatchLog, PublicReport, SessionLocal
from app.events import bus
from app.outbound import guard
from app.police import client as police_client
from app.sessions import get_session, load_state, purge_state, save_state, set_phase
from app.tools import privacy, similarity
from app.tools.pii import entities_from_record, scan
from app.workflows import escalation
from app.workflows.emergency import spawn

LANG_NAME = {"en": "English", "roman_ur": "Roman Urdu (Urdu in Latin letters)", "ur": "Urdu script"}

_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


CLOSING = (
    "Thank you. You are not alone, and you can come back any time. If you ever feel unsafe, press "
    "\"Yes\" on the danger question to alert your trusted contact. Pakistan: Police 15, Rescue 1122, "
    "Ministry of Human Rights helpline 1099, Madadgaar helpline 1098."
)


TOO_MANY_REPORTS = (
    "Several reports were started from this device recently, so a new one cannot be started right now. Please try again later. "
    "If you are in danger, Get help now always works, and you can call the Police on 15 or the Human Rights helpline on 1099."
)
TOO_MANY_MESSAGES = "Too many messages were sent in a short time. Please wait a little and send this one again."


class FlowError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def new_public_ref() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "AWZ-" + "".join(secrets.choice(alphabet) for _ in range(8))


async def start(session_id: str, wants_report: bool) -> dict[str, Any]:
    sess = await get_session(session_id)
    if not wants_report:
        await set_phase(session_id, "closed")
        await bus.publish(session_id, "status", node="danger_gate", data={"message": "No report requested", "closing": CLOSING})
        return {"phase": "closed", "message": CLOSING}
    async with _locks[session_id]:
        state = await load_state(session_id)
        if state.get("transcript"):
            return {"phase": sess.phase, "message": state["transcript"][-1]["text"]}
        # The only place a report can be refused: before she has written anything, never once it is ready to send.
        key = await limits.session_key(session_id)
        if await limits.reached("report_submit", key) or not await limits.allow("report_start", key):
            raise FlowError(429, TOO_MANY_REPORTS)
        greeting = language.GREETING
        state = {
            "transcript": [{"role": "assistant", "text": greeting}],
            "slots": {"country": sess.country if sess else get_settings().default_country},
            "turns": 0,
            "default_country": sess.country if sess else get_settings().default_country,
        }
        await save_state(session_id, state)
        await set_phase(session_id, "intake")
    await bus.publish(session_id, "workflow.start", node="intake_agent", data={"workflow": "report"})
    await bus.publish(session_id, "step", node="intake_agent", data={"status": "waiting", "message": "Interview started"})
    return {"phase": "intake", "message": greeting}


def _history(transcript: list[dict], note: str | None) -> list[BaseMessage]:
    msgs: list[BaseMessage] = []
    for i, m in enumerate(transcript):
        if m["role"] == "user":
            content = wrap_data("survivor_message", m["text"])
            if note and i == len(transcript) - 1:
                content += f"\n\n[App note: {note}]"
            msgs.append(HumanMessage(content=content))
        else:
            msgs.append(AIMessage(content=m["text"]))
    if msgs and isinstance(msgs[0], AIMessage):
        msgs.insert(0, HumanMessage(content="[App note: the survivor chose to report a case. You greeted her.]"))
    return msgs


async def message(session_id: str, text: str) -> dict[str, Any]:
    text = text.strip()
    if not text:
        raise FlowError(422, "empty message")
    if not await limits.allow("message", await limits.session_key(session_id)):
        raise FlowError(429, TOO_MANY_MESSAGES)
    async with _locks[session_id]:
        sess = await get_session(session_id)
        if sess is None or sess.phase != "intake":
            raise FlowError(409, f"not in intake (phase={sess.phase if sess else None})")
        state = await load_state(session_id)
        state.setdefault("transcript", []).append({"role": "user", "text": text})
        state["turns"] = state.get("turns", 0) + 1
        lang = language.follow(state, text)
        note = f"her language is {LANG_NAME[lang]}; reply in {LANG_NAME[lang]}."
        if state["turns"] >= MAX_TURNS:
            note += " Turn limit reached: call finalize_intake now with what exists, then tell her drafts are being prepared."
        reply = None
        try:
            if state.get("fallback_q") is not None:
                raise AgentFailed("deterministic interview already in progress")
            res = await runner.run(intake_agent, session_id=session_id, messages=_history(state["transcript"], note), state=state)
            for m in reversed(res.messages):
                if isinstance(m, AIMessage) and not m.tool_calls and m.content:
                    reply = m.content if isinstance(m.content, str) else str(m.content)
                    break
            if reply:
                trimmed = language.one_question(reply)
                if trimmed != reply:  # counted, so the model's own adherence stays measurable
                    state["style_guard_trims"] = state.get("style_guard_trims", 0) + 1
                    reply = trimmed
        except AgentFailed:
            if not state.get("final"):
                reply = fallback_turn(state, text, lang)
                if reply is None:
                    state["record"] = build_record(state.get("slots", {}), state.get("default_country", "PK")).model_dump()
                    state["final"] = True
                await bus.publish(session_id, "step", node="intake_agent", data={"fallback": True, "message": "Intake Agent unavailable; asking fixed questions"})
        if not state.get("final") and state["turns"] >= MAX_TURNS + 2 and state.get("fallback_q") is None:
            # Deterministic stop: move on with what exists.
            state["record"] = build_record(state.get("slots", {}), state.get("default_country", "PK")).model_dump()
            state["final"] = True
            await bus.publish(session_id, "step", node="intake_agent", data={"message": "Turn limit reached; intake finalized by the app"})
        if not reply:
            reply = language.MESSAGES["preparing" if state.get("final") else "trouble"][lang]
        state["transcript"].append({"role": "assistant", "text": reply})
        danger = bool(state.pop("danger", False))
        if danger:
            await bus.publish(session_id, "status", node="intake_agent", data={"danger_suspected": True, "message": "The Intake Agent noticed possible immediate danger"})
        finalized = bool(state.get("final"))
        await save_state(session_id, state)
        if finalized:
            await set_phase(session_id, "drafting")
            await bus.publish(session_id, "step", node="intake_agent", data={"status": "done", "message": "Intake complete"})
            spawn(run_drafting(session_id))
    return {"reply": reply, "finalized": finalized, "danger_suspected": danger}


async def case_entities(session_id: str, state: dict[str, Any], record: dict[str, Any]) -> list[dict[str, str]]:
    """Known identifying details of this case: the explicit slots plus everything the privacy model finds."""
    if state.get("entities"):
        return state["entities"]
    slots = {**state.get("slots", {}), **record}
    ents = [{"value": e.value, "kind": e.kind} for e in entities_from_record(slots)]
    said = "\n".join(m["text"] for m in state.get("transcript", []) if m["role"] == "user")
    for item in await privacy.extract_identifiers(session_id, record, said):
        if item not in ents:
            ents.append(item)
    return ents


def police_template(rec: dict[str, Any]) -> str:
    lines = ["COMPLAINT STATEMENT (prepared from the complainant's account)", ""]
    labels = [
        ("complainant_name", "Complainant"), ("complainant_contact", "Contact"), ("complainant_address", "Address"),
        ("date_time", "Date/time of incident"), ("city_area", "Location"), ("country", "Country"),
        ("harassment_type", "Type of harassment"), ("institution_involved", "Institution"), ("accused", "Accused"),
        ("witnesses", "Witnesses"), ("evidence_available", "Evidence available"), ("prior_reports", "Prior reports"),
    ]
    for k, label in labels:
        if rec.get(k):
            lines.append(f"{label}: {rec[k]}")
    lines += ["", "Account:", rec.get("incident_summary") or "Not provided"]
    return "\n".join(lines)


def survivor_words(state: dict[str, Any], record: dict[str, Any]) -> str:
    said = "\n".join(m["text"] for m in state.get("transcript", []) if m["role"] == "user")
    return said.strip() or str(record.get("incident_summary") or "")


async def fill_labels(session_id: str, state: dict[str, Any], record: dict[str, Any]) -> None:
    """Local classifier fills the harassment type when intake left it unknown, and estimates urgency."""
    text = survivor_words(state, record)
    if not text or not get_settings().classify_reports:
        return
    res = await ml_client.classify(text)
    if res is None:
        return
    confident = res.get("harassment_type_confidence", 0) >= get_settings().classify_min_confidence
    if record.get("harassment_type") in (None, "", "other") and confident:
        record["harassment_type"] = res["harassment_type"]
    record["urgency_estimate"] = res.get("urgency")
    await bus.publish(session_id, "step", node="report_classifier",
                      data={"harassment_type": record.get("harassment_type"), "urgency_estimate": res.get("urgency")})


async def local_drafts(record: dict[str, Any], state: dict[str, Any], lock_police: str | None) -> dict[str, Any]:
    """DRAFTING_BACKEND=local: police text from the record, public text from the local rewriter.

    The case is not sent to a hosted model for drafting. The public text still goes through the final gate
    (scanner, local tagger, LLM review if enabled) before it can be published.
    """
    public = await ml_client.rewrite(survivor_words(state, record)) or ""
    return {"police_text": lock_police or police_template(record), "public_text": public, "public_clean": False,
            "pii_findings": []}


async def run_drafting(session_id: str, instruction: str | None = None, target: str | None = None) -> dict[str, Any]:
    async with _locks[session_id]:
        state = await load_state(session_id)
    record = state.get("record") or build_record(state.get("slots", {}), state.get("default_country", "PK")).model_dump()
    if not state.get("record"):
        await fill_labels(session_id, state, record)
    ents = await case_entities(session_id, state, record)
    previous = state.get("drafts")
    work: dict[str, Any] = {"entities": ents}
    if previous and target == "public":
        work["lock_police"] = previous["police_text"]  # survivor's police text stays as is
    data = f"case_record: {json.dumps(record, ensure_ascii=False)}"
    if previous and instruction:
        data += f"\ncurrent_police_text: {previous['police_text']}\ncurrent_public_text: {previous['public_text']}"
        data += f"\nrevision_target: {target}\nsurvivor_revision_request: {instruction}"
    ask = "Write both drafts." if not instruction else f"Revise the {target} draft as the survivor requested; keep the other unchanged."
    await bus.publish(session_id, "step", node="drafting_agent", data={"status": "running", "revision": bool(instruction)})
    if get_settings().drafting_backend == "local" and not instruction:
        # Revisions follow a free-text request, which the local rewriter is not trained for: they use the agent.
        work["drafts"] = await local_drafts(record, state, work.get("lock_police"))
        if not work["drafts"]["public_text"]:
            await bus.publish(session_id, "step", node="drafting_agent", data={"fallback": True, "message": "Local rewriter unavailable; public text held"})
    else:
        try:
            await runner.run(drafting_agent, session_id=session_id, messages=f"{ask}\n{wrap_data('data', data)}", state=work)
        except AgentFailed:
            pass
    drafts = work.get("drafts")
    if drafts is None:
        police_text = previous["police_text"] if previous else police_template(record)
        drafts = {"police_text": police_text, "public_text": previous["public_text"] if previous else "", "public_clean": bool(previous and previous.get("public_clean")), "pii_findings": []}
        if not drafts["public_clean"] and work.get("scanned_public"):
            # The agent wrote a public text but never saved it. Use it; it still has to pass the scanner and the privacy review below.
            drafts["public_text"] = work["scanned_public"]
        await bus.publish(session_id, "step", node="drafting_agent", data={"fallback": True, "message": "Drafting Agent failed; authorities text built from the record"})
    if target == "police" and previous:
        # A police-only revision never changes the approved public text.
        drafts["public_text"], drafts["public_clean"], drafts["pii_findings"] = previous["public_text"], previous.get("public_clean", False), previous.get("pii_findings", [])
    # Final gate: the scanner always re-runs; the LLM review only re-runs if this exact text was not reviewed by save_drafts.
    text = drafts["public_text"]
    if not text:
        check = None
    elif work.get("reviewed_text") == text or (target == "police" and previous and previous.get("public_clean")):
        check = scan(text, ents)
    else:
        check = await privacy.full_check(session_id, text, ents)
    drafts["public_clean"] = bool(check and check.clean)
    drafts["pii_findings"] = check.findings if check else []
    async with _locks[session_id]:
        state = await load_state(session_id)
        state["drafts"] = drafts
        state["record"] = record
        state["entities"] = ents
        await save_state(session_id, state)
        await set_phase(session_id, "review")
    await bus.publish(
        session_id,
        "status",
        node="drafting_agent",
        data={
            "drafts_ready": True,
            "public_clean": drafts["public_clean"],
            "public_on_hold": not drafts["public_clean"],
            "pii_findings": [{"type": f["type"]} for f in drafts["pii_findings"]],
        },
    )
    await bus.publish(session_id, "step", node="user_review", data={"status": "waiting", "message": "Waiting for the survivor to review and press Send"})
    return drafts


async def revise(session_id: str, target: str, instruction: str) -> None:
    sess = await get_session(session_id)
    if sess is None or sess.phase != "review":
        raise FlowError(409, "drafts are not ready for review")
    if not await limits.allow("message", await limits.session_key(session_id)):
        raise FlowError(429, TOO_MANY_MESSAGES)
    await set_phase(session_id, "drafting")
    spawn(run_drafting(session_id, instruction=instruction, target=target))


async def confirm(session_id: str, police_text: str | None, public_text: str | None, oversight_contact: dict[str, str] | None = None) -> dict[str, Any]:
    async with _locks[session_id]:
        sess = await get_session(session_id)
        if sess is None or sess.phase != "review":
            raise FlowError(409, "nothing to confirm")
        state = await load_state(session_id)
        drafts = state.get("drafts")
        if not drafts:
            raise FlowError(409, "no drafts")
        record = state["record"]
        ents = state.get("entities") or [{"value": e.value, "kind": e.kind} for e in entities_from_record({**state.get("slots", {}), **record})]
        final_police = (police_text or drafts["police_text"]).strip()
        final_public = (public_text if public_text is not None else drafts["public_text"]).strip()
        edited = public_text is not None and final_public != drafts["public_text"].strip()
        if not final_public:
            check = None
        elif edited:
            check = await privacy.full_check(session_id, final_public, ents)  # survivor's own edit: both checks again
        else:
            check = scan(final_public, ents) if drafts.get("public_clean") else None
        public_clean = bool(check and check.clean)
        if edited and not public_clean:
            raise FlowError(422, "Your edited public text contains personal information: " + ", ".join(sorted({f["type"] for f in check.findings})) if check else "empty public text")
        public_ref = new_public_ref()
        country = record.get("country") or sess.country
        async with SessionLocal() as db:
            db.add(PublicReport(public_ref=public_ref, session_id=session_id, country=country,
                                public_text=final_public if public_clean else "", public_clean=public_clean))
            await db.commit()
        await limits.record("report_submit", await limits.session_key(session_id))  # counted, never refused here
        await set_phase(session_id, "sending")
    await bus.publish(session_id, "step", node="user_review", data={"status": "done", "public_ref": public_ref, "public_clean": public_clean})
    work = {
        "public_ref": public_ref,
        "police_text": final_police,
        "public_text": final_public if public_clean else "",
        "public_clean": public_clean,
        "record": record,
        "country": country,
        "entities": ents,
        "oversight_contact": oversight_contact,  # only passed on to the authorities service, never stored or logged here
    }
    spawn(dispatch_all(session_id, work))
    # On its own task: filing with the authorities never waits for, or depends on, the abuse safeguards.
    spawn(review.screen(public_ref, session_id, record, messages=state.get("turns", 0)))
    return {"public_ref": public_ref, "public_clean": public_clean}


async def dispatch_all(session_id: str, work: dict[str, Any]) -> dict[str, Any]:
    receipt: dict[str, Any] = {"public_ref": work["public_ref"], "public_clean": work["public_clean"]}
    try:
        police_res, community_res, authority_res = await asyncio.gather(
            police_branch(session_id, work), community_branch(session_id, work), authority_branch(session_id, work),
            return_exceptions=True,
        )
        if isinstance(police_res, BaseException):
            await bus.publish(session_id, "error", node="police_dispatch_agent", data={"message": f"Authorities submission failed: {police_res}"})
            police_res = {"police_submitted": False}
        if isinstance(community_res, BaseException):
            await bus.publish(session_id, "error", node="gmail_communities", data={"message": f"Community outreach failed: {community_res}"})
            community_res = {"communities": []}
        if isinstance(authority_res, BaseException):
            await bus.publish(session_id, "error", node="gmail_authority", data={"message": f"Communities email failed: {authority_res}"})
            authority_res = {"authority": None}
        receipt.update(police_res)
        receipt.update(community_res)
        receipt.update(authority_res)
        receipt["oversight_contact_shared"] = bool(work.get("oversight_contact") and receipt.get("police_submitted"))
        receipt.pop("police_ref", None)  # the survivor receipt never needs the police reference
        await bus.publish(session_id, "workflow.end", node="gmail_communities", data={"workflow": "report", "receipt": receipt})
    finally:
        await finish_session(session_id, receipt)
    return receipt


async def police_branch(session_id: str, work: dict[str, Any]) -> dict[str, Any]:
    state = {k: work[k] for k in ("public_ref", "police_text", "record", "country", "oversight_contact")}
    data = wrap_data("data", f"city: {work['record'].get('city_area')}\ncountry: {work['country']}\nharassment_type: {work['record'].get('harassment_type')}")
    try:
        await runner.run(police_dispatch_agent, session_id=session_id, messages=f"Submit this complaint.\n{data}", state=state)
    except AgentFailed:
        await bus.publish(session_id, "step", node="police_dispatch_agent", data={"fallback": True, "message": "Submitting directly"})
    if not state.get("police_ref"):
        await submit_complaint(state)  # deterministic fallback, idempotent on public_ref
    async with SessionLocal() as db:
        row = await db.get(PublicReport, work["public_ref"])
        row.police_ref = state["police_ref"]
        await db.commit()
    due = None
    if work["public_clean"]:
        due = await escalation.create_job(work["public_ref"])
        await bus.publish(session_id, "step", node="escalation_timer", data={"status": "waiting", "due_at": due.isoformat(), "public_ref": work["public_ref"]})
    else:
        await bus.publish(session_id, "step", node="escalation_timer", data={"status": "skipped", "message": "Public report on hold: no news escalation"})
    return {"police_submitted": True, "submitted_at": state.get("submitted_at"), "escalation_due_at": due.isoformat() if due else None}


async def community_branch(session_id: str, work: dict[str, Any]) -> dict[str, Any]:
    if not work["public_clean"]:
        msg = "Public report on hold: the privacy check could not confirm it is free of personal information. Nothing was sent to communities."
        for node in ("matching_agent", "gmail_communities"):
            await bus.publish(session_id, "step", node=node, data={"status": "skipped", "message": msg})
        return {"communities": [], "public_on_hold": True}

    m_state = {"public_text": work["public_text"], "country": work["country"]}
    reasons: dict[int, str] = {}
    try:
        res = await runner.run(
            matching_agent,
            session_id=session_id,
            messages=f"Match this case.\n{wrap_data('data', 'country: ' + work['country'] + chr(10) + 'public_text: ' + work['public_text'])}",
            state=m_state,
        )
        reasons = {r.community_id: r.reason for r in res.output.recipients}
    except AgentFailed:
        await bus.publish(session_id, "step", node="matching_agent", data={"fallback": True, "message": "Matching directly by similarity"})
    if "selected" not in m_state:
        m_state["scores"] = await similarity.score_communities(work["public_text"], work["country"])
        m_state["selected"] = similarity.select_recipients(m_state["scores"])
    selected = [
        {**c, "reason": reasons.get(c["community_id"]) or f"Similarity {c['score']:.2f} to the community's focus"}
        for c in m_state["selected"]
    ]
    await bus.publish(
        session_id,
        "status",
        node="matching_agent",
        data={
            "threshold": similarity.effective_threshold(m_state.get("scores", [])),
            "scores": [{"name": c["name"], "score": c["score"]} for c in m_state.get("scores", [])],
            "selected": [{"name": c["name"], "score": c["score"], "reason": c["reason"]} for c in selected],
        },
    )
    if not selected:
        await bus.publish(session_id, "step", node="gmail_communities", data={"status": "skipped", "message": "No community matched"})
        return {"communities": [], "no_match": True}

    results = await send_emails(session_id, "communities", work, [{"name": c["name"], "email": c["email"]} for c in selected])
    by_email = {r["to"]: r for r in results}
    return {
        "communities": [
            {"name": c["name"], "score": c["score"], "reason": c["reason"], "status": by_email.get(normalize_recipient(c["email"]), {}).get("status", "unknown")}
            for c in selected
        ]
    }


async def authority_branch(session_id: str, work: dict[str, Any]) -> dict[str, Any]:
    """Social-media-post version of the approved public text, sent to the (demo) authority inbox."""
    if not work["public_clean"]:
        await bus.publish(session_id, "step", node="gmail_authority", data={"status": "skipped", "message": "Public report on hold: nothing sent to the communities"})
        return {"authority": None}
    to = get_settings().authority_recipient
    if not to:
        await bus.publish(session_id, "step", node="gmail_authority", data={"status": "skipped", "message": "No communities email configured (AUTHORITY_EMAIL)"})
        return {"authority": None}
    results = await send_emails(session_id, "authority", work, [{"name": "Authority (demo)", "email": to}])
    status = next((r["status"] for r in results if r["to"] == to), "unknown")
    return {"authority": {"name": "Authority (demo)", "status": status}}


async def send_emails(session_id: str, mode: str, work: dict[str, Any], recipients: list[dict], filed_on: str | None = None) -> list[dict]:
    """Gmail Agent, then a deterministic gap-filler so every approved recipient gets exactly one email."""
    state = {
        "mode": mode,
        "public_ref": work["public_ref"],
        "public_text": work["public_text"],
        "entities": work.get("entities", []),
        "recipients": recipients,
        "note": work.get("note"),
        "police_ref": work.get("police_ref"),
        "reply_to": get_settings().email_reply_to or get_settings().smtp_user or "reply@awaaz.example",
    }
    lines = "\n".join(f"- {r['name']} <{r['email']}>" for r in recipients)
    data = f"public_ref: {work['public_ref']}\nrecipients:\n{lines}\npublic_description:\n{work['public_text']}"
    if filed_on:
        data += f"\nfiled_on: {filed_on}"
    spec = gmail_agent(mode)
    try:
        await runner.run(spec, session_id=session_id, messages=f"Send the {mode} emails.\n{wrap_data('data', data)}", state=state,
                         also=(("system",) if mode == "news" else ()),
                         timeout_s=max(get_settings().agent_timeout_s, 30.0 * len(recipients)))
    except AgentFailed:
        await bus.publish(session_id, "step", node=spec.node, data={"fallback": True, "message": "Sending with the fixed template"})
    kind = EMAIL_KIND[mode]
    async with SessionLocal() as db:
        rows = (await db.scalars(select(DispatchLog).where(DispatchLog.public_ref == work["public_ref"], DispatchLog.kind == kind))).all()
    done = {r.recipient for r in rows if r.status in ("sent", "dry_run", "blocked", "skipped", "pending")}
    subject, body = template_email(mode, work["public_ref"], work["public_text"], filed_on)
    body = cases.with_note(body, work.get("note"))
    for r in recipients:
        to = normalize_recipient(r["email"])
        if to not in done:
            await guard.dispatch(kind=kind, key=work["public_ref"], recipient=to, session_id=session_id,
                                 payload={"subject": subject, "body": body}, agent="fallback", node=spec.node)
    async with SessionLocal() as db:
        rows = (await db.scalars(select(DispatchLog).where(DispatchLog.public_ref == work["public_ref"], DispatchLog.kind == kind))).all()
    return [{"to": r.recipient, "status": r.status, "message_id": r.provider_id} for r in rows]


async def finish_session(session_id: str, receipt: dict[str, Any]) -> None:
    await set_phase(session_id, "sent")
    if get_settings().purge_transcript:
        await purge_state(session_id, keep={"receipt": receipt})
        await bus.redact_session(session_id, ("intake_agent", "drafting_agent", "police_dispatch_agent"))
        await bus.publish(session_id, "status", node="user_review", data={"message": "Transcript purged from this device's session", "purged": True})
    else:
        state = await load_state(session_id)
        state["receipt"] = receipt
        await save_state(session_id, state)
    await bus.publish(session_id, "status", node="gmail_communities", data={"receipt": receipt})


async def withdraw_contact(session_id: str) -> None:
    """She no longer wants a higher authority to be able to contact her."""
    async with _locks[session_id]:
        state = await load_state(session_id)
        receipt = state.get("receipt") or {}
        if not receipt.get("oversight_contact_shared"):
            raise FlowError(409, "no contact details are shared")
        await police_client.withdraw_oversight_contact(receipt["public_ref"])
        receipt["oversight_contact_shared"] = False
        await save_state(session_id, state)
