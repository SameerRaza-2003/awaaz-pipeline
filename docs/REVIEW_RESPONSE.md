# Response to the review comments: status and plan

Reviewer: Dr. Samana Batool. There are 17 comments.

For each comment this file records:

- **Already in the system:** what the code already does, with where to find it;
- **Gap:** what is still missing;
- **Action:** what we will do, and who does it.

**Status key:**
✅ addressed (needs only to be described in the thesis) ·
🟡 partly addressed ·
⬜ open ·
🧠 AI work (see [WORK_DONE.md](WORK_DONE.md))

---

## Summary

| # | Topic | Status | Kind of work left |
|---|---|---|---|
| 1 | False alarms and fabricated reports | 🟡 | writing; one small addition |
| 2 | Anonymity; what is shared with external LLMs | 🧠🟡 | local tagger + rewriter built and measured; data-flow table still to write |
| 3 | Simulating complaint filing; Pakistani complaint mechanisms | 🟡 | writing; mapping table |
| 4 | Escalation deadline, consent, withdrawal | 🟡 | **code + decisions from you** |
| 5 | Trusted contact unavailable, no internet, location off | 🟡 | **code** |
| 6 | Who does human review, when, how | ✅ | writing |
| 7 | Storage, access, retention, deletion | 🟡 | **code + writing** |
| 8 | 45 FRs → 2–3 per module | ⬜ | thesis document (needs your proposal file) |
| 9 | Chapter 4 figures unreadable | ⬜ | thesis document (needs your figures) |
| 10 | AI contribution | 🧠✅ | done: AwaazBench + 4 trained models (`docs/WORK_DONE.md`) |
| 11 | Justify the multi-agent design | ⬜ | writing + one measurement |
| 12 | Bigger, Urdu / Roman Urdu evaluation set | 🧠✅ | done: 27 / 210 / 64 / 756 agent cases in 3 languages, and Urdu reporting (`docs/URDU_SUPPORT_AND_EVALUATION.md`) |
| 13 | Separate tuning from testing (Fig 4.15) | 🧠✅ | done in method; redraw the figure |
| 14 | Compare models on quality, reliability, latency, cost | 🧠✅ | done: 8 candidates, gates, deepseek-v4.1-flash chosen (`docs/MODEL_SELECTION.md`) |
| 15 | Quantitative evaluation and ablations | 🧠✅ | done: CIs, paired tests, ablations (`docs/COMPONENT_EVALUATION.md`) |
| 16 | End-to-end emergency latency; AI vs deterministic | ⬜ | **measurement script** (no GPU needed) |
| 17 | Prompt injection, hallucination, leakage, failure cases | 🧠🟡 | adversarial split, judge-based hallucination check and leak rates done; failure-case catalogue to write |

---

## 1. False alarms and fabricated reports

> Clarify the basis for holding or escalating unverified complaints to news organisations without
> delaying genuine emergency alerts.

**Already in the system:**

- **Limits per device and per trusted contact:** `abuse/limits.py`.
- **Linking repeat reports of the same event:** `abuse/cases.py`.
- **A Misuse Agent that weighs facts counted by code.** A flagged case is **held for a person at
  `/review`** before it can reach the press: `abuse/review.py`, `workflows/escalation.py`.
- **"Help is never held."** A flag cannot block or delay the emergency alert, location updates or the
  complaint to the authorities.
- **Audit log of every flag and decision:** `audit.py`. Database triggers forbid editing or deleting
  its entries.

**Gap.** There is no measurement that emergencies are never slowed. Comment 16's latency script will
provide that evidence.

**Action:**

- *Writing:* state that the basis for holding is **misuse signals** (flooding, bursts, scripted text,
  advertising), not the truth of the account. Name three stages:
  1. authorities: always filed;
  2. communities: only after the privacy check;
  3. press: only when the deadline has passed unaddressed **and** no misuse flag is open (or a
     reviewer has cleared it).
- *Code:* none needed beyond comment 16.

## 2. Anonymity when the description itself identifies the victim; what goes to external LLMs

**Already in the system:**

- The public text needs the regex scanner **and** an independent LLM privacy review to pass.
- It fails closed: when in doubt, nothing is published, and the complaint to the authorities still
  goes through.
- The police reference is never public, transcripts are purged after sending, and sensitive fields
  are encrypted at rest.

