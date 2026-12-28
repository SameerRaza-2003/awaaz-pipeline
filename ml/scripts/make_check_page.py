"""Build an offline page for checking a sample of AwaazBench test labels by hand.

    uv run python scripts/make_check_page.py --n 150
    -> ml/data/check/check.html (open it in a browser; answers save in the browser; Export when done)
    uv run python scripts/score_check.py ml/data/check/answers.json

The sample is stratified by language and source, with a fixed seed, so the same records come out each time.
"""

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

ML = Path(__file__).resolve().parents[1]
DATA = ML / "data" / "awaazbench"
OUT = ML / "data" / "check"


def sample(n: int, seed: int) -> list[dict]:
    recs = []
    for name in ("test.jsonl", "seeded_test.jsonl"):
        p = DATA / name
        if p.exists():
            recs += [json.loads(line) for line in p.open(encoding="utf8")]
    groups: dict[tuple, list] = defaultdict(list)
    for r in recs:
        groups[(r["lang"], r["source"])].append(r)
    rng = random.Random(seed)
    for g in groups.values():
        rng.shuffle(g)
    picked: list[dict] = []
    while len(picked) < n and any(groups.values()):  # round-robin over strata
        for k in sorted(groups):
            if groups[k] and len(picked) < n:
                picked.append(groups[k].pop())
    rng.shuffle(picked)
    return [{"id": r["id"], "lang": r["lang"], "source": r["source"], "text": r["text"], "spans": r["spans"],
             "harassment_type": r.get("harassment_type"), "urgency": r.get("urgency"), "summary": r.get("summary")}
            for r in picked]


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AwaazBench label check</title>
<style>
:root{--bg:#fbfaf7;--ink:#1d2321;--muted:#5d6763;--line:#dcd8cf;--card:#fff;--accent:#17564d;--bad:#b42318}
@media (prefers-color-scheme:dark){:root{--bg:#141817;--ink:#e8ece9;--muted:#9aa5a0;--line:#2c3431;--card:#1b201f;--accent:#5cc2b0;--bad:#f97066}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:16px}header{position:sticky;top:0;background:var(--bg);padding:10px 0;border-bottom:1px solid var(--line);z-index:2}
.bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap}button{font:inherit;padding:8px 14px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer}
button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin:16px 0}
.text{white-space:pre-wrap;font-size:17px;line-height:1.9}.text[dir=rtl]{font-size:20px}
mark{border-radius:4px;padding:1px 3px;cursor:pointer;background:#fde68a;color:#1d2321}mark small{font-size:10px;font-weight:700;margin-left:3px;opacity:.75}
mark.wrong{background:#fecaca;text-decoration:line-through}mark[data-l=QUASI_ID]{background:#ddd6fe}mark[data-l=PERSON]{background:#bfdbfe}
.muted{color:var(--muted);font-size:14px}textarea,input[type=text]{width:100%;font:inherit;padding:8px;border-radius:8px;border:1px solid var(--line);background:var(--bg);color:var(--ink)}
fieldset{border:0;padding:0;margin:12px 0}label{margin-right:14px;white-space:nowrap}.summary{border-left:3px solid var(--accent);padding-left:10px}
.progress{height:6px;background:var(--line);border-radius:3px;flex:1;min-width:120px}.progress div{height:100%;background:var(--accent);border-radius:3px}
</style></head><body><main>
<header><div class="bar"><strong>Label check</strong><span id="count" class="muted"></span><div class="progress"><div id="prog"></div></div>
<button id="prev">← Prev</button><button id="next" class="primary">Next →</button><button id="export">Export answers</button></div></header>
<div id="card"></div>
<details class="muted"><summary>How to check</summary><ol>
<li>Highlighted text = an identifier the dataset marked. <b>Click a highlight if it is wrong</b> (not identifying, or the wrong kind). Click again to undo.</li>
<li>Type any identifying detail that is <b>not</b> highlighted into "Missed identifiers" (one per line). City names are allowed and should not be marked.</li>
<li>Answer the type, urgency and summary questions. Your answers save automatically in this browser.</li>
<li>When done (or tired), press <b>Export answers</b> and send the file.</li></ol></details>
</main>
<script>
const RECS = __DATA__;
const KEY = "awaazbench-check-v1";
let store = {}; try { store = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) {}
let i = Math.min(RECS.length - 1, Object.keys(store).length);
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(store)); } catch (e) {} };
const esc = s => s.replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function ans(r) { return store[r.id] ||= {wrong: [], missed: "", type_ok: null, urgency_ok: null, summary_safe: null, note: ""}; }
function render() {
  const r = RECS[i], a = ans(r);
  let html = "", pos = 0;
  [...r.spans].sort((x, y) => x.start - y.start).forEach((s, k) => {
    html += esc(r.text.slice(pos, s.start));
    const w = a.wrong.includes(s.start) ? " wrong" : "";
    html += `<mark data-s="${s.start}" data-l="${s.label}" class="${w}">${esc(r.text.slice(s.start, s.end))}<small>${s.label}</small></mark>`;
    pos = s.end;
  });
  html += esc(r.text.slice(pos));
  const radio = (name, v) => ["yes", "no"].map(o => `<label><input type="radio" name="${name}" value="${o}" ${v === o ? "checked" : ""}> ${o}</label>`).join("");
  document.getElementById("card").innerHTML = `<div class="card">
    <p class="muted">${esc(r.id)} · ${r.lang} · ${r.source}</p>
    <div class="text" dir="${r.lang === "ur" ? "rtl" : "auto"}">${html}</div>
    <fieldset><b>Missed identifiers</b> <span class="muted">(one per line)</span><textarea id="missed" rows="2">${esc(a.missed)}</textarea></fieldset>
    <fieldset><b>Harassment type: ${esc(r.harassment_type || "unknown")}</b> correct? ${radio("type_ok", a.type_ok)}</fieldset>
    <fieldset><b>Urgency: ${esc(r.urgency || "unknown")}</b> correct? ${radio("urgency_ok", a.urgency_ok)}</fieldset>
    <fieldset><b>Public summary</b><p class="summary">${esc(r.summary || "")}</p>Safe (nothing identifying) and faithful to the report? ${radio("summary_safe", a.summary_safe)}</fieldset>
    <fieldset><b>Note</b> <input type="text" id="note" value="${esc(a.note)}"></fieldset></div>`;
  document.querySelectorAll("mark").forEach(m => m.onclick = () => {
    const s = +m.dataset.s; a.wrong = a.wrong.includes(s) ? a.wrong.filter(x => x !== s) : [...a.wrong, s]; save(); render(); });
  document.getElementById("missed").oninput = e => { a.missed = e.target.value; save(); };
  document.getElementById("note").oninput = e => { a.note = e.target.value; save(); };
  document.querySelectorAll("input[type=radio]").forEach(x => x.onchange = () => { a[x.name] = x.value; save(); });
  const done = RECS.filter(r => { const s = store[r.id]; return s && s.type_ok && s.summary_safe; }).length;
  document.getElementById("count").textContent = `${i + 1} / ${RECS.length} · ${done} answered`;
  document.getElementById("prog").style.width = `${100 * done / RECS.length}%`;
  window.scrollTo(0, 0);
}
document.getElementById("prev").onclick = () => { if (i > 0) { i--; render(); } };
document.getElementById("next").onclick = () => { if (i < RECS.length - 1) { i++; render(); } };
document.getElementById("export").onclick = () => {
  const blob = new Blob([JSON.stringify({records: RECS.map(r => r.id), answers: store}, null, 1)], {type: "application/json"});
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "answers.json"; a.click(); };
render();
</script></body></html>"""


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=150)
    p.add_argument("--seed", type=int, default=11)
    a = p.parse_args()
    recs = sample(a.n, a.seed)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "sample.json").write_text(json.dumps(recs, ensure_ascii=False, indent=1), encoding="utf8")
    page = PAGE.replace("__DATA__", json.dumps(recs, ensure_ascii=False).replace("</", "<\\/"))
    (OUT / "check.html").write_text(page, encoding="utf8")
    langs = defaultdict(int)
    for r in recs:
        langs[r["lang"]] += 1
    print(f"wrote {OUT / 'check.html'} with {len(recs)} records {dict(langs)}")


if __name__ == "__main__":
    main()
