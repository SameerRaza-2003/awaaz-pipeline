<p align="center">
  <img src="docs/assets/banner.svg" alt="Awaaz: every voice heard, every complaint answered" width="100%">
</p>

<p align="center">
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-17564D?style=for-the-badge&logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-backend-17564D?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="Next.js 16" src="https://img.shields.io/badge/Next.js-16-0A2421?style=for-the-badge&logo=nextdotjs&logoColor=white">
  <img alt="LangChain" src="https://img.shields.io/badge/LangChain-agents-0A2421?style=for-the-badge&logo=langchain&logoColor=white">
  <img alt="PyTorch" src="https://img.shields.io/badge/PyTorch-trained_models-0A2421?style=for-the-badge&logo=pytorch&logoColor=white">
  <img alt="English, Roman Urdu, Urdu" src="https://img.shields.io/badge/Reports-English_·_Roman_Urdu_·_Urdu-B7791F?style=for-the-badge">
  <img alt="Global scope" src="https://img.shields.io/badge/Scope-Global-B7791F?style=for-the-badge">
</p>

<p align="center">
  <a href="#the-problem"><b>Problem</b></a> &nbsp;·&nbsp;
  <a href="#the-solution"><b>Solution</b></a> &nbsp;·&nbsp;
  <a href="#how-it-works"><b>How it works</b></a> &nbsp;·&nbsp;
  <a href="#the-agents"><b>Agents</b></a> &nbsp;·&nbsp;
  <a href="#trained-models"><b>Trained models</b></a> &nbsp;·&nbsp;
  <a href="#global-scope"><b>Global scope</b></a> &nbsp;·&nbsp;
  <a href="#architecture"><b>Architecture</b></a> &nbsp;·&nbsp;
  <a href="#getting-started"><b>Getting started</b></a>
</p>

<br>

> [!IMPORTANT]
> Awaaz is not a substitute for emergency services. If you are in immediate danger, call your local emergency number first.

**Awaaz** (Urdu for *voice*) is a survivor first, multi agent platform for people facing harassment and gender based violence. It turns one simple question, **"Are you in danger right now?"**, into one of two guided paths: an emergency path that gets the survivor's live location to a trusted person within seconds, and a reporting path that files a complaint with the authorities, shares an anonymised version with the communities able to amplify it, and automatically escalates to the press if nobody acts.

Every step is carried out by a specialised AI agent with its own tools, while every decision that affects safety (who is contacted, what is published, when to escalate) is enforced in code. Survivors can report in **English, Roman Urdu or Urdu**, and four models we trained on our own trilingual dataset, **AwaazBench**, find identifying details, classify reports, match communities and write the anonymised summary on Awaaz's own server.

<br>

## The problem

<p align="center">
  <img src="docs/assets/problem.svg" alt="Global statistics on violence and harassment against women and the reporting gap" width="100%">
</p>

Violence and harassment against women is one of the most widespread human rights violations in the world. Nearly **1 in 3 women, about 840 million**, have experienced partner or sexual violence in their lifetime, a figure that has **barely changed since 2000**, with intimate partner violence falling by only **0.2 percent a year** over two decades. In 2023, **85,000 women and girls were killed intentionally**, and **51,100** of them were killed by a partner or family member: **one every 10 minutes**. At work, **743 million people** have experienced violence or harassment.

Yet the system rarely hears about it. In most countries, **fewer than 40 percent** of women who experience violence seek help of any kind, and **fewer than 10 percent** of those go to the police. Among workers who were harassed, **fewer than 55 percent ever told anyone**, most often because reporting felt like **"a waste of time"** or because they **feared for their reputation**.

The failure has four parts, and Awaaz is designed around all of them:

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>Reporting gap</h3>
      Formal reporting is intimidating, procedural and exhausting, so most survivors never begin.
      <br><br><b>Awaaz:</b> a gentle conversational interview in the survivor's own words and language.
    </td>
    <td width="50%" valign="top">
      <h3>Accountability gap</h3>
      A filed complaint can sit untouched, with no visibility and no consequence for inaction.
      <br><br><b>Awaaz:</b> a deadline on every complaint and automatic escalation to the press.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>Privacy risk</h3>
      Going public to create pressure usually means giving up anonymity.
      <br><br><b>Awaaz:</b> a public summary that is scanned and reviewed until it contains no identifying detail.
    </td>
    <td width="50%" valign="top">
      <h3>Emergency gap</h3>
      In danger, a survivor may be unable to speak, explain where she is, or make several calls.
      <br><br><b>Awaaz:</b> one tap sends her live location to a trusted person by SMS, call and Discord.
    </td>
  </tr>
</table>

<br>

## The solution

<table>
  <tr>
    <th width="33%">Emergency</th>
    <th width="33%">Report</th>
    <th width="33%">Escalate</th>
  </tr>
  <tr>
    <td valign="top">The survivor taps <b>Yes</b>. Her GPS location, a street address and a map link reach her trusted contact by SMS, voice call and Discord, and updates keep flowing every two minutes until she taps <b>I'm safe</b>.</td>
    <td valign="top">The survivor taps <b>No</b> and describes what happened. Awaaz drafts a full complaint and an anonymised public summary. After her approval, the complaint goes to the authorities and the summary goes to matched communities and an authority inbox.</td>
    <td valign="top">Every complaint carries a deadline, 24 hours by default. If the authorities have not acted when it passes, Awaaz emails news organisations the full anonymised case and states clearly that no action was taken.</td>
  </tr>
