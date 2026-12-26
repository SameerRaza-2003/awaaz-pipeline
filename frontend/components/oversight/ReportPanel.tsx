"use client";

import { useState } from "react";
import { Delivery, DELIVERY, Entry, History, human, Outcome, OUTCOME, OutcomeChip, Report, StatusChip, when } from "./parts";

export type ReportDetail = Report & {
  case: {
    status: string;
    received_at: string;
    country: string;
    harassment_type: string | null;
    escalated_to_news: boolean;
    contact_allowed: boolean;
    public_text: string | null;
    history: { status: string; previous_status: string | null; changed_at: string; office: string | null; note: string | null }[];
  } | null;
  history: Entry[];
};

type Contact = { name: string; contact: string; instructions: string };
type Act = (path: string, body: unknown) => Promise<string | null>;

function Facts({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="mt-2 grid grid-cols-[8.5rem_1fr] gap-x-4 gap-y-2">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-muted">{k}</dt>
          <dd className="min-w-0 whitespace-pre-wrap [overflow-wrap:anywhere]">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function Deliveries({ deliveries, onResend }: { deliveries: Delivery[]; onResend: () => Promise<string | null> }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const canRetry = deliveries.length === 0 || deliveries.some((d) => d.status === "blocked" || d.status === "failed");
  const resend = async () => {
    setBusy(true);
    setErr(await onResend());
    setBusy(false);
  };
  return (
    <section aria-labelledby="delivery-h" className="border-t border-line pt-5">
      <h3 id="delivery-h" className="label">
        Delivery
      </h3>
      {deliveries.length === 0 ? (
        <p className="mt-2 max-w-prose text-ink-2">No email address was set on the server when this report was made, so it is only shown here.</p>
      ) : (
        <ul className="mt-2 space-y-2">
          {deliveries.map((d) => (
            <li key={d.to} className="[overflow-wrap:anywhere]">
              <span className="mr-3">{d.to}</span>
              <span className={`font-semibold ${DELIVERY[d.status]?.tone ?? "text-ink-2"}`}>{DELIVERY[d.status]?.label ?? human(d.status)}</span>
              {d.error && <span className="block text-caption text-muted">{d.error}</span>}
            </li>
          ))}
        </ul>
      )}
      {canRetry && (
        <button className="btn btn-secondary btn-compact mt-3" disabled={busy} onClick={resend}>
          {busy ? "Sending…" : "Send again"}
        </button>
      )}
      {err && (
        <p className="mt-2 font-semibold text-danger-ink" role="alert">
          {err}
        </p>
      )}
    </section>
  );
}

/** The details stay in this component only: they disappear when it closes and are never part of the report. */
function ContactRequest({ allowed, onRequest }: { allowed: boolean; onRequest: (reason: string) => Promise<Contact> }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [contact, setContact] = useState<Contact | null>(null);
  const request = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      setContact(await onRequest(reason.trim()));
      setReason("");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not load the details");
    }
    setBusy(false);
  };
  return (
    <section aria-labelledby="contact-h" className="border-t border-line pt-5">
      <h3 id="contact-h" className="label">
        Contact the complainant
      </h3>
      {!allowed ? (
        <p className="mt-2 max-w-prose text-ink-2">The complainant has not agreed to be contacted.</p>
      ) : contact ? (
        <div className="mt-2">
          <Facts
            rows={[
              ["Contact", contact.contact],
              ["Safe time or way", contact.instructions || "Not given. Do not say why you are calling until you know who answered."],
              ["Ask for", contact.name || "No name given"],
            ]}
          />
          <p className="mt-3 max-w-prose text-caption text-muted">Do not pass these details on, or put them in your findings.</p>
          <button className="btn btn-secondary btn-compact mt-3" onClick={() => setContact(null)}>
            Hide details
          </button>
        </div>
      ) : (
        <form onSubmit={request} className="mt-2 space-y-3">
          <p className="max-w-prose text-ink-2">The complainant agreed to be contacted about how this was handled. Your name, the time and your reason are recorded.</p>
          <label htmlFor="contact-reason" className="block font-semibold">
            Reason
          </label>
          <textarea
            id="contact-reason"
            rows={2}
            maxLength={1000}
            className="field text-small"
            placeholder="What do you need to confirm with them?"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
          <button className="btn btn-secondary btn-compact" disabled={busy || reason.trim().length < 10}>
            Request contact details
          </button>
        </form>
      )}
      {err && (
        <p className="mt-2 font-semibold text-danger-ink" role="alert">
          {err}
        </p>
      )}
    </section>
  );
}

