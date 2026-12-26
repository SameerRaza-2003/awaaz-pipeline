"use client";

import { LogOut } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { DeliverySummary, Entry, History, human, Login, Outcome, OUTCOME, OutcomeChip, Report, StatusChip, when } from "@/components/oversight/parts";
import { ReportDetail, ReportPanel } from "@/components/oversight/ReportPanel";
import { api, ApiError, store } from "@/lib/api";

type Listing = { reports: Report[]; total: number; waiting: number; offices: string[]; statuses: string[] };
type Filters = { authority: string; status: string; from: string; to: string; outcome: string };

const TOKEN = "awaaz_oversight_token";
const REFRESH_MS = 10_000;
const TABS = [
  ["reports", "Reports"],
  ["audit", "Audit log"],
] as const;
const NO_FILTERS: Filters = { authority: "", status: "", from: "", to: "", outcome: "" };

/** The start of a chosen day in the reader's own time zone; `plus` 1 gives the end of it. */
function dayStart(date: string, plus = 0): string {
  const d = new Date(`${date}T00:00:00`);
  d.setDate(d.getDate() + plus);
  return d.toISOString();
}

function query(f: Filters): string {
  const q = new URLSearchParams();
  if (f.authority) q.set("authority", f.authority);
  if (f.status) q.set("status", f.status);
  if (f.outcome) q.set("outcome", f.outcome);
  if (f.from) q.set("from", dayStart(f.from));
  if (f.to) q.set("to", dayStart(f.to, 1));
  return q.toString();
}