**New (AI work).** The tagger detects **quasi-identifiers**: descriptions that identify someone without
naming them. That is exactly "the description itself reveals the identity". There are also two
settings: `PII_BACKEND=tagger` and `DRAFTING_BACKEND=local`.

**Gap.** There is no clear table of *what is sent to which external provider in each mode*.

**Action:** *writing.* A data-flow table: each agent × each mode (hosted / hybrid / local), listing
what text leaves the machine. Plus the tagger's quasi-identifier results.

## 3. Simulating complaint filing, status updates and verification; Pakistani mechanisms

**Already in the system:**

- A **simulated authorities portal** (`police/`, a separate database and service; `/authorities`)
  where officers move complaints through statuses.
- A **higher-authority oversight** portal (`/oversight`) with automatic status reports, verification
  outcomes and an append-only audit log.
- Every outbound message goes through `dry_run` / `sandbox` / `live` modes.

**Gap.** The real Pakistani channels are not named or mapped, and the validation of the simulation is
not described.

**Action:** *writing.* A table mapping each simulated role to the real mechanism it stands in for:

| Simulated role | Real channels |
|---|---|
| Police complaint | Police helpline 15; provincial complaint cells; Punjab Safe Cities / Virtual Women Police Station |
| Workplace | Ombudsperson under the Protection against Harassment of Women at the Workplace Act 2010: FOSPAH and the provincial ombudspersons |
| Online | FIA Cybercrime Wing (now NCCIA) under PECA 2016 |
| General | Pakistan Citizen's Portal |
| Women's rights | Punjab Women Protection Authority, NCSW; helplines 1043 and 1099 |
| Higher authority | the oversight role: ombudsperson / provincial women's commission |

Validation is the backend tests plus the scripted end-to-end run, with a status transition table.
*We will check the current names of these bodies before submission.*

## 4. Who decides the escalation deadline? Consent before escalation? Withdrawing a complaint?

**Already in the system:**

- The deadline is a system setting (`ESCALATION_DELAY_SECONDS`, 24 hours).
- The survivor can **cancel the news escalation** from her receipt page:
  `POST /api/complaints/{ref}/cancel-escalation`.
- She can withdraw her consent to contact by the higher authority.

**Gaps:**

- **a. Consent is opt-out, not opt-in.** Escalation runs unless she cancels it.
- **b. She cannot choose the deadline.**
- **c. She cannot withdraw the complaint itself** from the authorities.

**Action (code; needs your decisions):**

- **a.** An explicit choice on the review screen before sending: *"If the authorities do not act
  within the deadline, send the anonymised summary to news organisations?"*
- **b.** A deadline she picks: 24 hours, 3 days or 7 days. The default and the allowed range are set
  by policy.
- **c.** "Withdraw my complaint" on the receipt page. It:
  1. marks the complaint WITHDRAWN in the authorities' system;
  2. stops any escalation;
  3. records the withdrawal in the audit log.

## 5. Trusted contact unavailable, no internet, location off

**Already in the system:**

- **Location off.** The alert says "location unavailable" and includes anything she typed about where
  she is (`template_sms`).
- **Several channels at once.** SMS, phone call and Discord all fire together, with a fixed-template
  fallback for each (`ensure_alert_sent`).
- **Delivery status.** Each channel's status is shown in the emergency screen (`Emergency.tsx`).
- **Direct buttons.** `tel:` and `sms:` buttons use the phone's own calling and SMS, which need no
  data connection once the page is open.
- **Helplines.** Local helplines are shown on the danger screen.

**Gaps:**

- **a. Only one trusted contact.** If the call fails or goes unanswered, nothing escalates.
- **b. Delivery is not followed up.** The call's final status (no answer, busy, failed) is not checked
  later.
- **c. No offline fallback.** If the page cannot load, nothing is shown.

**Action (code):**

- **a.** Up to 3 trusted contacts, in order.
- **b.** After the first alert, check delivery after N seconds. If the call was not answered or an SMS
  failed, alert the next contact. If every contact fails, show the helpline 15 button prominently.
- **c.** A small offline page, cached by a service worker, with one-tap call buttons for 15 and the
  trusted contact, and an SMS button.
- **Writing:** a failure-handling table (failure → what happens).

## 6. Who performs human review, when, and how flagged cases are handled

