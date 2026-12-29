"use client";

import { Check, Clock, EyeOff, Globe2, Lock, Send, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { Drafts } from "@/lib/api";
import { Lang } from "@/lib/language";
import { ContactConsent, OversightContact } from "./ContactConsent";
import { ICON, STROKE } from "./parts";

export type PrivacyEvidence = { identifiers: number | null; reviewed: boolean | null; scans: number };

type Props = {
  drafts: Drafts;
  policeText: string;
  setPoliceText: (v: string) => void;
  privacy: PrivacyEvidence;
  busy: boolean;
  revise: { target: "public" | "police"; text: string } | null;
  setRevise: (r: { target: "public" | "police"; text: string } | null) => void;
  onRevise: () => void;
  onConfirm: (contact: OversightContact | null) => void;
  lang?: Lang;
};

// The drafts are in English (the authorities, communities and press read English). A survivor who wrote in Urdu or
// Roman Urdu is told why, in her own language, and that she can still change them.
const ENGLISH_NOTE: Partial<Record<Lang, string>> = {
  roman_ur:
    "Yeh dono drafts English mein hain, kyunke hukaam aur communities English parhte hain. Aap inhein yahan khud badal sakti hain, ya Awaaz se dobara likhwa sakti hain. Bhejne se pehle kuch nahi jayega.",
  ur: "یہ دونوں مسودے انگریزی میں ہیں، کیونکہ حکام اور تنظیمیں انگریزی پڑھتی ہیں۔ آپ انہیں یہاں خود بدل سکتی ہیں، یا آواز سے دوبارہ لکھوا سکتی ہیں۔ آپ کے بھیجنے سے پہلے کچھ نہیں جائے گا۔",
};

export function Review({ drafts, policeText, setPoliceText, privacy, busy, revise, setRevise, onRevise, onConfirm, lang = "en" }: Props) {
  const [confirming, setConfirming] = useState(false);
  const [contact, setContact] = useState<OversightContact | null>(null);
  const contactMissing = contact !== null && contact.contact.trim().length < 5;
  const clean = drafts.public_clean;
  const edited = policeText !== drafts.police_text;

  return (
    <div className="appear space-y-8">
      <div>
        <h2 className="text-title font-semibold">Read both versions before anything is sent</h2>
        <p className="mt-1 text-body text-ink-2">One goes only to the authorities. The other can be shared, and contains nothing that identifies you.</p>
        {ENGLISH_NOTE[lang] && (
          <p dir="auto" lang={lang === "ur" ? "ur" : undefined} className={`mt-3 rounded-md bg-info-soft px-4 py-3 text-body text-ink${lang === "ur" ? " urdu" : ""}`}>
            {ENGLISH_NOTE[lang]}
          </p>
        )}
      </div>

      <section aria-labelledby="police-version" className="border-l-4 border-ink pl-4">
        <div className="flex items-start gap-3">
          <Lock size={ICON.md} strokeWidth={STROKE} className="mt-1 shrink-0" aria-hidden />
          <div>
            <h3 id="police-version" className="text-lead font-semibold">
              Complaint for the authorities
            </h3>
            <p className="text-small text-ink-2">
              <strong>Private.</strong> Only the authorities dashboard sees this. It includes your name, contact and every detail you gave.
            </p>
          </div>
        </div>
        <label htmlFor="police-text" className="sr-only">
          Complaint for the authorities, editable
        </label>
        <textarea
          id="police-text"
          dir="auto"
          className="field mt-3 min-h-64 resize-y text-small leading-relaxed"
          maxLength={20000}
          value={policeText}
          onChange={(e) => setPoliceText(e.target.value)}
        />
        <p className="mt-1 text-caption text-muted" aria-live="polite">
          {edited ? "Edited by you. Your version is what will be sent." : "You can edit this text directly."}
        </p>
        <span className="mt-1 flex flex-wrap gap-x-6">
          <button className="btn btn-quiet !px-0" onClick={() => setRevise({ target: "police", text: "" })}>
            Ask Awaaz to rewrite it
          </button>
          {edited && (
            <button className="btn btn-quiet !px-0" onClick={() => setPoliceText(drafts.police_text)}>
              Undo my edits
            </button>
          )}
        </span>
      </section>

      <section aria-labelledby="public-version" className="border-l-4 border-line-strong pl-4">
        <div className="flex items-start gap-3">
          <Globe2 size={ICON.md} strokeWidth={STROKE} className="mt-1 shrink-0" aria-hidden />
          <div>
            <h3 id="public-version" className="text-lead font-semibold">
              Public summary
            </h3>
            <p className="text-small text-ink-2">
              <strong>Shareable.</strong> Goes to matched activist groups now, and to news outlets only if the authorities take no action within 24 hours.
            </p>
          </div>
        </div>

        {clean ? (
          <p className="mt-3 whitespace-pre-wrap rounded-md bg-sunken p-4 text-body">{drafts.public_text}</p>
        ) : (
          <div className="mt-3 flex items-start gap-3 rounded-md bg-hold-soft p-4 text-body text-hold" role="status">
            <TriangleAlert size={ICON.md} strokeWidth={STROKE} className="mt-0.5 shrink-0" aria-hidden />
            <p>
              <strong>On hold.</strong> The privacy checks could not confirm this summary is free of personal details, so it will not be shared. Your
              complaint for the authorities can still be sent. You can ask for a change and try again.
            </p>
          </div>
        )}

        <dl className="mt-4 space-y-2 text-small">
          <div className="flex items-start gap-2">
            <dt className="sr-only">Personal details found</dt>
            <EyeOff size={ICON.sm} strokeWidth={STROKE} className="mt-1 shrink-0 text-ink-2" aria-hidden />
            <dd>
              {privacy.identifiers === null
                ? "Your account was read for anything that could identify you."
                : privacy.identifiers === 0
                  ? "No names, numbers or places that could identify you were found in your account."
                  : `${privacy.identifiers} identifying detail${privacy.identifiers === 1 ? "" : "s"} from your account (names, numbers, places) were kept out of this summary.`}
            </dd>
          </div>
          <div className="flex items-start gap-2">
            <dt className="sr-only">Automatic checks</dt>
            {clean ? (
              <Check size={ICON.sm} strokeWidth={2.25} className="mt-1 shrink-0 text-safe-ink" aria-hidden />
            ) : (
              <TriangleAlert size={ICON.sm} strokeWidth={STROKE} className="mt-1 shrink-0 text-hold" aria-hidden />
            )}
            <dd>
              {clean
                ? "Passed two checks: a scanner for phone numbers, emails, ID and plate numbers and addresses, and a second, independent read for anything identifying."
                : "Did not pass the privacy checks."}
            </dd>
          </div>
        </dl>
        <button className="btn btn-quiet mt-2 !px-0" onClick={() => setRevise({ target: "public", text: "" })}>
          Request a change
        </button>
      </section>

      {revise && (
        <section className="space-y-2" aria-label="Request a change">
          <label className="block text-body font-semibold" htmlFor="revise">
            What should change in the {revise.target === "police" ? "complaint for the authorities" : "public summary"}?
          </label>
          {/* Opens below both drafts, so focus it: the browser scrolls it into view and the keyboard comes up. */}
          <textarea
            id="revise"
            className="field text-body"
            dir="auto"
            rows={3}
            maxLength={1000}
            autoFocus
            placeholder={revise.target === "police" ? "For example: the date was the 12th, not the 2nd" : "For example: leave out the name of the market"}
            value={revise.text}
            onChange={(e) => setRevise({ ...revise, text: e.target.value })}
          />
          <div className="flex gap-3">
            <button className="btn btn-primary flex-1" disabled={busy || !revise.text.trim()} onClick={onRevise}>
              Rewrite
            </button>
            <button className="btn btn-secondary" onClick={() => setRevise(null)}>
              Cancel
            </button>
          </div>
        </section>
      )}

      <ContactConsent value={contact} onChange={setContact} />

      <section aria-labelledby="next-steps">
        <h3 id="next-steps" className="label">
          What happens when you send
        </h3>
        <ol className="mt-2 space-y-2 text-body">
          <li className="flex gap-3">
            <span className="tabular font-mono text-muted">1</span>The authorities dashboard receives the full complaint.
          </li>
          {clean && (
            <li className="flex gap-3">
              <span className="tabular font-mono text-muted">2</span>Activist groups working on cases like yours receive the public summary.
            </li>
          )}
          {clean && (
            <li className="flex gap-3">
              <span className="tabular font-mono text-muted">3</span>
              <span>
                If the authorities record no action within 24 hours, news outlets receive the public summary. You can cancel this.
                <Clock size={ICON.sm} strokeWidth={STROKE} className="ml-1 inline text-muted" aria-hidden />
              </span>
            </li>
          )}
        </ol>
      </section>

      <div className="sticky bottom-0 -mx-5 -mb-6 border-t border-line bg-surface px-5 pb-[max(1rem,env(safe-area-inset-bottom))] pt-4 sm:-mx-8 sm:px-8">
        {contactMissing && (
          <p className="mb-3 text-small text-hold" role="status">
            Write how a higher authority can reach you, or untick that option.
          </p>
        )}
        {confirming ? (
          <div className="space-y-3" role="group" aria-label="Confirm sending">
            <p className="text-body">
              <strong>Send now?</strong> This cannot be undone. {clean ? "The authorities and matched groups will receive it." : "Only the authorities will receive it."}
            </p>
            <div className="grid grid-cols-[2fr_1fr] gap-3">
              <button className="btn btn-primary !min-h-14" disabled={busy || contactMissing} onClick={() => onConfirm(contact)}>
                <Send size={ICON.md} strokeWidth={STROKE} aria-hidden /> Send report
              </button>
              <button className="btn btn-secondary !min-h-14" onClick={() => setConfirming(false)}>
                Not yet
              </button>
            </div>
          </div>
        ) : (
          <button className="btn btn-primary w-full !min-h-14" disabled={busy || contactMissing} onClick={() => setConfirming(true)}>
            {clean ? "Review and send to authorities and groups" : "Review and send to authorities only"}
          </button>
        )}
      </div>
    </div>
  );
}