function FilterBar({ filters, listing, onChange }: { filters: Filters; listing: Listing | null; onChange: (f: Filters) => void }) {
  const set = (k: keyof Filters) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => onChange({ ...filters, [k]: e.target.value });
  const field = "field mt-1 !min-h-10 !py-1.5 text-small";
  const select = (k: "authority" | "status" | "outcome", label: string, all: string, options: [string, string][]) => (
    <label className="min-w-0 flex-1 basis-40 text-caption font-semibold text-ink-2">
      {label}
      <select className={field} value={filters[k]} onChange={set(k)}>
        <option value="">{all}</option>
        {options.map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <div role="group" aria-label="Filter status reports" className="flex flex-wrap items-end gap-3 border-b border-line bg-surface px-4 py-3 lg:px-6">
      {select("authority", "Authority", "All authorities", (listing?.offices ?? []).map((o) => [o, o]))}
      {select("status", "New status", "Any status", (listing?.statuses ?? []).map((s) => [s, human(s)]))}
      <label className="basis-36 text-caption font-semibold text-ink-2">
        Changed from
        <input type="date" className={field} value={filters.from} max={filters.to || undefined} onChange={set("from")} />
      </label>
      <label className="basis-36 text-caption font-semibold text-ink-2">
        Changed until
        <input type="date" className={field} value={filters.to} min={filters.from || undefined} onChange={set("to")} />
      </label>
      {select("outcome", "Outcome", "Any outcome", (Object.keys(OUTCOME) as Outcome[]).map((o) => [o, OUTCOME[o].label]))}
      <button className="btn btn-quiet btn-compact" disabled={!Object.values(filters).some(Boolean)} onClick={() => onChange(NO_FILTERS)}>
        Clear filters
      </button>
    </div>
  );
}

export default function OversightPage() {
  const [token, setToken] = useState<string | null>(null);
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [listing, setListing] = useState<Listing | null>(null);
  const [offline, setOffline] = useState(false);
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("reports");
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [sel, setSel] = useState<number | null>(null);
  const [detail, setDetail] = useState<ReportDetail | null>(null);
  const panelRef = useRef<HTMLElement>(null);
  const [tick, setTick] = useState(0); // bumped by the timer and after every action, to load again

  useEffect(() => setToken(store.get(TOKEN)), []);
  useEffect(() => {
    const t = setInterval(() => setTick((n) => n + 1), REFRESH_MS);
    return () => clearInterval(t);
  }, []);

  const logout = useCallback(() => {
    store.del(TOKEN);
    setToken(null);
    setListing(null);
    setEntries(null);
    setSel(null);
    setDetail(null);
    setFilters(NO_FILTERS);
  }, []);

  const failed = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) logout();
      else setOffline(true);
    },
    [logout],
  );

  useEffect(() => {
    if (!token) return;
    let stale = false; // an answer for older filters must not replace a newer one
    api<Listing>(`/api/oversight/reports?${query(filters)}`, { token })
      .then((l) => {
        if (stale) return;
        setListing(l);
        setOffline(false);
      })
      .catch((e) => !stale && failed(e));
    return () => {
      stale = true;
    };
  }, [token, filters, tick, failed]);

  useEffect(() => {
    if (!token || sel === null) return;
    let stale = false;
    api<ReportDetail>(`/api/oversight/reports/${sel}`, { token })
      .then((d) => !stale && setDetail(d))
      .catch((e) => !stale && failed(e));
    return () => {
      stale = true;
    };
  }, [token, sel, tick, failed]);

  useEffect(() => {
    if (!token || tab !== "audit") return;
    let stale = false;
    api<{ entries: Entry[] }>("/api/oversight/audit", { token })
      .then((a) => !stale && setEntries(a.entries))
      .catch((e) => !stale && failed(e));
    return () => {
      stale = true;
    };
  }, [token, tab, tick, failed]);

  const act = async (path: string, body: unknown) => {
    try {
      setDetail(await api<ReportDetail>(path, { token: token!, body }));
      setTick((n) => n + 1);
      return null;
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) logout();
      return e instanceof Error ? e.message : "Could not save";
    }
  };

  const requestContact = async (reason: string) => {
    try {
      return await api<{ name: string; contact: string; instructions: string }>(`/api/oversight/reports/${sel}/contact`, { token: token!, body: { reason } });
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) logout();
      throw e;
    } finally {
      setTick((n) => n + 1); // the audit log below shows this request
    }
  };

  const select = (id: number) => {
    if (id !== sel) setDetail(null);
    setSel(id);
    panelRef.current?.scrollTo({ top: 0 });
    setTimeout(() => panelRef.current?.focus({ preventScroll: true }), 50);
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

  const reports = listing?.reports ?? [];
  const filtered = Object.values(filters).some(Boolean);

  return (
    <div className="flex min-h-0 flex-1 flex-col text-small">
      <h1 className="sr-only">Status reports</h1>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-surface px-4 py-2 lg:px-6">
        <div role="group" aria-label="View" className="flex flex-wrap gap-1">
          {TABS.map(([k, label]) => (
            <button
              key={k}
              aria-pressed={tab === k}
              onClick={() => setTab(k)}
              className={`min-h-9 rounded-sm px-2.5 text-caption font-semibold ${tab === k ? "bg-ink text-paper" : "text-ink-2 hover:bg-sunken"}`}
            >
              {label}
            </button>
          ))}
        </div>
        <p className="min-w-0 flex-1 truncate text-caption text-ink-2" role="status">
          {offline
            ? "Cannot reach the server. Trying again."
            : listing && `${listing.waiting} to verify. ${reports.length < listing.total ? `Showing the newest ${reports.length} of ${listing.total}.` : ""}`}
        </p>
        <button className="btn btn-secondary btn-compact" onClick={logout}>
          <LogOut size={16} strokeWidth={1.75} aria-hidden /> Sign out
        </button>
      </div>

      {tab === "audit" ? (
        <section className="scroll-thin min-h-0 flex-1 overflow-y-auto px-4 py-4 lg:px-6" aria-label="Audit log" tabIndex={0}>
          <p className="max-w-prose text-ink-2">Every status change and every oversight action, newest first. Entries cannot be changed or deleted.</p>
          {entries?.length ? <History entries={entries} showCase /> : <p className="mt-4 text-muted">{entries ? "Nothing recorded yet." : "Loading…"}</p>}
        </section>
      ) : (
        <>
          <FilterBar filters={filters} listing={listing} onChange={setFilters} />
          <div className="flex min-h-0 flex-1 flex-col lg:grid lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)]">
            <section className="scroll-thin min-h-0 overflow-auto lg:border-r lg:border-line" aria-label="Status reports" tabIndex={0}>
              <table className="w-full border-collapse text-left">
                <caption className="sr-only">Status reports, newest first. Select a row to open the report.</caption>
                <thead className="sticky top-0 z-(--z-sticky) border-b border-line-strong bg-paper">
                  <tr>
                    {["Case", "Change", "Authority", "Deadline", "Delivery", "Outcome"].map((h) => (
                      <th key={h} scope="col" className="label px-3 py-2 !text-ink-2 first:pl-4 lg:first:pl-6">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {reports.length === 0 && (
                    <tr>
                      <td colSpan={6} className="px-4 py-6 text-muted lg:px-6">
                        {!listing ? "Loading reports…" : filtered ? "No reports match these filters." : "No reports yet. One arrives each time an authority changes a complaint's status."}
                      </td>
                    </tr>
                  )}
                  {reports.map((r) => (
                    <tr
                      key={r.id}
                      tabIndex={0}
                      aria-selected={sel === r.id}
                      onClick={() => select(r.id)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          select(r.id);
                        }
                        if (e.key === "ArrowDown") (e.currentTarget.nextElementSibling as HTMLElement | null)?.focus();
                        if (e.key === "ArrowUp") (e.currentTarget.previousElementSibling as HTMLElement | null)?.focus();
                      }}
                      className={`cursor-pointer align-top hover:bg-sunken ${sel === r.id ? "bg-info-soft" : ""}`}
                    >
                      <td className="py-2.5 pl-4 pr-3 lg:pl-6">
                        <span className="block whitespace-nowrap font-mono font-semibold">{r.public_ref}</span>
                        <span className="tabular block whitespace-nowrap text-caption text-muted">{when(r.changed_at)}</span>
                      </td>
                      <td className="px-3 py-2.5">
                        <span className="block text-caption text-muted">{human(r.previous_status)} to</span>
                        <StatusChip status={r.new_status} />
                      </td>
                      <td className="px-3 py-2.5">{r.office}</td>
                      <td className={`px-3 py-2.5 ${r.deadline_passed ? "font-semibold text-danger-ink" : "text-ink-2"}`}>{r.deadline_passed ? "Had passed" : "Not passed"}</td>
                      <td className="px-3 py-2.5">
                        <DeliverySummary deliveries={r.deliveries} />
                      </td>
                      <td className="px-3 py-2.5">
                        <OutcomeChip outcome={r.outcome} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>

            <section
              ref={panelRef}
              tabIndex={-1}
              className="scroll-thin min-h-0 overflow-y-auto border-t border-line bg-surface outline-none lg:border-t-0"
              aria-label="Report"
            >
              {detail ? (
                <ReportPanel key={detail.id} report={detail} act={act} requestContact={requestContact} />
              ) : (
                <div className="px-6 py-10 text-ink-2">
                  <h2 className="text-lead font-semibold text-ink">{sel ? "Loading…" : "Select a report"}</h2>
                  {!sel && <p className="mt-1 max-w-prose">Open a report to compare it with the case and record your findings.</p>}
                </div>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}