</table>

<br>

## How it works

<p align="center">
  <img src="docs/assets/workflow.svg" alt="Workflow diagram of the emergency, reporting and escalation paths" width="100%">
</p>

1. **Danger check.** The first screen asks one question with two large buttons.
2. **Emergency path.** The Location Agent resolves the survivor's coordinates into an address and map link, the Calling and Texting Agent alerts her trusted contact, and live tracking continues until she is safe.
3. **Report path.** The Intake Agent interviews her, the Drafting Agent writes both texts and proves the public one is free of personal information, and she approves, edits or cancels.
4. **Delivery, in parallel.** The Dispatch Agent files the complaint and starts the deadline, the Matching Agent picks relevant communities for the Gmail Agent to email, and the Gmail Agent sends the social media version to the authority inbox.
5. **Escalation.** At the deadline, the Status Agent checks the complaint. If it was not addressed, code re verifies every guard and the Gmail Agent emails news organisations.

The entire run is visible live in the interface: a workflow graph with the current state of every agent, an agent console with each tool call, its arguments and its result, and a complete event log.

<br>

## The agents

Awaaz runs **nine agents**. Each one is a language model given a specific goal and a small set of tools that it must call to get anything done. Agents never contact anyone directly; every tool runs through the same deterministic guards.

<table>
  <tr>
    <th align="left">Agent</th>
    <th align="left">Role</th>
    <th align="left">Tools it calls</th>
  </tr>
  <tr>
    <td><b>Intake Agent</b></td>
    <td>Interviews the survivor one question at a time and fills a structured case record.</td>
    <td><code>record_fields</code> <code>get_missing_fields</code> <code>finalize_intake</code> <code>signal_danger</code></td>
  </tr>
  <tr>
    <td><b>Drafting Agent</b></td>
    <td>Writes the complaint and the anonymised summary, retrying until the summary passes the scan.</td>
    <td><code>pii_scan</code> <code>save_drafts</code></td>
  </tr>
  <tr>
    <td><b>Location Agent</b></td>
    <td>Turns the latest GPS fix into a street address and a shareable map link.</td>
    <td><code>get_latest_location</code> <code>reverse_geocode</code> <code>build_maps_link</code></td>
  </tr>
  <tr>
    <td><b>Calling and Texting Agent</b></td>
    <td>Writes and sends the emergency SMS, call script and Discord alert, then confirms delivery.</td>
    <td><code>send_sms</code> <code>place_call</code> <code>send_discord_alert</code> <code>get_delivery_status</code></td>
  </tr>
  <tr>
    <td><b>Dispatch Agent</b></td>
    <td>Files the full complaint with the authorities service and records its reference.</td>
    <td><code>get_public_ref</code> <code>submit_to_police_dashboard</code></td>
  </tr>
  <tr>
    <td><b>Matching Agent</b></td>
    <td>Scores the case against every community's focus and selects who should receive it.</td>
    <td><code>search_communities</code> <code>select_recipients</code></td>
  </tr>
  <tr>
    <td><b>Gmail Agent</b></td>
    <td>Writes and sends outreach in three modes: communities, authority inbox and news.</td>
    <td><code>check_email_safety</code> <code>send_email</code></td>
  </tr>
  <tr>
    <td><b>Status Agent</b></td>
    <td>Checks a complaint at its deadline and decides whether it must be escalated.</td>
    <td><code>get_complaint_status</code> <code>evaluate_addressed</code> <code>trigger_news_escalation</code></td>
  </tr>
  <tr>
    <td><b>Misuse Agent</b></td>
    <td>Judges whether a submission looks like misuse of the service, never whether the allegation is true. It can only ask for a person to look.</td>
    <td>None. It reads facts counted by code and returns an assessment.</td>
  </tr>
</table>

<br>

### Inside the Calling and Texting Agent

<p align="center">
  <img src="docs/assets/calling-agent.svg" alt="How the calling and texting agent decides and sends" width="100%">
</p>

This agent carries the most urgent job in the system, so its logic is deliberately layered:

* **Inputs come from code, not the model.** The trusted contact is resolved from the survivor's profile, and the location report is produced by the Location Agent and then checked against the geocoder result. The agent cannot invent a recipient or an address.
* **The model writes; the tools deliver.** The agent composes a short, calm SMS containing the street address and map link, and a call script that is read aloud twice, slowly. It then calls `send_sms`, `place_call` and `send_discord_alert`, one recipient per call, and checks `get_delivery_status`.
* **Every send passes the Outbound Guard.** The guard enforces the outbound mode and allowlist, claims an idempotency key so the same alert is never sent twice, and retries transient provider failures.
* **Providers are interchangeable.** Calls and texts can go through Twilio, through a spare Android phone with a local SIM running MacroDroid (free in any country), or through a Discord webhook. The survivor also gets one tap **Call now** and **Text location** buttons that use her own phone.
* **It cannot fail silently.** The agent has a 25 second budget. If it errors or runs out of time, a fixed template sends the same alert through the same tools and guard.
* **It keeps going.** After the first alert, location updates are sent every two minutes (up to ten by default) until the survivor taps **I'm safe**, which sends a final reassurance message and stops tracking.

