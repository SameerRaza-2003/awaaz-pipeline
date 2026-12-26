"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";

export type Outcome = "pending" | "verified" | "follow_up" | "more_info";
export type Delivery = { to: string; status: string; error: string | null };
export type Report = {
  id: number;
  public_ref: string;
  previous_status: string;
  new_status: string;
  changed_at: string;
  office: string;
  note: string | null;
  deadline_at: string;
  deadline_passed: boolean;
  outcome: Outcome;
  outcome_by: string | null;
  outcome_at: string | null;
  deliveries: Delivery[];
};
export type Entry = { id: number; ts: string; actor: string; action: string; subject: string; data: Record<string, any> };

const STATUS_STYLE: Record<string, string> = {
  NEW: "bg-hold-soft text-hold",
  ACKNOWLEDGED: "bg-info-soft text-info",
  IN_PROGRESS: "bg-info-soft text-info",
  RESOLVED: "bg-safe-soft text-safe-ink",
  REJECTED: "bg-sunken text-ink-2",
};
export const OUTCOME: Record<Outcome, { label: string; tone: string }> = {
  pending: { label: "To verify", tone: "bg-hold-soft text-hold" },
  verified: { label: "Verified", tone: "bg-safe-soft text-safe-ink" },
  follow_up: { label: "Flagged for follow-up", tone: "bg-danger-soft text-danger-ink" },
  more_info: { label: "More information requested", tone: "bg-info-soft text-info" },
};
export const DELIVERY: Record<string, { label: string; tone: string }> = {
  pending: { label: "Sending", tone: "text-hold" },
  sent: { label: "Sent", tone: "text-safe-ink" },
  dry_run: { label: "Dry run, not sent", tone: "text-muted" },
  blocked: { label: "Blocked", tone: "text-danger-ink" },
  failed: { label: "Failed", tone: "text-danger-ink" },
  skipped: { label: "Email not set up", tone: "text-hold" },
};
const ACTION: Record<string, string> = {
  "status.changed": "Status changed",
  "oversight.signed_in": "Signed in",
  "oversight.verified": "Verified",
  "oversight.follow_up": "Flagged for follow-up",
  "oversight.more_info": "Requested more information",
  "oversight.resent": "Sent the report again",
  "oversight.contact_viewed": "Viewed contact details",
  "oversight.contact_withdrawn": "Contact details withdrawn",
};

export const human = (s: string) => s.replaceAll("_", " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase());
export const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

export function StatusChip({ status }: { status: string }) {
  return <span className={`chip ${STATUS_STYLE[status] ?? "bg-sunken text-ink-2"}`}>{human(status)}</span>;
}

export function OutcomeChip({ outcome }: { outcome: Outcome }) {
  return <span className={`chip ${OUTCOME[outcome].tone}`}>{OUTCOME[outcome].label}</span>;
}

/** One line for the table: the worst thing that happened to any copy, so a problem is never hidden behind a success. */
export function DeliverySummary({ deliveries }: { deliveries: Delivery[] }) {
  if (deliveries.length === 0) return <span className="text-muted">No recipient set</span>;
  const worst = ["failed", "blocked", "skipped", "pending", "dry_run", "sent"].find((s) => deliveries.some((d) => d.status === s)) ?? deliveries[0].status;
  const n = deliveries.filter((d) => d.status === worst).length;
  const d = DELIVERY[worst] ?? { label: human(worst), tone: "text-ink-2" };
  return (
    <span className={d.tone}>
      {d.label}
      {deliveries.length > 1 && ` (${n} of ${deliveries.length})`}
    </span>
  );
}

export function History({ entries, showCase }: { entries: Entry[]; showCase?: boolean }) {
  return (
    <ol className="divide-y divide-line">
      {entries.map((e) => (
        <li key={e.id} className="grid grid-cols-[10rem_1fr] items-baseline gap-3 py-2">
          <span className="tabular font-mono text-caption text-muted">{when(e.ts)}</span>
          <span className="min-w-0 [overflow-wrap:anywhere]">
            {showCase && e.action !== "oversight.signed_in" && <span className="mr-2 font-mono font-semibold">{e.subject}</span>}
            <span className="font-semibold">{ACTION[e.action] ?? e.action}</span>
            {e.action === "status.changed" && ` from ${human(e.data.previous_status)} to ${human(e.data.new_status)}`} by {e.actor}
            {e.data.office && `, ${e.data.office}`}
            {(e.data.findings || e.data.reason || e.data.note) && <span className="block whitespace-pre-wrap text-ink-2">{e.data.findings || e.data.reason || e.data.note}</span>}
          </span>
        </li>
      ))}
    </ol>
  );
}

export function Login({ onToken }: { onToken: (t: string) => void }) {
  const [u, setU] = useState("");
  const [p, setP] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      onToken((await api<{ token: string }>("/api/oversight/login", { body: { username: u, password: p } })).token);
    } catch (e) {
      setErr(e instanceof ApiError && e.status === 401 ? "Wrong username or password." : "Could not sign in. Please try again.");
    }
  };
  return (
    <div className="flex flex-1 items-center justify-center px-5 py-10">
      <form onSubmit={submit} className="w-full max-w-sm space-y-5 rounded-md border border-line bg-surface p-6">
        <div>
          <h1 className="text-title font-semibold">Status reports</h1>
          <p className="mt-1 text-small text-ink-2">For higher authorities only. Authorities dashboard accounts do not work here.</p>
        </div>
        <div>
          <label htmlFor="ou" className="text-small font-semibold">
            Username
          </label>
          <input id="ou" className="field mt-1 !min-h-11" autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} />
        </div>
        <div>
          <label htmlFor="op" className="text-small font-semibold">
            Password
          </label>
          <input id="op" className="field mt-1 !min-h-11" type="password" autoComplete="current-password" value={p} onChange={(e) => setP(e.target.value)} />
        </div>
        {err && (
          <p className="text-small text-danger-ink" role="alert">
            {err}
          </p>
        )}
        <button className="btn btn-primary btn-compact w-full !min-h-11">Sign in</button>
      </form>
    </div>
  );
}
