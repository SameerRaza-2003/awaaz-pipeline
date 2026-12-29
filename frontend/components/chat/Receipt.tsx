"use client";

import { Check, Copy, Loader2, RotateCcw } from "lucide-react";
import { useState } from "react";
import { Health, Receipt as R } from "@/lib/api";
import { fmtCountdown } from "@/lib/workflow";
import { ICON, STROKE } from "./parts";

type Props = {
  receipt: R | null;
  dueAt: string | undefined;
  outcome: string | null;
  held: boolean;
  cancelled: boolean;
  now: number;
  busy: boolean;
  health: Health | null;
  onCancel: () => void;
  contactShared: boolean;
  onWithdrawContact: () => void;
  onFastForward: () => void;
  onNewSession: () => void;
};

export function Receipt({ receipt, dueAt, outcome, held, cancelled, now, busy, health, onCancel, contactShared, onWithdrawContact, onFastForward, onNewSession }: Props) {
  const [copied, setCopied] = useState<"yes" | "select" | null>(null);
  const [confirm, setConfirm] = useState<"escalation" | "contact" | null>(null);
  if (!receipt)
    return (
      <p className="flex items-center gap-3 text-lead" role="status">
        <Loader2 size={ICON.lg} strokeWidth={STROKE} className="animate-spin text-info" aria-hidden /> Sending your report…
      </p>
    );

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(receipt.public_ref);
      setCopied("yes");
    } catch {
      // Clipboard refused (an older browser, or a page that is not https): select it so she can copy it herself.
      const el = document.getElementById("receipt-ref");
      if (el) window.getSelection()?.selectAllChildren(el);
      setCopied("select");
    }
    setTimeout(() => setCopied(null), 4000);
  };
  const cd = fmtCountdown(dueAt, now);

  return (
    <section className="appear space-y-6" aria-labelledby="receipt-title">
      <div>
        <p className="label !text-safe-ink">Sent</p>
        <h2 id="receipt-title" className="mt-1 text-title font-semibold">
          Your report was sent.
        </h2>
        <div className="mt-3 flex items-center gap-3">
          <span className="text-small text-ink-2">Reference</span>
          <span id="receipt-ref" className="tabular select-all font-mono text-lead font-semibold">
            {receipt.public_ref}
          </span>
          <button className="btn btn-quiet btn-compact !px-1" onClick={copy}>
            {copied === "yes" ? <Check size={ICON.sm} strokeWidth={2.25} aria-hidden /> : <Copy size={ICON.sm} strokeWidth={STROKE} aria-hidden />}
            {copied === "yes" ? "Copied" : "Copy"}
          </button>
        </div>
        <p className="mt-1 text-small text-muted" role="status">
          {copied === "select" ? "Copying was blocked, so the reference is selected: copy it from your keyboard or menu." : "Keep this reference. It never contains your name."}
        </p>
      </div>

      <dl className="divide-y divide-line border-y border-line">
        <div className="py-3">
          <dt className="label">Authorities</dt>
          <dd className="mt-1 text-body">{receipt.police_submitted ? "Your complaint is on the authorities dashboard." : "Submission pending."}</dd>
        </div>
        <div className="py-3">
          <dt className="label">Activist groups</dt>
          <dd className="mt-1 text-body">
            {receipt.public_on_hold ? (
              <span className="text-hold">The public summary was held back by the privacy checks. Nothing was shared publicly.</span>
            ) : receipt.no_match ? (
              "No group matched this case closely enough, so none were emailed."
            ) : receipt.communities && receipt.communities.length > 0 ? (
              <ul className="space-y-2">
                {receipt.communities.map((c) => (
                  <li key={c.name}>
                    <span className="flex items-baseline justify-between gap-3">
                      <span className="font-semibold">{c.name}</span>
                      <span className="tabular shrink-0 font-mono text-caption text-muted">match {c.score.toFixed(2)}</span>
                    </span>
                    <span className="block text-small text-ink-2">{c.reason}</span>
                  </li>
                ))}
              </ul>
            ) : (
              "None."
            )}
          </dd>
        </div>
        {receipt.authority && (
          <div className="py-3">
            <dt className="label">Communities</dt>
            <dd className="mt-1 text-body">
              The social-media version was{" "}
              {receipt.authority.status === "sent" ? "emailed to" : receipt.authority.status === "dry_run" ? "prepared for (dry run)" : "queued for"} the
              relevant communities.
            </dd>
          </div>
        )}
        {(dueAt || outcome || held || cancelled) && (
          <div className="py-3">
            <dt className="label">News outlets</dt>
            <dd className="mt-1 text-body">
              {cancelled ? (
                "You cancelled the news escalation."
              ) : held ? (
                <>
                  The deadline has passed without action. A person checks this case before the public summary goes to news outlets. Your complaint to the
                  authorities is not affected.
                  <span className="mt-2 block">
                    <Confirm
                      open={confirm === "escalation"}
                      label="Cancel news escalation"
                      question="Stop the press from being told, even if the authorities do nothing?"
                      yes="Yes, cancel it"
                      busy={busy}
                      onAsk={() => setConfirm("escalation")}
                      onNo={() => setConfirm(null)}
                      onYes={() => {
                        setConfirm(null);
                        onCancel();
                      }}
                    />
                  </span>
                </>
              ) : outcome ? (
                outcome
              ) : (
                <>
                  If the authorities record no action, the public summary goes to news outlets in{" "}
                  <span className="tabular font-mono font-semibold">{cd.text}</span>.
                  <span className="mt-2 flex flex-wrap gap-x-6 gap-y-1">
                    <Confirm
                      open={confirm === "escalation"}
                      label="Cancel news escalation"
                      question="Stop the press from being told, even if the authorities do nothing?"
                      yes="Yes, cancel it"
                      busy={busy}
                      onAsk={() => setConfirm("escalation")}
                      onNo={() => setConfirm(null)}
                      onYes={() => {
                        setConfirm(null);
                        onCancel();
                      }}
                    />
                    {health?.demo_routes && (
                      <button className="btn btn-quiet !px-0 text-muted" disabled={busy} onClick={onFastForward}>
                        Demo: skip to the deadline
                      </button>
                    )}
                  </span>
                </>
              )}
            </dd>
          </div>
        )}
        {contactShared && (
          <div className="py-3">
            <dt className="label">Higher authority</dt>
            <dd className="mt-1 text-body">
              They may contact you using the details you gave for this. You can change your mind at any time while this page is open.
              <span className="mt-2 block">
                <Confirm
                  open={confirm === "contact"}
                  label="Withdraw my contact details"
                  question="Remove your contact details from this case? The higher authority will no longer be able to reach you."
                  yes="Yes, withdraw them"
                  busy={busy}
                  onAsk={() => setConfirm("contact")}
                  onNo={() => setConfirm(null)}
                  onYes={() => {
                    setConfirm(null);
                    onWithdrawContact();
                  }}
                />
              </span>
            </dd>
          </div>
        )}
      </dl>
      <button className="btn btn-secondary w-full" onClick={onNewSession}>
        <RotateCcw size={ICON.md} strokeWidth={STROKE} aria-hidden /> Start a new session
      </button>
    </section>
  );
}

/** A quiet action that asks once, in place, before doing something she cannot undo. No browser dialogs. */
function Confirm(p: { open: boolean; label: string; question: string; yes: string; busy: boolean; onAsk: () => void; onNo: () => void; onYes: () => void }) {
  if (!p.open)
    return (
      <button className="btn btn-quiet !px-0" disabled={p.busy} onClick={p.onAsk}>
        {p.label}
      </button>
    );
  return (
    <span className="appear mt-1 block rounded-md border border-line bg-sunken p-3" role="group" aria-label={p.label}>
      <span className="block text-small font-semibold">{p.question}</span>
      <span className="mt-2 flex flex-wrap gap-2">
        <button className="btn btn-secondary btn-compact" disabled={p.busy} onClick={p.onYes}>
          {p.yes}
        </button>
        <button className="btn btn-quiet btn-compact" onClick={p.onNo} autoFocus>
          Keep it
        </button>
      </span>
    </span>
  );
}
