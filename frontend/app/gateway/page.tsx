"use client";

import { LogOut } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, store } from "@/lib/api";
import { PasswordField, signInError } from "@/components/PasswordField";

type Option = { value: string; label: string; note: string };
type Control = {
  key: string;
  group: string;
  label: string;
  kind: "text" | "choice" | "bool" | "number" | "agents";
  help: string;
  options: Option[];
  needs: "" | "hosted" | "ml" | "ollama";
  minimum: number | null;
  maximum: number | null;
};
type Agent = { name: string; model: string; local: boolean; hosted_only: boolean };
type Provider = { ready: boolean; detail?: string; configured?: boolean; models?: string[]; url?: string };
type Entry = { id: number; ts: string; actor: string; action: string; subject: string; data: Record<string, any> };
type Status = {
  controls: Control[];
  values: Record<string, any>;
  defaults: Record<string, any>;
  overridden: Record<string, { by: string; at: string }>;
  agents: Agent[];
  presets: { name: string; label: string; description: string; active: boolean }[];
  providers: { hosted: Provider; ml: Provider; ollama: Provider };
  history: Entry[];
};

const TOKEN = "awaaz_review_token"; // same staff login as case review
const GROUPS: [string, string, string][] = [
  ["trained", "Trained models", "Where the local ML server runs. Every trained model below needs it."],
  ["privacy", "Privacy", "How identifying details are found before anything is published."],
  ["drafting", "Public summary", "Who writes the anonymised description that communities and the press see."],
  ["classifier", "Report classifier", "Harassment type and urgency from the survivor's own words."],
  ["matching", "Matching and duplicates", "Which communities receive a case, and which reports tell the same story."],
  ["agents", "Agents", "Which language model each agent uses."],
];
const AGENT_LABEL: Record<string, string> = {
  intake_agent: "Intake interview",
  drafting_agent: "Drafting",
  privacy_guard: "Privacy review",
  matching_agent: "Community matching",
  misuse_agent: "Misuse check",
  police_dispatch_agent: "Filing with authorities",
  police_status_agent: "Status updates",
  gmail_agent_communities: "Emails to communities",
  gmail_agent_news: "Emails to the press",
  location_agent: "Location (emergency)",
  alert_agent: "Alerts (emergency)",
};
const NEEDS: Record<string, keyof Status["providers"]> = { hosted: "hosted", ml: "ml", ollama: "ollama" };

const when = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const show = (v: any) => (v === "" || v === null || v === undefined ? "(empty)" : typeof v === "boolean" ? (v ? "On" : "Off") : String(v));

function Login({ onToken }: { onToken: (t: string) => void }) {
  const [u, setU] = useState("");
  const [p, setP] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      onToken((await api<{ token: string }>("/api/review/login", { body: { username: u, password: p } })).token);
    } catch (e) {
      setErr(signInError(e));
    }
  };
  return (
    <div className="flex flex-1 items-center justify-center px-5 py-10">
      <form onSubmit={submit} className="w-full max-w-sm space-y-5 rounded-md border border-line bg-surface p-6">
        <div>
          <h1 className="text-title font-semibold">AI Control Center</h1>
          <p className="mt-1 text-small text-ink-2">Choose which model serves each task. Sign in with the reviewer account.</p>
        </div>
        <div>
          <label htmlFor="gu" className="text-small font-semibold">
            Username
          </label>
          <input id="gu" className="field mt-1 !min-h-11" autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} />
        </div>
        <div>
          <label htmlFor="gp" className="text-small font-semibold">
            Password
          </label>
          <PasswordField id="gp" compact value={p} onChange={setP} />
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

function ProviderCard({ title, p, ready, notReady, models }: { title: string; p: Provider; ready: string; notReady: string; models?: string[] }) {
  return (
    <div className="min-w-0 rounded-md border border-line bg-surface p-4">
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-semibold">{title}</h3>
        <span className={`chip ${p.ready ? "bg-safe-soft text-safe-ink" : "bg-hold-soft text-hold"}`}>{p.ready ? "Ready" : "Not available"}</span>
      </div>
      <p className="mt-1 text-caption text-ink-2 [overflow-wrap:anywhere]">{p.ready ? ready : notReady}</p>
      {models && models.length > 0 && <p className="mt-1 font-mono text-caption text-muted [overflow-wrap:anywhere]">{models.join(", ")}</p>}
    </div>
  );
}