function VerifyForm({ outcome, onSave }: { outcome: Outcome; onSave: (outcome: Outcome, findings: string) => Promise<string | null> }) {
  const [choice, setChoice] = useState<Outcome | null>(null);
  const [findings, setFindings] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!choice) return;
    setBusy(true);
    const err = await onSave(choice, findings.trim());
    setBusy(false);
    setMsg(err ? { ok: false, text: err } : { ok: true, text: "Outcome saved." });
    if (!err) {
      setChoice(null);
      setFindings("");
    }
  };
  return (
    <form onSubmit={save} className="space-y-3 border-t border-line pt-5" aria-labelledby="verify-h">
      <h3 id="verify-h" className="label">
        {outcome === "pending" ? "Verify this report" : "Change the outcome"}
      </h3>
      <p className="max-w-prose text-ink-2">Compare the report with the case above. The outcome is your decision; nothing is verified automatically.</p>
      <fieldset className="space-y-1">
        <legend className="font-semibold">Outcome</legend>
        {(["verified", "follow_up", "more_info"] as const).map((o) => (
          <label key={o} className="flex min-h-10 items-center gap-3">
            <input type="radio" name="outcome" className="h-4 w-4 accent-ink" checked={choice === o} onChange={() => setChoice(o)} />
            {OUTCOME[o].label}
          </label>
        ))}
      </fieldset>
      <label htmlFor="findings" className="block font-semibold">
        Findings
      </label>
      <textarea
        id="findings"
        rows={3}
        maxLength={2000}
        className="field text-small"
        placeholder="What did you check, and what did you find?"
        value={findings}
        onChange={(e) => setFindings(e.target.value)}
      />
      <div className="flex flex-wrap items-center gap-3">
        <button className="btn btn-primary btn-compact" disabled={!choice || findings.trim().length < 5 || busy}>
          Save outcome
        </button>
        {msg && (
          <span className={`font-semibold ${msg.ok ? "text-safe-ink" : "text-danger-ink"}`} role="status">
            {msg.text}
          </span>
        )}
      </div>
    </form>
  );
}

export function ReportPanel({ report: r, act, requestContact }: { report: ReportDetail; act: Act; requestContact: (reason: string) => Promise<Contact> }) {
  const c = r.case;
  return (
    <article className="space-y-6 px-6 py-6">
      <header>
        <p className="label">Status report</p>
        <div className="mt-1 flex flex-wrap items-center gap-3">
          <h2 className="font-mono text-title font-semibold">{r.public_ref}</h2>
          <OutcomeChip outcome={r.outcome} />
        </div>
        {r.outcome_at && (
          <p className="mt-1 text-caption text-muted">
            Recorded by {r.outcome_by}, {when(r.outcome_at)}
          </p>
        )}
        <Facts
          rows={[
            ["Previous status", <StatusChip key="p" status={r.previous_status} />],
            ["New status", <StatusChip key="n" status={r.new_status} />],
            ["Time of change", when(r.changed_at)],
            ["Authority", r.office],
            ["24 h deadline", <span key="d" className={r.deadline_passed ? "font-semibold text-danger-ink" : ""}>{`${when(r.deadline_at)}: ${r.deadline_passed ? "had passed" : "had not passed"} when the status changed`}</span>],
            ["Note", r.note ?? "None entered"],
          ]}
        />
      </header>

      <section aria-labelledby="case-h" className="border-t border-line pt-5">
        <h3 id="case-h" className="label">
          The case
        </h3>
        {!c ? (
          <p className="mt-2 text-ink-2">This case is no longer in the authorities&apos; records.</p>
        ) : (
          <>
            <Facts
              rows={[
                ["Status now", <StatusChip key="s" status={c.status} />],
                ["Received", when(c.received_at)],
                ["Type", c.harassment_type ? human(c.harassment_type) : "Not given"],
                ["Country", c.country],
                ["Sent to news", c.escalated_to_news ? "Yes" : "No"],
              ]}
            />
            <h4 className="mt-4 font-semibold">Anonymised summary</h4>
            <p className="mt-1 max-w-prose whitespace-pre-wrap text-body leading-relaxed" dir="auto">
              {c.public_text ?? "Not available: the summary did not pass the privacy checks."}
            </p>
            <h4 className="mt-4 font-semibold">Case history</h4>
            <ol className="mt-2 space-y-2">
              {c.history.map((h, i) => (
                <li key={i} className="grid grid-cols-[10rem_1fr] items-baseline gap-3">
                  <span className="tabular font-mono text-caption text-muted">{when(h.changed_at)}</span>
                  <span className="min-w-0 [overflow-wrap:anywhere]">
                    <StatusChip status={h.status} /> {h.office}
                    {h.note && <span className="block text-ink-2">{h.note}</span>}
                  </span>
                </li>
              ))}
            </ol>
            <p className="mt-3 text-caption text-muted">The complainant&apos;s identity is not part of this report. Details that could identify them are removed from notes.</p>
          </>
        )}
      </section>

      {c && <ContactRequest key={String(c.contact_allowed)} allowed={c.contact_allowed} onRequest={requestContact} />}
      <VerifyForm outcome={r.outcome} onSave={(outcome, findings) => act(`/api/oversight/reports/${r.id}/outcome`, { outcome, findings })} />
      <Deliveries deliveries={r.deliveries} onResend={() => act(`/api/oversight/reports/${r.id}/resend`, {})} />

      <section aria-labelledby="ohistory-h" className="border-t border-line pt-5">
        <h3 id="ohistory-h" className="label">
          Audit log for this case
        </h3>
        <History entries={r.history} />
      </section>
    </article>
  );
}
