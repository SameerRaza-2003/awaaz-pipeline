# Model gateway

The model gateway lets staff choose, while Awaaz is running, which model serves each AI task: a hosted
LLM, a local LLM, one of our trained models, or the original rule-based method. Before the gateway, each
choice was a separate `.env` setting that needed a server restart.

- **Page:** `/gateway` (for example `https://localhost:3000/gateway`). Sign in with the reviewer account.
- **Code:**
  - `backend/app/gateway.py`: the logic;
  - `backend/app/api/gateway.py`: the API;
  - `frontend/app/gateway/page.tsx`: the page.
- **Tests:**
  - `backend/tests/test_gateway.py`: 8 tests;
  - a live end-to-end check through the running app (results below).

---

## 1. Why it exists

The AI work produced trained models that beat the original components:

- **Identifiers:** the tagger misses 7.9% of identifiers, against 85.1% for regex.
- **Matching:** the fine-tuned encoder scores nDCG@5 0.81, against 0.42.
- **Public summaries:** the local rewriter leaves 1.7% of identifiers, against 15.5% for the hosted LLM.

Some choices are trade-offs, so the gateway makes them easy to switch:

- **Faithfulness vs privacy:** the hosted LLM writes more faithful summaries (judge score 3.32 against
  2.92), while the local rewriter keeps the story on the machine.
- **Speed and reliability vs privacy:** the local Qwen3-14B is slower (39 s per step against 3 s) and
  fails some tool calls, but no text leaves the machine.

The gateway lets the operator pick per task and see the evidence for each choice. It also lets the
project be demonstrated in each configuration without editing files.

## 2. What can be chosen

| Group | Setting | Options | Measured evidence shown on the page |
|---|---|---|---|
| Trained models | Trained-model server | address of `ml/awaazbench/serve.py` (empty = all trained models off) | – |
| Privacy | Finding identifying details | Regex scanner / Trained tagger (local) / Tagger + hosted LLM | Regex misses 85.1%; tagger misses 7.9% |
| Privacy | LLM second read of the public text | on / off | – |
| Public summary | Writing the public summary | Drafting Agent (hosted) / Trained rewriter (local) | Hosted: 15.5% identifiers left, faithfulness 3.32; local: 1.7%, faithfulness 2.92 |
| Classifier | Fill harassment type and urgency | on / off | Real stories macro-F1 0.80 vs 0.68 (TF-IDF) |
| Classifier | Minimum confidence | 0.50–0.99 (default 0.90) | 94.5% accurate on real test stories, 95.4% filled |
| Matching | Matching and duplicate model | bge-m3 (hosted) / Fine-tuned encoders (local) / MiniLM / Hashing | nDCG@5 0.42 / 0.81 / 0.27 / 0.31 |
| Matching | Rerank communities | on / off | Selection F1 0.756 → 0.936 on known communities |
| Agents | Hosted model | any OpenRouter model id | – |
| Agents | Hosted drafting model | any OpenRouter model id, or empty for the hosted model | – |
| Agents | Local model | any Ollama model (the page lists the installed ones) | – |
| Agents | Agents on the local model | Hosted / Local per agent (11 agents) | Local Qwen3-14B: 6/9 tool calls, 39 s per step |

### Presets

| Preset | What it sets | When to use it |
|---|---|---|
| **Original** | Regex scanner, hosted drafting, no classifier, hosted embeddings, all agents hosted | The system as it was before the AI work; useful for comparisons |
| **Trained models** (recommended) | Trained tagger, classifier and fine-tuned encoders; drafting and agents stay hosted | Best measured results with the most reliable agents |
| **Private** | Trained tagger, local rewriter, classifier, local encoders; intake, privacy and misuse agents on the local LLM | When the survivor's story should stay on the machine as far as possible; slower and less reliable |

The Trained and Private presets fill in the ML server address (`http://127.0.0.1:8100`) if it is empty.

## 3. How it works

```
 Staff on /gateway ──► PUT /api/gateway ──► validate every value ──► save in database (gateway_settings)
                                                     │                     │
                                       422 + field errors           audit log entry per change
                                       (nothing changes)                    │
                                                                            ▼
                                       config.set_overrides(...) ──► get_settings() returns .env + overrides
                                                                            │
                         every agent, privacy check, classifier and matcher reads get_settings() on each request
```

1. **Overrides on top of `.env`.** `.env` stays the default. A gateway choice overrides it until it is
   reset. `config.get_settings()` returns `.env` plus the overrides, so all existing code follows the
   gateway with no changes at the call sites.
2. **Validation.** Every value is checked against the setting's type and allowed options:
   - numbers must fall within their range;
   - agent names must be known;
   - the server address must be `http(s)://`.

   If any value in a request is invalid, the whole request is refused and nothing changes. The page
   shows the error next to the field.