function ControlField({
  c,
  value,
  fallback,
  changed,
  overridden,
  error,
  ollamaModels,
  onChange,
  onReset,
}: {
  c: Control;
  value: any;
  fallback: any;
  changed: boolean;
  overridden: { by: string; at: string } | undefined;
  error?: string;
  ollamaModels: string[];
  onChange: (v: any) => void;
  onReset: () => void;
}) {
  const id = `g-${c.key}`;
  return (
    <div className="space-y-2 py-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        {c.kind === "bool" ? (
          <label htmlFor={id} className="flex min-h-9 cursor-pointer items-center gap-3 font-semibold">
            <input id={id} type="checkbox" className="size-5 accent-[var(--ink)]" checked={!!value} onChange={(e) => onChange(e.target.checked)} />
            {c.label}
          </label>
        ) : (
          <label htmlFor={c.kind === "choice" ? undefined : id} className="font-semibold" id={`${id}-l`}>
            {c.label}
          </label>
        )}
        <span className="flex flex-wrap items-center gap-2 text-caption">
          {changed && <span className="chip bg-info-soft text-info">Unsaved</span>}
          {!changed && overridden && (
            <span className="text-muted">
              Changed by {overridden.by}, {when(overridden.at)}
            </span>
          )}
          {(overridden || changed) && (
            <button type="button" className="font-semibold text-ink-2 underline underline-offset-4 hover:text-ink" onClick={onReset}>
              Use default ({show(fallback)})
            </button>
          )}
        </span>
      </div>
      {c.help && <p className="max-w-prose text-caption text-ink-2">{c.help}</p>}
      {c.kind === "choice" && (
        <div role="radiogroup" aria-labelledby={`${id}-l`} className="grid gap-2">
          {c.options.map((o) => (
            <label
              key={o.value}
              className={`flex cursor-pointer gap-3 rounded-sm border p-3 ${value === o.value ? "border-ink bg-sunken" : "border-line hover:bg-sunken"}`}
            >
              <input type="radio" name={id} className="mt-1 size-4 accent-[var(--ink)]" checked={value === o.value} onChange={() => onChange(o.value)} />
              <span className="min-w-0">
                <span className="block font-semibold">{o.label}</span>
                {o.note && <span className="block text-caption text-ink-2">{o.note}</span>}
              </span>
            </label>
          ))}
        </div>
      )}
      {c.kind === "text" && (
        <>
          <input
            id={id}
            className="field max-w-xl font-mono !min-h-10 text-small"
            value={value ?? ""}
            list={c.key === "local_llm_model" ? "ollama-models" : c.options.length ? `${id}-options` : undefined}
            onChange={(e) => onChange(e.target.value)}
            spellCheck={false}
          />
          {c.options.length > 0 && (
            <>
              <datalist id={`${id}-options`}>
                {c.options.map((o) => (
                  <option key={o.value} value={o.value} label={o.label} />
                ))}
              </datalist>
              <ul className="max-w-xl space-y-1 text-caption text-ink-2">
                {c.options.map((o) => (
                  <li key={o.value}>
                    <button
                      type="button"
                      className={`font-semibold underline underline-offset-4 hover:text-ink ${value === o.value ? "text-ink" : ""}`}
                      onClick={() => onChange(o.value)}
                    >
                      {o.label}
                    </button>
                    : {o.note}
                  </li>
                ))}
              </ul>
            </>
          )}
          {c.key === "local_llm_model" && (
            <datalist id="ollama-models">
              {ollamaModels.map((m) => (
                <option key={m} value={m} />
              ))}
            </datalist>
          )}
        </>
      )}
      {c.kind === "number" && (
        <input
          id={id}
          type="number"
          className="field w-32 font-mono !min-h-10"
          step={0.01}
          min={c.minimum ?? undefined}
          max={c.maximum ?? undefined}
          value={value ?? ""}
          onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))}
        />
      )}
      {error && (
        <p className="text-caption font-semibold text-danger-ink" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

function AgentTable({ agents, listed, onToggle }: { agents: Agent[]; listed: string[]; onToggle: (name: string, local: boolean) => void }) {
  return (
    <div className="overflow-x-auto rounded-md border border-line">
      <table className="w-full text-left">
        <thead className="text-caption text-muted">
          <tr className="border-b border-line">
            <th className="px-3 py-2 font-semibold">Agent</th>
            <th className="px-3 py-2 font-semibold">Runs on</th>
            <th className="px-3 py-2 font-semibold">Model now</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {agents.map((a) => {
            const local = listed.includes(a.name);
            return (
              <tr key={a.name}>
                <td className="px-3 py-2">
                  <span className="block font-semibold">{AGENT_LABEL[a.name] ?? a.name}</span>
                  <span className="font-mono text-caption text-muted">{a.name}</span>
                </td>
                <td className="px-3 py-2">
                  {a.hosted_only ? (
                    <span className="text-caption text-ink-2">Hosted only: the local model failed this agent&apos;s tool calls</span>
                  ) : (
                    <div role="group" aria-label={`${AGENT_LABEL[a.name] ?? a.name} runs on`} className="inline-flex rounded-sm border border-line p-0.5">
                      {[false, true].map((l) => (
                        <button
                          key={String(l)}
                          type="button"
                          aria-pressed={local === l}
                          onClick={() => onToggle(a.name, l)}
                          className={`min-h-8 rounded-sm px-3 text-caption font-semibold ${local === l ? "bg-ink text-paper" : "text-ink-2 hover:bg-sunken"}`}
                        >
                          {l ? "Local" : "Hosted"}
                        </button>
                      ))}
                    </div>
                  )}
                </td>
                <td className="px-3 py-2 font-mono text-caption text-ink-2 [overflow-wrap:anywhere]">{a.model}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default function GatewayPage() {
  const [token, setToken] = useState<string | null>(null);
  const [st, setSt] = useState<Status | null>(null);
  const [draft, setDraft] = useState<Record<string, any>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [offline, setOffline] = useState(false);

  useEffect(() => setToken(store.get(TOKEN)), []);

  const logout = useCallback(() => {
    store.del(TOKEN);
    setToken(null);
    setSt(null);
  }, []);

  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) return logout();
      if (e instanceof ApiError && e.status === 422) {
        try {
          const errs = JSON.parse(e.message).errors as Record<string, string>;
          setErrors(errs);
          setMsg({ ok: false, text: errs.preset ? "Unknown preset." : "Nothing was saved. Fix the fields marked below." });
          return;
        } catch {}
      }
      setMsg({ ok: false, text: "Could not reach the server. Nothing was changed." });
    },
    [logout],
  );

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setSt(await api<Status>("/api/gateway", { token }));
      setOffline(false);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) logout();
      else setOffline(true);
    }
  }, [token, logout]);

  useEffect(() => {
    load();
  }, [load]);

  const valueOf = (key: string) => (st ? (key in draft ? (draft[key] === null ? st.defaults[key] : draft[key]) : st.values[key]) : undefined);
  const pending = Object.keys(draft).length;

  const change = (key: string, v: any) => {
    setMsg(null);
    setErrors((e) => {
      const next = { ...e };
      delete next[key];
      return next;
    });
    setDraft((d) => {
      const next = { ...d };
      if (st && v === st.values[key]) delete next[key];
      else next[key] = v;
      return next;
    });
  };
  const reset = (key: string) => {
    setMsg(null);
    setDraft((d) => {
      const next = { ...d };
      if (st && st.overridden[key]) next[key] = null;
      else delete next[key];
      return next;
    });
  };

  const save = async () => {
    setBusy(true);
    setErrors({});
    try {
      setSt(await api<Status>("/api/gateway", { token: token!, method: "PUT", body: { changes: draft } }));
      setDraft({});
      setMsg({ ok: true, text: "Saved. New requests use these models now." });
    } catch (e) {
      fail(e);
    }
    setBusy(false);
  };

  const preset = async (name: string, label: string) => {
    setBusy(true);
    setErrors({});
    try {
      setSt(await api<Status>("/api/gateway/preset", { token: token!, body: { name } }));
      setDraft({});
      setMsg({ ok: true, text: `Applied "${label}". New requests use these models now.` });
    } catch (e) {
      fail(e);
    }
    setBusy(false);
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

  if (!st)
    return (
      <div className="flex flex-1 items-center justify-center px-5 py-10 text-ink-2">
        {offline ? "Cannot reach the server. Reload to try again." : "Loading the AI Control Center…"}
      </div>
    );

  const listed = String(valueOf("local_llm_agents") ?? "").split(",").filter(Boolean);
  const missing = (c: Control) => {
    const p = c.needs ? st.providers[NEEDS[c.needs]] : null;
    return p && !p.ready;
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col text-small">
      <h1 className="sr-only">AI Control Center</h1>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-surface px-4 py-2 lg:px-6">
        <p className="min-w-0 flex-1 text-caption text-ink-2">Changes apply to new requests at once and are recorded in the audit log.</p>
        <button className="btn btn-secondary btn-compact" onClick={load}>
          Refresh
        </button>
        <button className="btn btn-secondary btn-compact" onClick={logout}>
          <LogOut size={16} strokeWidth={1.75} aria-hidden /> Sign out
        </button>
      </div>

      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-4xl space-y-10 px-4 py-6 pb-28 lg:px-6">
          <section aria-labelledby="prov-h" className="space-y-3">
            <h2 id="prov-h" className="text-lead font-semibold">
              Providers
            </h2>
            <div className="grid gap-3 sm:grid-cols-3">
              <ProviderCard title="Hosted LLM (OpenRouter)" p={st.providers.hosted} ready="API key set" notReady={st.providers.hosted.detail ?? "Not configured"} />
              <ProviderCard
                title="Trained models (ML server)"
                p={st.providers.ml}
                ready={`Running at ${st.providers.ml.url}`}
                notReady={st.providers.ml.configured ? `Nothing answering at ${st.providers.ml.url}. Start ml/awaazbench/serve.py.` : "No server address set. Choose a preset or set it below."}
                models={st.providers.ml.models}
              />
              <ProviderCard
                title="Local LLM (Ollama)"
                p={st.providers.ollama}
                ready={`Running at ${st.providers.ollama.url}`}
                notReady={`Nothing answering at ${st.providers.ollama.url}. Start Ollama.`}
                models={st.providers.ollama.models}
              />
            </div>
          </section>

          <section aria-labelledby="pre-h" className="space-y-3">
            <h2 id="pre-h" className="text-lead font-semibold">
              Presets
            </h2>
            <div className="grid gap-3 md:grid-cols-3">
              {st.presets.map((p) => (
                <div
                  key={p.name}
                  className={`flex min-w-0 flex-col gap-3 rounded-md border bg-surface p-4 ${p.active ? "border-accent ring-1 ring-accent" : "border-line"}`}
                >
                  <div className="flex-1">
                    <h3 className="flex flex-wrap items-center gap-2 font-semibold">
                      {p.label}
                      {p.active && <span className="chip bg-accent-soft text-accent-ink">In use</span>}
                    </h3>
                    <p className="mt-1 text-caption text-ink-2">{p.description}</p>
                  </div>
                  {p.active ? (
                    <p className="text-caption text-muted">Every setting matches this preset.</p>
                  ) : (
                    <button className="btn btn-secondary btn-compact self-start" disabled={busy} onClick={() => preset(p.name, p.label)}>
                      Apply {p.label}
                    </button>
                  )}
                </div>
              ))}
            </div>
          </section>

          {GROUPS.map(([g, title, intro]) => {
            const controls = st.controls.filter((c) => c.group === g);
            return (
              <section key={g} aria-labelledby={`grp-${g}`}>
                <h2 id={`grp-${g}`} className="text-lead font-semibold">
                  {title}
                </h2>
                <p className="mt-1 max-w-prose text-ink-2">{intro}</p>
                <div className="mt-2 divide-y divide-line border-y border-line">
                  {controls.map((c) =>
                    c.kind === "agents" ? (
                      <div key={c.key} className="space-y-2 py-4">
                        <div className="flex flex-wrap items-baseline justify-between gap-2">
                          <span className="font-semibold">{c.label}</span>
                          {(st.overridden[c.key] || c.key in draft) && (
                            <button type="button" className="text-caption font-semibold text-ink-2 underline underline-offset-4 hover:text-ink" onClick={() => reset(c.key)}>
                              Use default ({show(st.defaults[c.key])})
                            </button>
                          )}
                        </div>
                        <p className="max-w-prose text-caption text-ink-2">{c.help}</p>
                        {listed.length > 0 && missing(c) && (
                          <p className="text-caption font-semibold text-hold">Ollama is not answering: agents set to Local will fail and use their fixed-template fallback.</p>
                        )}
                        <AgentTable
                          agents={st.agents}
                          listed={listed}
                          onToggle={(name, local) => {
                            const next = st.agents.map((a) => a.name).filter((n) => (n === name ? local : listed.includes(n)));
                            change(c.key, next.join(","));
                          }}
                        />
                        <p className="text-caption text-muted">&ldquo;Model now&rdquo; shows the saved routing; unsaved changes apply after Save.</p>
                        {errors[c.key] && (
                          <p className="text-caption font-semibold text-danger-ink" role="alert">
                            {errors[c.key]}
                          </p>
                        )}
                      </div>
                    ) : (
                      <div key={c.key}>
                        <ControlField
                          c={c}
                          value={valueOf(c.key)}
                          fallback={st.defaults[c.key]}
                          changed={c.key in draft}
                          overridden={st.overridden[c.key]}
                          error={errors[c.key]}
                          ollamaModels={st.providers.ollama.models ?? []}
                          onChange={(v) => change(c.key, v)}
                          onReset={() => reset(c.key)}
                        />
                        {missing(c) && valueOf(c.key) !== st.defaults[c.key] && ["choice", "bool"].includes(c.kind) && (
                          <p className="-mt-2 pb-3 text-caption font-semibold text-hold">
                            The provider this needs is not available, so the app will use its fallback until it is.
                          </p>
                        )}
                      </div>
                    ),
                  )}
                </div>
              </section>
            );
          })}

          <section aria-labelledby="hist-h">
            <h2 id="hist-h" className="text-lead font-semibold">
              Recent changes
            </h2>
            {st.history.length === 0 ? (
              <p className="mt-2 text-muted">No changes yet. The app is using the values from .env.</p>
            ) : (
              <ol className="mt-2 divide-y divide-line">
                {st.history.map((e) => (
                  <li key={e.id} className="grid grid-cols-[7.5rem_1fr] items-baseline gap-3 py-2">
                    <span className="tabular font-mono text-caption text-muted">{when(e.ts)}</span>
                    <span className="min-w-0 [overflow-wrap:anywhere]">
                      <span className="font-semibold">{st.controls.find((c) => c.key === e.subject)?.label ?? e.subject}</span>
                      {": "}
                      {show(e.data.from)} → {show(e.data.to)} <span className="text-ink-2">by {e.actor}</span>
                    </span>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      </div>

      <div className="sticky bottom-0 flex flex-wrap items-center gap-3 border-t border-line bg-surface px-4 py-3 lg:px-6">
        <span className="min-w-0 flex-1" role="status">
          {msg ? (
            <span className={`font-semibold ${msg.ok ? "text-safe-ink" : "text-danger-ink"}`}>{msg.text}</span>
          ) : (
            <span className="text-ink-2">{pending ? `${pending} unsaved ${pending === 1 ? "change" : "changes"}` : "No unsaved changes"}</span>
          )}
        </span>
        <button
          className="btn btn-secondary btn-compact"
          disabled={!pending || busy}
          onClick={() => {
            setDraft({});
            setErrors({});
            setMsg(null);
          }}
        >
          Discard
        </button>
        <button className="btn btn-primary btn-compact" disabled={!pending || busy} onClick={save}>
          {busy ? "Saving…" : "Save changes"}
        </button>
      </div>
    </div>
  );
}