<br>

## Trained models

Beyond the agents, Awaaz runs four models we trained ourselves (`ml/`). They are served by a local ML server, so the work they do needs no hosted AI and the survivor's account does not leave the machine for it.

**AwaazBench** is our dataset. It has 8,935 training, 757 dev, 1,275 test and 277 adversarial harassment reports in English, Roman Urdu, Urdu script and code-mixed text. Every identifying detail is marked with exact character offsets across 12 categories, including indirect clues such as *"the only female engineer on the third floor"*. Each report also has its harassment type, its urgency and a safe public summary. Real data is added: 3,673 SafeCity stories and 17,288 Urdu news sentences. The test set is written by model families never used for the training data, with disjoint names and places, and it is scored once.

<table>
  <tr><th align="left">Model</th><th align="left">What it does</th><th align="left">Result on the test set</th></tr>
  <tr><td><b>Privacy tagger</b><br><sub>XLM-RoBERTa, token classification</sub></td><td>Finds identifying details in all three languages</td><td>Misses <b>7.9%</b> of identifiers. The old regex scanner missed 85.1%, the hosted LLM 11.5%. +3.3 points recall over the hosted LLM, 95% CI [+2.5, +4.0]</td></tr>
  <tr><td><b>Report classifier</b><br><sub>multi-task XLM-RoBERTa</sub></td><td>Harassment type and urgency</td><td>Macro-F1 <b>0.80</b> on real SafeCity stories (TF-IDF 0.68). 99% of cases in immediate danger flagged</td></tr>
  <tr><td><b>Matching and duplicate encoders</b><br><sub>fine-tuned multilingual e5, cross-encoder reranker</sub></td><td>Picks the communities for a case; links reports of the same incident</td><td>nDCG@5 <b>0.81</b> (bge-m3 0.42), and 0.95 on communities never seen in training. Duplicate ROC-AUC 0.983</td></tr>
  <tr><td><b>Public-summary rewriter</b><br><sub>Qwen3-4B with LoRA</sub></td><td>Writes the anonymised summary locally</td><td>Leaves <b>1.7%</b> of identifiers (hosted LLM 15.5%). It is less faithful than the hosted model, so hosted drafting stays the default</td></tr>
</table>

Inside the real pipeline, switching on the trained tagger cuts public summaries published with a leak from **12.9% to 4.8%** (210 reports, McNemar p ≈ 0.0002). The old regex gate caught 0.7% of leaking drafts; the full gate catches 88–94%.

**Reporting in Urdu and Roman Urdu.** Awaaz follows the language she writes in, message by message: the interview, the fallback questions and the system replies all come in English, Roman Urdu or Urdu, and Urdu renders in Nastaliq. A guard keeps one question per reply in every language. The drafts for the authorities stay in English, and the review screen explains this in her language.

**AI Control Center (model gateway).** At `/gateway`, staff choose live which model serves each task: the hosted LLM or a local LLM per agent, the regex scanner or the trained tagger, hosted or local drafting, the classifier, and the embeddings. There are presets (Original, Trained models, Private), live provider health and an audit log. The emergency agents always stay on the hosted model.

Full write-ups:

* [WORK_DONE.md](docs/WORK_DONE.md): the dataset, the training and every result.
* [COMPONENT_EVALUATION.md](docs/COMPONENT_EVALUATION.md): confidence intervals and significance tests.
* [MODEL_SELECTION.md](docs/MODEL_SELECTION.md): the model comparison.
* [URDU_SUPPORT_AND_EVALUATION.md](docs/URDU_SUPPORT_AND_EVALUATION.md): Urdu support and the larger evaluation.
* [MODEL_GATEWAY.md](docs/MODEL_GATEWAY.md): the gateway.

<br>

## Global scope

<p align="center">
  <img src="docs/assets/global-scope.svg" alt="Global deployment model of Awaaz" width="100%">
</p>

Violence against women occurs in every country, and the barriers to reporting it are strikingly similar everywhere: fear, stigma, slow institutions and no visibility into what happens next. Awaaz is built as a **global platform** with a single core and a thin, configurable layer for each country. It was first configured and demonstrated for Pakistan, but the design is country agnostic from the data model upward.

**Who it serves**

* **Survivors** of workplace, street, campus, domestic, transport and online harassment, anywhere, without needing an account or an identity.
* **Authorities** such as police, ombudspersons, workplace inquiry committees and regulators, through a dashboard or an API adapter.
* **Civil society**: human rights groups, women's networks and digital safety collectives, local or international.
* **The press**, as the accountability layer of last resort.

**How it scales across countries**