3. **Persistence.** Choices are stored in the `gateway_settings` table and loaded at startup, so they
   survive restarts. A value equal to the `.env` value is not stored.
4. **Applied at once.** New requests use the new choice immediately. When the embedding model changes,
   the cached provider is reset, and community vectors are recomputed for the new model.
5. **Audit.** Every change is written to the append-only audit log as `gateway.changed`, with who made
   it and the old and new values. The page shows these as "Recent changes".
6. **Provider health.** The page shows, live, whether each provider can be used:
   - the hosted API: whether the key is set;
   - the trained-model server: whether it answers, and which models it has loaded;
   - Ollama: whether it answers, and which models it has.

   If a chosen option needs a provider that is down, the page warns that the app will use its fallback.

## 4. Safety rules

- **Emergency agents always stay hosted.** The location and alert agents can never be routed to the
  local LLM, even if staff select them: the local model failed exactly these tool calls on the agent
  evaluation. This is enforced in `llm.HOSTED_ONLY`, not only in the page.
- **Only model routing is exposed.** Outbound mode, staff accounts, contacts and every other setting
  cannot be changed through the gateway.
- **Staff only.** Every gateway endpoint needs the reviewer login. Survivor, authority and oversight
  tokens are refused.
- **Fallbacks stay in place.** If a chosen model or server is unavailable, each feature falls back as
  before, and privacy checks fail closed.

## 5. API

All endpoints need `Authorization: Bearer <reviewer token>` (from `POST /api/review/login`).

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/gateway` | – | Controls, current values, `.env` defaults, overrides (who and when), agent routing, presets, provider health, recent changes |
| PUT | `/api/gateway` | `{"changes": {"pii_backend": "tagger", "classify_min_confidence": 0.85, "drafting_backend": null}}` | Updated status. `null` resets a value to `.env`. 422 with `{"errors": {field: message}}` if anything is invalid |
| POST | `/api/gateway/preset` | `{"name": "original" \| "trained" \| "private"}` | Updated status |

## 6. Testing

**Automated** (`backend/tests/test_gateway.py`, part of the 220-test backend suite):

| Test | Checks |
|---|---|
| `test_only_staff_can_see_or_change_the_gateway` | Empty, malformed, authority and survivor tokens are refused on every endpoint |
| `test_a_change_applies_at_once_and_is_audited` | A change is visible in `get_settings()` immediately and recorded in the audit log |
| `test_invalid_values_change_nothing` | Bad options, out-of-range numbers, unknown agents, bad addresses and non-gateway settings are rejected; the valid change in the same request is not applied |
| `test_emergency_agents_cannot_be_routed_locally` | Asking for the alert and location agents locally keeps them hosted |
| `test_reset_returns_to_the_env_value` | `null` removes the override |
| `test_presets_and_server_address` | Presets set the expected values and fill in the server address; unknown presets are refused |
| `test_choices_survive_a_restart` | Saved choices are reapplied at startup |
| `test_status_lists_every_control_and_provider` | Status lists every control, provider, preset and agent |

**Live end-to-end check** (running backend and frontend, through the frontend's own `/api` proxy):

| Check | Result |
|---|---|
| Requests without a login are refused | Pass |
| The `/gateway` page is served | Pass |
| Status lists 12 controls and 11 agents | Pass |
| The running app follows a change at once (`/healthz` reports the new hosted model) | Pass |
| The Private preset switches to local drafting and reaches the ML server (all 6 models loaded) | Pass |
| The Private preset routes intake and privacy locally; emergency agents stay hosted | Pass |
| Invalid values are rejected with field errors | Pass |
| A rejected request changes nothing | Pass |
| Reset returns everything to `.env` | Pass |
| Every change is audited | Pass |

**Other checks:**

- full backend suite: 220 tests pass;
- `ml` tests: 16 pass;
- ruff: clean;
- frontend: TypeScript and ESLint clean, and the production build passes with `/gateway` built.

## 7. How to use it

1. Start the backend, the frontend and, for trained models, the ML server:
   `cd ml && uv run uvicorn awaazbench.serve:app --port 8100`. For local agents, also start Ollama.
2. Open `/gateway` and sign in with the reviewer account.
3. Check the Providers row: each option you want needs its provider to show "Ready".
4. Apply a preset, or change individual settings and press **Save changes**.
5. To undo, press **Use default** on a setting, or apply the **Original** preset.

## 8. Possible extensions

- A separate operator role instead of reusing the reviewer login.
- Per-request cost and latency counters per provider, shown on the page.
- Automatic fallback rules, for example "use the local rewriter if the hosted model times out".