**Already in the system:**

- **Who:** a designated reviewer account (`REVIEWER_USER`).
- **When:** after submission and before press escalation. Only flagged cases, plus cases the Misuse
  Agent could not judge.
- **How:** at `/review` the reviewer clears or keeps holding the case and must give a reason. Every
  decision is in the append-only audit log.
- **Separately:** the higher authority verifies status changes at `/oversight`.

**Action:** *writing* only. A short "human-in-the-loop" section with the three human roles (reviewer,
authority officer, higher authority) and when each acts.

## 7. Storage, access, retention and deletion of sensitive data

**Already in the system:**

- **Encryption at rest (Fernet):** names, accounts, trusted contacts, webhooks.
- **Separation:** complaints live in a separate database behind the authorities service.
- **Purging:** the transcript is purged after sending (`PURGE_TRANSCRIPT`).
- **Time-limited misuse data:** misuse fingerprints are erased after `ABUSE_RETENTION_DAYS` (30).
- **Account deletion:** `DELETE /api/accounts/me`.
- **Audit:** an append-only audit log.

**Gaps:**

- There is no written retention period for complaints, public reports or dispatch logs.
- The survivor has no "delete my case data" option.

**Action:**

- *Code:* retention settings with a scheduled purge, plus a survivor "delete my data" option. It
  erases her session, public text and contact details. The authority's complaint record follows the
  authority's own rules, and that is documented.
- *Writing:* a data inventory table: each kind of data, where it is stored, whether it is encrypted,
  who can access it, how long it is kept, and how it is deleted.

## 8 and 9. FR consolidation; Chapter 4 figures

These are thesis-document work.

**Action:** you share the proposal / SRS document and the Chapter 4 figures. Then I:

- **8:** propose the consolidated FRs (2–3 per module) with an updated traceability matrix;
- **9:** redraw the diagrams as clean vector figures (the repo already has SVG diagrams in
  `docs/assets/`).

## 11. Justify the multi-agent architecture

> Location resolution and sending alerts can be done with conventional programming.

**Honest position.** The reviewer is partly right. In Awaaz, **safety-critical steps are already
deterministic in code**:

- location values are validated against the browser's coordinates;
- recipients are chosen by code;
- every agent has a fixed-template fallback.

Agents are used where language understanding helps: the interview, drafting, privacy reading, misuse
judgement and writing messages.

**Action:**

- *Writing:* a table of each agent → why an LLM (or why not) → its deterministic fallback.
- Concede that the location and alert agents are thin. Either make them plain code with an optional
  phrasing step, or justify them by their measured fallback rate.
- The comment 16 measurement gives the numbers.

## 12–15 and 17. Evaluation (AI work)

See [WORK_DONE.md](WORK_DONE.md).

- AwaazBench has about 11k records in English, Roman Urdu, Urdu and mixed language.
- There are independent dev and test splits, with tuning on dev only (comment 13).
- Models are compared on quality, variance across seeds, latency and cost (comment 14).
- Ablations cover data sources, a learning curve, cross-lingual transfer, and single- versus
  multi-task models (comment 15).
- The adversarial split covers prompt injection, obfuscated numbers, names that are ordinary words,
  Urdu digits and vague reports (comment 17).

**Still to add for comment 17:**

- a **hallucination check** on the generated summaries (facts not in the report);
- a written **failure-case catalogue**.

## 16. End-to-end emergency response time; AI vs deterministic

**Action (code, no GPU needed).** A benchmark script that runs the emergency path many times in
`dry_run` and measures the time from "Yes, I'm in danger" to the alert being dispatched, in three
setups:

1. deterministic only (the agent forced to fail, so templates send);
2. with the hosted Alert Agent;
3. with the agent timing out.

This shows that the deterministic path bounds the worst case. It is the evidence for "AI never delays
the first alert".

---

## Order of work

**Now (no GPU needed):**

1. Comment 16: emergency latency benchmark.
2. Comment 5: backup contacts, delivery follow-up, offline page.
3. Comments 4 and 7: consent, deadline choice, withdrawal, retention and deletion. *Needs your
   decisions first.*
4. Writing: comments 1, 2, 3, 6 and 11.

**Needs your files:** comments 8 and 9.

**After the GPU work:** the comment 10, 12–15 and 17 results write-up.