* **Country aware data model.** Every session, account, community and news organisation carries a country. Matching considers only organisations serving the survivor's country plus those tagged `GLOBAL`, so international networks can receive cases from anywhere.
* **Any language in.** Survivors write in the language they are most comfortable with. Drafts are produced in clear, simple English so that authorities, communities and journalists in any country can act on them, and matching uses multilingual embeddings.
* **International by default.** Phone numbers are normalised to the E.164 international format, addresses come from OpenStreetMap, which covers the entire world, and email and Discord work everywhere.
* **Works where telephony is expensive.** The MacroDroid option uses any local SIM card, and one tap calling uses the survivor's own phone, so emergency alerts do not depend on a commercial provider being available in that country.
* **Local law as configuration.** The escalation deadline, the statuses that count as addressed, the default country and the matching thresholds are configuration values, so each deployment can follow local procedure.
* **Pluggable authorities.** The authorities service sits behind its own API and service key. Replacing the demo dashboard with an adapter for a real national complaint system does not touch the agents or workflows.

**What a new country needs.** A country pack: its emergency and helpline numbers, an adapter or dashboard for the receiving authority, a verified list of communities and news organisations with agreed terms, the local deadline, and a messaging channel.

**Global alignment.** Awaaz directly supports **UN Sustainable Development Goal 5.2** (eliminate all forms of violence against all women and girls), **SDG 16.3** (equal access to justice for all), and the aims of the **ILO Violence and Harassment Convention, 2019 (No. 190)**, the first international treaty to recognise everyone's right to a world of work free from violence and harassment.

<table>
  <tr>
    <th width="50%" align="left">In scope</th>
    <th width="50%" align="left">Out of scope</th>
  </tr>
  <tr>
    <td valign="top">
      Emergency alerting to a trusted contact<br>
      Guided reporting and complaint filing<br>
      Anonymised public outreach to communities<br>
      Deadline tracking and press escalation<br>
      Multi country, multi language deployments
    </td>
    <td valign="top">
      Replacing emergency services or dispatching them<br>
      Legal advice or representation<br>
      Investigating or verifying allegations<br>
      Publishing directly to social media on the survivor's behalf<br>
      Identifying or naming accused persons publicly
    </td>
  </tr>
</table>

<br>

## Safety and privacy by design

Awaaz treats every model output as untrusted. These guarantees hold even if a model misbehaves, because they are enforced in code.

<table>
  <tr>
    <td width="50%" valign="top"><b>No personal information goes public.</b><br>A deterministic scanner, our trained privacy tagger (when switched on) and an independent model review must all pass. The scan runs again at confirmation and inside every email send. If cleanliness cannot be confirmed, nothing is shared publicly, while the complaint to the authorities still goes through.</td>
    <td width="50%" valign="top"><b>Only approved recipients are contacted.</b><br>Recipients are chosen by code from scores it computed itself. An agent cannot email or message anyone outside the approved list for its step.</td>
  </tr>
  <tr>
    <td valign="top"><b>Nothing is sent twice.</b><br>Every send claims a unique key of reference, channel and recipient in the dispatch log before it is attempted.</td>
    <td valign="top"><b>Escalation only when justified.</b><br>Before any news email, code re checks cancellation, privacy status and the live complaint status, and overrules the agent if they disagree.</td>
  </tr>
  <tr>
    <td valign="top"><b>Help goes out even if AI fails.</b><br>Deterministic fallbacks exist for the alert, the call, the interview, the complaint submission and every email.</td>
    <td valign="top"><b>Nothing leaves by accident.</b><br>One Outbound Guard is the only path to calls, SMS, Discord and email, with <code>dry_run</code>, <code>sandbox</code> and <code>live</code> modes.</td>
  </tr>
  <tr>
    <td valign="top"><b>Encrypted at rest.</b><br>Complainant names, full accounts, trusted contacts, webhook URLs and account profiles are encrypted with Fernet. Complaints live in a separate database reachable only through the authorities service.</td>
    <td valign="top"><b>Minimal retention and discretion.</b><br>Transcripts are purged after sending, the police reference is never shared publicly, survivors can stay anonymous, and a discreet mode and quick exit (Escape twice) hide the site instantly.</td>
  </tr>
</table>

### Safeguards against abuse and false reports

An open, anonymous service can be flooded or misused. These safeguards limit that without getting in the way of someone who needs help.

* **Limits per device and per trusted contact.** A device can start only so many reports, and a trusted contact can receive only so many test messages and automated calls. A device is a random id kept in the browser and stored only as a keyed hash. A report that has been written is never refused.
* **Repeated reports are linked, not lost.** Reports of the same event, in the same area and close in time, are joined into one group. Each one is still filed, and the group is never presented as several independent accounts.
* **A model looks for misuse, a person decides.** Code counts facts about a submission and the Misuse Agent weighs them. A flagged case waits for a reviewer before it can reach the press. If the model fails, the case also goes to a person.
* **A designated reviewer.** At `/review`, the reviewer clears a case or keeps holding it, and must give a reason. The question is whether the service was misused, not whether the survivor is telling the truth.
* **Help is never held.** A flag cannot block or delay the first emergency alert, location updates or the complaint to the authorities. In an emergency, limits only stop repeated automated calls to the same contact; SMS and Discord still go out.
* **Every decision is recorded.** Flags, holds and review decisions go into an audit log whose entries the database refuses to change or delete.

