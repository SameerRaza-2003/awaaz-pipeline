"use client";

import { LogOut } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, store } from "@/lib/api";

type Case = {
  public_ref: string;
  submitted_at: string;
  state: "open" | "held" | "cleared";
  signs: string[];
  explanation: string | null;
  deadline_at: string | null;
  press_waiting: boolean;
  cancelled: boolean;
  public_on_hold: boolean;
};

type Entry = { id: number; ts: string; actor: string; action: string; subject: string; data: Record<string, any> };

type Facts = {
  device_recognised: boolean;
  other_reports_from_this_device: { within_1_hour: number; within_24_hours: number; within_30_days: number };
  of_those_about_the_same_area: number;
  linked_reports_telling_the_same_story: { from_this_device: number; from_other_devices: number };
  other_reports_on_the_whole_platform: { within_1_hour: number; within_24_hours: number };
  platform_average_reports_per_day: number;
  interview: { minutes_from_opening_the_site_to_sending: number; messages_written: number | null };
};

type Detail = Case & { public_text: string | null; facts: Facts | null; linked: string[]; history: Entry[] };

const TOKEN = "awaaz_review_token";
const REFRESH_MS = 15_000;

const SIGN: Record<string, string> = {
  flooding: "Many reports from one device",
  burst: "Sudden burst of reports",
  repeated_story: "Same story repeated",
  not_a_report: "Not a report",
  advertising: "Advertising",
  scripted: "Faster than a person types",
  manipulation: "Tries to steer the review",
  not_checked: "Automatic check did not run",
  other: "Other pattern",
};
const STATE: Record<Case["state"], { label: string; tone: string }> = {
  open: { label: "Needs review", tone: "bg-hold-soft text-hold" },
  held: { label: "Kept on hold", tone: "bg-info-soft text-info" },
  cleared: { label: "Cleared", tone: "bg-safe-soft text-safe-ink" },
};
const ACTION: Record<string, string> = {
  "abuse.linked": "Linked to a similar report",
  "abuse.flagged": "Flagged for review",
  "abuse.held": "Held before the press",
  "abuse.review_clear": "Cleared",
  "abuse.review_hold": "Kept on hold",
};
const FILTERS = [
  ["waiting", "Waiting"],
  ["cleared", "Cleared"],
  ["audit", "Audit log"],
] as const;

const when = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function pressLine(c: Case): { text: string; tone: string } {
  if (c.cancelled) return { text: "Escalation cancelled", tone: "text-muted" };
  if (c.public_on_hold || !c.deadline_at) return { text: "Not going to the press", tone: "text-muted" };
  if (c.press_waiting) return { text: "Deadline passed: waiting for you", tone: "text-danger-ink font-semibold" };
  return { text: `Deadline ${when(c.deadline_at)}`, tone: "text-ink-2" };
}

function factRows(f: Facts): [string, string][] {
  const d = f.other_reports_from_this_device;
  const l = f.linked_reports_telling_the_same_story;
  const p = f.other_reports_on_the_whole_platform;
  return [
    ["Same device", f.device_recognised ? `${d.within_1_hour} other in 1 hour, ${d.within_24_hours} in 24 hours, ${d.within_30_days} in 30 days` : "Device not recognised"],
    ["Same area", `${f.of_those_about_the_same_area} of those`],
    ["Same story", `${l.from_this_device} from this device, ${l.from_other_devices} from others`],
    ["Whole platform", `${p.within_1_hour} other in 1 hour, ${p.within_24_hours} in 24 hours (average ${f.platform_average_reports_per_day} a day)`],
    ["Interview", `${f.interview.minutes_from_opening_the_site_to_sending} min, ${f.interview.messages_written ?? "unknown"} messages`],
  ];
}

function StateChip({ state }: { state: Case["state"] }) {
  return <span className={`chip ${STATE[state].tone}`}>{STATE[state].label}</span>;
}

