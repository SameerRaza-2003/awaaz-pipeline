"use client";

import { ShieldCheck } from "lucide-react";
import { ICON, STROKE } from "./parts";

export type OversightContact = { name: string; contact: string; instructions: string };

/** Off unless she turns it on. She writes the details here, so nothing from her complaint is shared without her seeing it. */
export function ContactConsent({ value, onChange }: { value: OversightContact | null; onChange: (v: OversightContact | null) => void }) {
  const set = (k: keyof OversightContact) => (e: React.ChangeEvent<HTMLInputElement>) => value && onChange({ ...value, [k]: e.target.value });
  return (
    <section aria-labelledby="consent-h" className="border-l-4 border-line-strong pl-4">
      <div className="flex items-start gap-3">
        <ShieldCheck size={ICON.md} strokeWidth={STROKE} className="mt-1 shrink-0" aria-hidden />
        <div>
          <h3 id="consent-h" className="text-lead font-semibold">
            Contact from a higher authority
          </h3>
          <p className="text-small text-ink-2">
            <strong>Optional.</strong> A higher authority checks how the authorities handle your complaint. They do not see who you are unless you agree here.
          </p>
        </div>
      </div>
      <label className="mt-3 flex min-h-12 cursor-pointer items-center gap-3 text-body">
        <input
          type="checkbox"
          className="h-5 w-5 shrink-0 accent-ink"
          checked={value !== null}
          onChange={(e) => onChange(e.target.checked ? { name: "", contact: "", instructions: "" } : null)}
        />
        They may contact me to check how my complaint was handled
      </label>
      {value && (
        <div className="mt-2 space-y-4">
          <p className="text-small text-ink-2">
            They see only what you write here, after giving a reason, and every time is recorded. The authorities handling your complaint do not see it.
          </p>
          <div>
            <label htmlFor="oc-contact" className="font-semibold">
              Phone, email or another way to reach you
            </label>
            <input id="oc-contact" className="field mt-1" maxLength={200} required autoComplete="off" value={value.contact} onChange={set("contact")} />
          </div>
          <div>
            <label htmlFor="oc-safe" className="font-semibold">
              Safe time or way to contact you <span className="font-normal text-muted">(optional)</span>
            </label>
            <input
              id="oc-safe"
              className="field mt-1"
              maxLength={300}
              autoComplete="off"
              placeholder="For example: text first, weekday mornings"
              value={value.instructions}
              onChange={set("instructions")}
            />
          </div>
          <div>
            <label htmlFor="oc-name" className="font-semibold">
              Name to ask for <span className="font-normal text-muted">(optional, it does not have to be your real name)</span>
            </label>
            <input id="oc-name" className="field mt-1" maxLength={80} autoComplete="off" value={value.name} onChange={set("name")} />
          </div>
        </div>
      )}
    </section>
  );
}