The limits are per browser, so clearing the browser's storage resets them. They slow casual flooding; the review step is what protects the press.

### Higher authority oversight

Authorities are accountable too. Every time an office changes the status of a complaint, a status report goes to the higher authority.

* **Automatic reports.** Each report has the case reference, the previous and new status, the time, the office, the note and whether the 24 hour deadline had passed. A crash cannot lose one: the scheduler makes any that are missing.
* **No identity.** Reports never carry the complainant's identity or the authorities' own reference. Names, contact details and addresses from the complaint are removed from notes, and a note that cannot be cleaned is withheld.
* **A person verifies.** At `/oversight`, the higher authority filters reports by authority, status and date, compares each with its case, and records an outcome with findings: verified, flagged for follow-up, or more information requested.
* **Contact only with consent.** Before sending, the complainant can agree that a higher authority may contact them, and writes how and when it is safe. It is off by default. The higher authority must give a reason to see those details, every view is recorded, and they are never in a report or an email or shown to the authorities. The complainant can withdraw from their receipt page.
* **Separate accounts.** Authorities cannot open the oversight view, and the server refuses to start if the two share a username.
* **Same Outbound Guard.** One message per recipient, with the same modes, allowlist and idempotency keys. Delivery status is shown next to each report.
* **Append only log.** Every status change, sign in, outcome, repeated send and view of contact details is recorded in the audit log.

A name that is not in the complaint, such as when it was filed anonymously, cannot be recognised in a note, so officers are asked to leave names out.

<br>

## Architecture

<p align="center">
  <img src="docs/assets/architecture.svg" alt="Architecture diagram of Awaaz" width="100%">
</p>

<table>
  <tr>
    <td width="25%" valign="top"><b>Backend</b><br>Python 3.12, FastAPI, Uvicorn, SQLAlchemy with SQLite, Pydantic, LangChain and LangGraph, httpx, cryptography</td>
    <td width="25%" valign="top"><b>Frontend</b><br>Next.js 16, React 19, TypeScript, Tailwind CSS 4, React Flow, Lucide</td>
    <td width="25%" valign="top"><b>AI</b><br>OpenRouter models, DeepSeek V4.1 Flash by default (chosen by comparison), our trained models on a local ML server (PyTorch, Transformers, PEFT), optional local LLM through Ollama, offline fallbacks</td>
    <td width="25%" valign="top"><b>Channels</b><br>Gmail SMTP, Twilio, MacroDroid, Discord webhooks, OpenStreetMap Nominatim, Google Maps</td>
  </tr>
</table>

<br>

## Getting started