function History({ entries, showCase }: { entries: Entry[]; showCase?: boolean }) {
  return (
    <ol className="divide-y divide-line">
      {entries.map((e) => (
        <li key={e.id} className="grid grid-cols-[7.5rem_1fr] items-baseline gap-3 py-2">
          <span className="tabular font-mono text-caption text-muted">{when(e.ts)}</span>
          <span className="min-w-0 [overflow-wrap:anywhere]">
            {showCase && <span className="mr-2 font-mono font-semibold">{e.subject}</span>}
            <span className="font-semibold">{ACTION[e.action] ?? e.action}</span> by {e.actor}
            {e.data.reason && <span className="block text-ink-2">{e.data.reason}</span>}
          </span>
        </li>
      ))}
    </ol>
  );
}

function Login({ onToken }: { onToken: (t: string) => void }) {
  const [u, setU] = useState("");
  const [p, setP] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      onToken((await api<{ token: string }>("/api/review/login", { body: { username: u, password: p } })).token);
    } catch (e) {
      setErr(e instanceof ApiError && e.status === 401 ? "Wrong username or password." : "Could not sign in. Please try again.");
    }
  };
  return (
    <div className="flex flex-1 items-center justify-center px-5 py-10">
      <form onSubmit={submit} className="w-full max-w-sm space-y-5 rounded-md border border-line bg-surface p-6">
        <div>
          <h1 className="text-title font-semibold">Case review</h1>
          <p className="mt-1 text-small text-ink-2">For the designated reviewer. This login is separate from the authorities dashboard.</p>
        </div>
        <div>
          <label htmlFor="ru" className="text-small font-semibold">
            Username
          </label>
          <input id="ru" className="field mt-1 !min-h-11" autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} />
        </div>
        <div>
          <label htmlFor="rp" className="text-small font-semibold">
            Password
          </label>
          <input id="rp" className="field mt-1 !min-h-11" type="password" autoComplete="current-password" value={p} onChange={(e) => setP(e.target.value)} />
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

function DecisionForm({ detail, onDecide }: { detail: Detail; onDecide: (decision: "clear" | "hold", reason: string) => Promise<string | null> }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const ready = reason.trim().length >= 5 && !busy;
  const decide = async (decision: "clear" | "hold") => {
    setBusy(true);
    const err = await onDecide(decision, reason.trim());
    setBusy(false);
    setMsg(err ? { ok: false, text: err } : { ok: true, text: "Decision saved." });
    if (!err) setReason("");
  };
  return (
    <section className="space-y-3 border-t border-line pt-5" aria-labelledby="decision-h">
      <h3 id="decision-h" className="label">
        Your decision
      </h3>
      <p className="max-w-prose text-ink-2">
        Look for signs of misuse only, not whether the allegation is true.{" "}
        {detail.press_waiting ? "Clearing sends the public summary to news outlets now." : "Clearing lets the case continue to its deadline as normal."}
      </p>
      <label htmlFor="reason" className="block font-semibold">
        Reason
      </label>
      <textarea
        id="reason"
        rows={3}
        maxLength={1000}
        className="field text-small"
        placeholder="What did you check, and why this decision?"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
      />
      <div className="flex flex-wrap items-center gap-3">
        <button className="btn btn-primary btn-compact" disabled={!ready} onClick={() => decide("clear")}>
          Clear for the press
        </button>
        <button className="btn btn-secondary btn-compact" disabled={!ready} onClick={() => decide("hold")}>
          Keep on hold
        </button>
        {msg && (
          <span className={`font-semibold ${msg.ok ? "text-safe-ink" : "text-danger-ink"}`} role="status">
            {msg.text}
          </span>
        )}
      </div>
    </section>
  );
}