**Requirements:** Python 3.12 with [uv](https://docs.astral.sh/uv/), Node.js 20 or newer, and GNU Make (on Windows, `mingw32-make` from MSYS2 works).

```bash
cp .env.example .env
make install
make dev
```

`make dev` starts the backend on port 8000 and the frontend on `https://localhost:3000` with a self signed certificate. Accept the certificate warning once. Everything defaults to `dry_run`, so you can explore the whole product without contacting anyone.

<table>
  <tr>
    <td width="33%" valign="top"><b>On a phone</b><br>Join the same WiFi and open <code>https://&lt;your computer's IP&gt;:3000</code>. HTTPS is required because phones only share GPS with secure pages.</td>
    <td width="33%" valign="top"><b>Without an AI key</b><br>The app still runs end to end on its fallbacks. The public summary is held back, because it cannot be confirmed clean without the privacy review.</td>
    <td width="33%" valign="top"><b>Authorities dashboard</b><br>Open <code>/authorities</code> and sign in with <code>POLICE_DEMO_USER</code> and <code>POLICE_DEMO_PASSWORD</code>.</td>
  </tr>
  <tr>
    <td colspan="3" valign="top"><b>Case review</b><br>Open <b>Reviewer dashboard</b> in the header (<code>/review</code>) and sign in with <code>REVIEWER_USER</code> and <code>REVIEWER_PASSWORD</code>. Change the default password anywhere but a local demo.</td>
  </tr>
  <tr>
    <td colspan="3" valign="top"><b>Higher authority oversight</b><br>Open <code>/oversight</code> and sign in with <code>OVERSIGHT_USER</code> and <code>OVERSIGHT_PASSWORD</code>. Set <code>HIGHER_AUTHORITY_EMAILS</code> to receive the reports by email; in sandbox mode, add the same addresses to <code>OUTBOUND_ALLOWLIST</code>.</td>
  </tr>
  <tr>
    <td colspan="3" valign="top"><b>AI Control Center</b><br>Open it from the header (<code>/gateway</code>) and sign in with the reviewer account to choose, live, which model serves each task.</td>
  </tr>
</table>

### Running the trained models

The trained models live in `ml/` with their own environment: PyTorch with CUDA 12.8, so a recent NVIDIA GPU is needed to train; inference also runs on a CPU, except the rewriter.

```bash
cd ml
uv sync                                                   # PyTorch, Transformers, sentence-transformers, PEFT
# put the model folders in ml/models/ (shared separately), or train them: bash scripts/run_experiments.sh
uv run uvicorn awaazbench.serve:app --port 8100           # loads the models listed in ml/serve.json at startup
```

Then open `/gateway` and apply **Trained models**, or set `ML_SERVER_URL=http://127.0.0.1:8100` and the switches below in `.env`. Every feature falls back to the original behaviour if the server is off, and the privacy checks fail closed.

### Deploying: reach it from anywhere

The frontend runs on Vercel. The backend and the trained models stay on your PC (GPU), behind a free Tailscale Funnel HTTPS address; the ML server is never exposed.

```powershell
.\scripts\serve_public.ps1 -Origin https://<project>.vercel.app   # ML server, backend in public mode, Funnel
```

Public mode refuses demo passwords, removes the demo reset route and limits requests and sign-ins per client address. One-time setup (Tailscale, Vercel, secrets) is in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

<details>
<summary><b>Configuration reference</b></summary>

<br>

All settings live in [.env.example](.env.example).

<table>
  <tr><th align="left">Group</th><th align="left">Variables</th><th align="left">Purpose</th></tr>
  <tr><td><b>Outbound safety</b></td><td><code>OUTBOUND_MODE</code> <code>OUTBOUND_ALLOWLIST</code></td><td><code>dry_run</code> logs only, <code>sandbox</code> sends only to the allowlist, <code>live</code> sends to real recipients.</td></tr>
  <tr><td><b>Authorities</b></td><td><code>ALERT_AUTHORITIES</code> <code>AUTHORITY_NUMBER</code></td><td>Calling real emergency services, off by default.</td></tr>
  <tr><td><b>Recipients</b></td><td><code>AUTHORITY_EMAIL</code> <code>NEWS_AGENCY_EMAIL</code></td><td>Authority inbox for the post version, and an optional single news inbox for escalation.</td></tr>
  <tr><td><b>Defaults</b></td><td><code>DEFAULT_TRUSTED_CONTACT</code> <code>DEFAULT_DISCORD_WEBHOOK</code> <code>DEFAULT_COUNTRY</code></td><td>Used when a survivor has not set her own values.</td></tr>
  <tr><td><b>Demo inboxes</b></td><td><code>SEED_EMAIL_BASE</code> <code>COMMUNITY_EMAIL_BASE</code> <code>NEWS_EMAIL_BASE</code></td><td>Route fictional organisations to your inbox with plus addressing.</td></tr>
  <tr><td><b>AI</b></td><td><code>OPENROUTER_API_KEY</code> <code>MODEL_DEFAULT</code> <code>MODEL_DRAFTING</code> <code>AGENT_TIMEOUT_S</code></td><td>Models and the per agent timeout before fallbacks take over.</td></tr>
  <tr><td><b>Matching</b></td><td><code>EMBEDDING_PROVIDER</code> <code>EMBEDDING_MODEL</code> <code>MATCH_THRESHOLD</code> <code>MATCH_MARGIN</code> <code>MATCH_TOP_K</code></td><td>Community selection.</td></tr>
  <tr><td><b>Trained models</b></td><td><code>ML_SERVER_URL</code> <code>PII_BACKEND</code> <code>DRAFTING_BACKEND</code> <code>CLASSIFY_REPORTS</code> <code>CLASSIFY_MIN_CONFIDENCE</code> <code>MATCHING_RERANK</code></td><td>The local ML server and which tasks use the trained models. These can also be changed live in <code>/gateway</code>.</td></tr>
  <tr><td><b>Local LLM</b></td><td><code>LOCAL_LLM_BASE_URL</code> <code>LOCAL_LLM_MODEL</code> <code>LOCAL_LLM_AGENTS</code></td><td>Run chosen agents on an Ollama model; the location and alert agents always stay hosted.</td></tr>
  <tr><td><b>Workflow</b></td><td><code>ESCALATION_DELAY_SECONDS</code> <code>ADDRESSED_STATUSES</code> <code>TRACKING_INTERVAL_S</code> <code>TRACKING_MAX_UPDATES</code> <code>PURGE_TRANSCRIPT</code></td><td>Deadline (86400 seconds by default), what counts as addressed, live tracking and retention.</td></tr>
  <tr><td><b>Security</b></td><td><code>DATA_ENCRYPTION_KEY</code> <code>POLICE_SERVICE_KEY</code> <code>POLICE_DEMO_USER</code> <code>POLICE_DEMO_PASSWORD</code> <code>ENABLE_DEMO_ROUTES</code> <code>PUBLIC_DEPLOYMENT</code> <code>CORS_ORIGINS</code> <code>CORS_ORIGIN_REGEX</code></td><td>Encryption key (always set outside development), service secret, dashboard login, demo routes, and public mode for a backend the internet can reach.</td></tr>
  <tr><td><b>Oversight</b></td><td><code>OVERSIGHT_USER</code> <code>OVERSIGHT_PASSWORD</code> <code>OVERSIGHT_EXTRA_ACCOUNTS</code> <code>HIGHER_AUTHORITY_EMAILS</code> <code>POLICE_OFFICE</code> <code>POLICE_EXTRA_ACCOUNTS</code></td><td>Higher authority logins and inboxes, the office named in reports, and logins for more offices.</td></tr>
  <tr><td><b>Abuse safeguards</b></td><td><code>REVIEWER_USER</code> <code>REVIEWER_PASSWORD</code> <code>MISUSE_MODEL_REVIEW</code> <code>MISUSE_PRIVATE_GUIDANCE</code> <code>LIMIT_*</code> <code>DUPLICATE_*</code> <code>ABUSE_RETENTION_DAYS</code></td><td>Reviewer login, the misuse check, limits, linking of repeated reports and how long comparison data is kept.</td></tr>
</table>

</details>

<details>
<summary><b>Integrations</b></summary>

<br>

**Gmail.** Enable two step verification, create an app password (Google Account, Security, App passwords), and set `SMTP_USER` and `SMTP_APP_PASSWORD`.

**Twilio.** Set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_FROM_NUMBER`. Trial accounts reach only verified numbers, so add yours to `OUTBOUND_ALLOWLIST` and use `sandbox`.

**MacroDroid (free calls and SMS).** On a spare Android phone with a SIM, create a webhook macro `awaaz_call` that calls the trusted contact and, optionally, `awaaz_sms` that sends an SMS from the `to` and `text` variables. Set `CALL_PROVIDER=macrodroid`, `SMS_PROVIDER=macrodroid` and `MACRODROID_URL`.
The SMS macro can also send the same text on WhatsApp (MacroDroid's WhatsApp Send action, after Send SMS). Texts always go first;
when both run on the same phone, the call waits `MACRODROID_CALL_GAP_S` (12 s) after the last text so WhatsApp is not cut off.
Set `SMS_ALSO_WHATSAPP=true` so the emergency screen tells her the alert went by text and WhatsApp. Whatever the setting, the
screen offers Call, Text location and WhatsApp location buttons to reach the contact herself. Phone numbers in any common
local or international form are stored as E.164 using her country, and the setup screens show the number that will be dialled.
Give each macro exactly one Webhook trigger with its own identifier: a macro with a blank identifier answers every webhook.

**Discord.** The trusted contact creates a private channel and a webhook. The survivor pastes the URL in **Setup** and can send a test. In sandbox mode, add `discord:*` to the allowlist.

**Maps.** OpenStreetMap Nominatim is the default and needs no key; set `NOMINATIM_EMAIL` as its policy asks. `GEOCODER=google` with `GOOGLE_MAPS_API_KEY` switches to Google. Each is the other's fallback, and the alert still goes out with coordinates if both fail.

</details>

<br>

## Quality and evaluation

```bash
make test             # unit and integration tests: scripted LLM, fake providers, injected clock
make e2e              # drives both scenarios through a running backend; refuses live mode
make matching-eval    # checks each case ranks the right community first; evals/matching_eval.py --bench runs 756 cases
make misuse-eval      # checks the Misuse Agent on invented cases (needs OPENROUTER_API_KEY)
make eval MODELS=a,b  # agent evaluation in three languages (needs OPENROUTER_API_KEY)
make lint             # TypeScript type check and ESLint
cd backend && uv run python ../evals/compare_models.py   # compare candidate models
cd ml && uv run python -m awaazbench.significance        # confidence intervals and significance tests
```

The agent evaluation draws its cases from AwaazBench's independent test split:

* 27 tool-call checks, with every agent run in English, Roman Urdu and Urdu;
* 210 end-to-end privacy cases;
* 64 interview dialogues;
* 756 matching cases.

It measures whether each reply is in her language, the harassment type, how many facts the police complaint keeps, and how many public summaries are published with a leak.

**The model is chosen by comparison, not by price.** Seven hosted candidates and one local model ran the same cases, with repeats. Each was measured on task performance, reliability, p95 latency and cost per 1,000 reports, then gated on three things: the emergency agents always complete, the p95 step stays within the agent timeout, and the model is not significantly worse than the best on any task.

<table>
  <tr><th>Model</th><th>Tool calls</th><th>Privacy</th><th>Interview</th><th>p95 step</th><th>$ / 1,000 reports</th><th>Verdict</th></tr>
  <tr><td><b>DeepSeek V4.1 Flash</b></td><td align="center"><b>100%</b></td><td align="center"><b>98%</b></td><td align="center"><b>100%</b></td><td align="center">21 s</td><td align="center">7.38</td><td><b>Default</b>: best on every task</td></tr>
  <tr><td>Gemma 4 31B</td><td align="center">92%</td><td align="center">95%</td><td align="center">94%</td><td align="center"><b>7.8 s</b></td><td align="center">6.46</td><td>Cheapest eligible, open weights</td></tr>
  <tr><td>DeepSeek V4 Flash</td><td align="center">88%</td><td align="center">88%</td><td align="center">56%</td><td align="center">33 s</td><td align="center">5.62</td><td>Previous default; missed an emergency deadline</td></tr>
  <tr><td>Qwen 4 35B</td><td align="center">96%</td><td align="center">98%</td><td align="center">100%</td><td align="center">52 s</td><td align="center">3.74</td><td>Too slow: p95 over the 45 s agent timeout</td></tr>
  <tr><td>GPT-4.1 mini</td><td align="center">96%</td><td align="center">93%</td><td align="center">67%</td><td align="center">35 s</td><td align="center">46.78</td><td>Missed an emergency deadline; keeps 47% of complaint facts</td></tr>
</table>

The full method and results are in [docs/MODEL_SELECTION.md](docs/MODEL_SELECTION.md). Earlier history is in [docs/MODEL_CHOICE.md](docs/MODEL_CHOICE.md).

<br>

## Demo walkthrough

1. Run `make demo-reset` and open the home page; the workflow graph is idle.
2. Open **Setup**, add yourself as the trusted contact, and tap **Yes**. Watch the Location Agent and the Calling and Texting Agent work, with every tool call in the console.
3. Tap **I'm safe**, then start a new session.
4. Tap **No**, choose to report, and describe an incident. Watch the Intake and Drafting Agents.
5. Review both drafts and press **Send**. Dispatch, matching and email run in parallel.
6. Open `/authorities` in a second window; the complaint is there with a countdown.
7. Press the demo fast forward button. The Status Agent sees `NEW` and escalates to the news inbox.
8. Repeat after setting a complaint to `IN_PROGRESS`; this time there is no escalation.
9. Start another report and write in Roman Urdu or Urdu, for example *"Mera boss office mein mujhe tang karta hai"*. Awaaz answers in your language, one question at a time.
10. Open `/gateway`, apply **Trained models**, and run a report again: the privacy check, classifier and matching now use the models we trained.

<br>

## Project structure

```
backend/app/
  agents/       the nine agents and the AgentRunner
  abuse/        rate limits, linking of repeated reports, misuse review
  oversight/    status reports for the higher authority and their verification
  workflows/    emergency, report and escalation workflows
  police/       authorities service: routes, service, client, database
  tools/        PII scanner, privacy review, similarity, maps
  api/          sessions, reports, accounts, event stream and model gateway routes
  outbound.py   the single Outbound Guard
  audit.py      append only audit log
  crypto.py     encryption at rest
  gateway.py    live choice of the model behind each task
  language.py   the survivor's language and the trilingual fixed messages
  ml_client.py  client for the local ML server, with fallbacks
frontend/
  app/          home, how it works, account, authorities, case review, oversight and model gateway pages
  components/   chat, workflow graph, agent console, event log
  lib/          API client, live event stream, workflow state, language detection
ml/
  awaazbench/   dataset generator, metrics, trainers, significance tests, local ML server
  scripts/      every experiment (run_experiments.sh), calibration and evaluation scripts
  data/         the synthetic AwaazBench splits
  results/      every result file and REPORT.md
evals/          agent evaluation in three languages, model comparison, matching and misuse evaluations
docs/           write-ups for the AI work, model selection, component evaluation, Urdu support and the gateway
```

<br>

## Roadmap

<table>
  <tr>
    <td width="50%" valign="top">
      <b>Next</b><br>
      Country packs with localised helplines<br>
      Adapters for real national complaint systems<br>
      Localised interface (the conversation is already in English, Roman Urdu and Urdu)<br>
      Drafts shown to the survivor in her language<br>
      A larger local rewriter to close the faithfulness gap<br>
      Secure evidence uploads
    </td>
    <td width="50%" valign="top">
      <b>Later</b><br>
      WhatsApp and native mobile apps<br>
      Follow up updates to communities<br>
      Routing to agencies beyond the police<br>
      Production identity and multi factor login for authorities
    </td>
  </tr>
</table>

Seed organisations are fictional. Real organisations should be added only after agreeing terms with each one.

<br>

## References

1. World Health Organization. *Violence against women prevalence estimates*, November 2025: 840 million women, 316 million in the past year, 0.2 percent annual decline. [Coverage](https://epinews.emphnet.net/en/news/lifetime-toll-840-million-women-faced-partner-or-sexual-violence)
2. UNODC and UN Women. *Femicides in 2023: Global estimates of intimate partner and family member femicides*, November 2024. [Coverage](https://www.downtoearth.org.in/amp/story/governance/in-2023-a-woman-or-girl-was-killed-by-someone-she-trusted-every-10-minutes-un-report)
3. ILO, Lloyd's Register Foundation and Gallup. *Experiences of violence and harassment at work: A global first survey*, December 2022. [Summary](https://shknowledgehub.unwomen.org/sites/default/files/2023-05/Sp%20-%20Experiences%20of%20violence%20and%20harassment%20at%20work.pdf)
4. United Nations Statistics Division. *The World's Women 2015*, Chapter 6: Violence against women. [Report](https://unstats.un.org/unsd/gender/chapter6/chapter6.html)
5. International Labour Organization. *Violence and Harassment Convention, 2019 (No. 190).* [Text](https://normlex.ilo.org/dyn/nrmlx_en/f?p=NORMLEXPUB:12100:0::NO::P12100_ILO_CODE:C190)

<br>

<p align="center"><sub>Awaaz · Every voice heard. Every complaint answered.</sub></p>