export default function ReviewPage() {
  const [token, setToken] = useState<string | null>(null);
  const [cases, setCases] = useState<Case[] | null>(null);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [filter, setFilter] = useState<(typeof FILTERS)[number][0]>("waiting");
  const [sel, setSel] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [offline, setOffline] = useState(false);
  const detailRef = useRef<HTMLElement>(null);

  useEffect(() => setToken(store.get(TOKEN)), []);

  const logout = useCallback(() => {
    store.del(TOKEN);
    setToken(null);
    setCases(null);
    setSel(null);
    setDetail(null);
  }, []);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      const [q, a] = await Promise.all([
        api<{ cases: Case[] }>("/api/review/cases", { token }),
        api<{ entries: Entry[] }>("/api/review/audit", { token }),
      ]);
      setCases(q.cases);
      setEntries(a.entries);
      setOffline(false);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) logout();
      else setOffline(true);
    }
  }, [token, logout]);

  useEffect(() => {
    load();
    const t = setInterval(load, REFRESH_MS);
    return () => clearInterval(t);
  }, [load]);

  useEffect(() => {
    if (!token || !sel) return;
    let stale = false;
    api<Detail>(`/api/review/cases/${sel}`, { token })
      .then((d) => !stale && setDetail(d))
      .catch(() => !stale && setOffline(true));
    return () => {
      stale = true;
    };
  }, [token, sel]);

  const waiting = useMemo(
    () => (cases ?? []).filter((c) => c.state !== "cleared").sort((a, b) => Number(b.press_waiting) - Number(a.press_waiting) || Number(b.state === "open") - Number(a.state === "open")),
    [cases],
  );
  const cleared = useMemo(() => (cases ?? []).filter((c) => c.state === "cleared"), [cases]);

  const decide = async (decision: "clear" | "hold", reason: string) => {
    try {
      setDetail(await api<Detail>(`/api/review/cases/${sel}/decision`, { token: token!, body: { decision, reason } }));
      await load();
      return null;
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) logout();
      return e instanceof Error ? e.message : "Could not save";
    }
  };

  const select = (ref: string) => {
    if (ref !== sel) setDetail(null);
    setSel(ref);
    detailRef.current?.scrollTo({ top: 0 });
    setTimeout(() => detailRef.current?.focus({ preventScroll: true }), 50);
  };

  if (!token)
    return (
      <Login
        onToken={(t) => {
          store.set(TOKEN, t);
          setToken(t);
        }}
      />
    );

  const list = filter === "waiting" ? waiting : cleared;
  const counts = { waiting: waiting.length, cleared: cleared.length, audit: entries.length };

  return (
    <div className="flex min-h-0 flex-1 flex-col text-small">
      <h1 className="sr-only">Case review</h1>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-surface px-4 py-2 lg:px-6">
        <div role="group" aria-label="View" className="flex flex-wrap gap-1">
          {FILTERS.map(([k, label]) => (
            <button
              key={k}
              aria-pressed={filter === k}
              onClick={() => setFilter(k)}
              className={`min-h-9 rounded-sm px-2.5 text-caption font-semibold ${filter === k ? "bg-ink text-paper" : "text-ink-2 hover:bg-sunken"}`}
            >
              {label} <span className="tabular font-mono">{counts[k]}</span>
            </button>
          ))}
        </div>
        <p className="min-w-0 flex-1 truncate text-caption text-ink-2" role="status">
          {offline ? "Cannot reach the server. Trying again." : ""}
        </p>
        <button className="btn btn-secondary btn-compact" onClick={logout}>
          <LogOut size={16} strokeWidth={1.75} aria-hidden /> Sign out
        </button>
      </div>

      {filter === "audit" ? (
        <section className="scroll-thin min-h-0 flex-1 overflow-y-auto px-4 py-4 lg:px-6" aria-label="Audit log" tabIndex={0}>
          <p className="max-w-prose text-ink-2">Every flag, hold and decision, newest first. Entries cannot be changed or deleted.</p>
          {entries.length ? <History entries={entries} showCase /> : <p className="mt-4 text-muted">Nothing recorded yet.</p>}
        </section>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)] lg:grid-rows-[minmax(0,1fr)]">
          <section className="scroll-thin min-h-0 overflow-auto lg:border-r lg:border-line" aria-label="Cases">
            {list.length === 0 ? (
              <p className="px-4 py-6 text-muted lg:px-6">
                {cases === null ? "Loading cases…" : filter === "waiting" ? "No cases are waiting for review." : "No cases have been cleared yet."}
              </p>
            ) : (
              <ul className="divide-y divide-line">
                {list.map((c) => {
                  const press = pressLine(c);
                  return (
                    <li key={c.public_ref}>
                      <button
                        aria-current={sel === c.public_ref ? "true" : undefined}
                        onClick={() => select(c.public_ref)}
                        className={`block w-full px-4 py-3 text-left hover:bg-sunken lg:px-6 ${sel === c.public_ref ? "bg-info-soft" : ""}`}
                      >
                        <span className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono font-semibold">{c.public_ref}</span>
                          <StateChip state={c.state} />
                        </span>
                        <span className="mt-1 block text-ink-2">{c.signs.map((s) => SIGN[s] ?? s).join(", ")}</span>
                        <span className={`tabular mt-1 block text-caption ${press.tone}`}>{press.text}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section
            ref={detailRef}
            tabIndex={-1}
            className="scroll-thin min-h-0 overflow-y-auto border-t border-line bg-surface outline-none lg:border-t-0"
            aria-label="Case"
          >
            {!detail ? (
              <div className="px-6 py-10 text-ink-2">
                <h2 className="text-lead font-semibold text-ink">{sel ? "Loading…" : "Select a case"}</h2>
                {!sel && (
                  <p className="mt-1 max-w-prose">
                    These cases were already filed with the authorities. Only the step to news outlets waits for you.
                  </p>
                )}
              </div>
            ) : (
              <article className="space-y-6 px-6 py-6">
                <header>
                  <div className="flex flex-wrap items-center gap-3">
                    <h2 className="font-mono text-title font-semibold">{detail.public_ref}</h2>
                    <StateChip state={detail.state} />
                  </div>
                  <p className="mt-1 text-caption text-muted">Submitted {when(detail.submitted_at)}</p>
                  <p className={`tabular mt-2 ${pressLine(detail).tone}`}>{pressLine(detail).text}</p>
                </header>

                <section aria-labelledby="why-h">
                  <h3 id="why-h" className="label">
                    Why it was flagged
                  </h3>
                  <ul className="mt-2 flex flex-wrap gap-2">
                    {detail.signs.map((s) => (
                      <li key={s} className="chip bg-sunken text-ink-2">
                        {SIGN[s] ?? s}
                      </li>
                    ))}
                  </ul>
                  <p className="mt-2 max-w-prose text-body">{detail.explanation}</p>
                  <p className="mt-1 text-caption text-muted">Written by an AI model. It can be wrong.</p>
                </section>

                {detail.facts && (
                  <dl className="grid grid-cols-[8.5rem_1fr] gap-x-4 gap-y-2 border-y border-line py-4">
                    {factRows(detail.facts).map(([k, v]) => (
                      <div key={k} className="contents">
                        <dt className="text-muted">{k}</dt>
                        <dd className="tabular">{v}</dd>
                      </div>
                    ))}
                    {detail.linked.length > 0 && (
                      <div className="contents">
                        <dt className="text-muted">Linked reports</dt>
                        <dd className="font-mono [overflow-wrap:anywhere]">{detail.linked.join(", ")}</dd>
                      </div>
                    )}
                  </dl>
                )}

                <section aria-labelledby="summary-h">
                  <h3 id="summary-h" className="label">
                    Public summary
                  </h3>
                  <p className="mt-2 max-w-prose whitespace-pre-wrap text-body leading-relaxed" dir="auto">
                    {detail.public_text ?? "Held back by the privacy checks, so nothing will be published."}
                  </p>
                </section>

                {detail.state !== "cleared" && <DecisionForm key={detail.public_ref} detail={detail} onDecide={decide} />}

                <section aria-labelledby="rhistory-h" className="border-t border-line pt-5">
                  <h3 id="rhistory-h" className="label">
                    History
                  </h3>
                  <History entries={detail.history} />
                </section>
              </article>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
