"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Companion, Mood, useDiscreet } from "@/components/Companion";
import { NoteEvent, VoiceNote } from "@/components/VoiceNote";
import { EmergencyNumbers } from "@/components/chat/parts";

/** What the companion says. Tap her, or "Next tip", to hear the next one. */
const TIPS = [
  "Hi. I'm here with you. Nothing is sent until you say so.",
  "In danger? The red button sends your location to someone you trust. You get three seconds to cancel.",
  "Ready to report? I ask gentle questions, one at a time, and you can skip any of them.",
  "Your name and number never appear in the public version. Two separate checks make sure of it.",
  "Write in English, Roman Urdu or اردو, whichever feels natural.",
  "Need to hide this quickly? Press Exit, or Esc twice, and this page is gone.",
];

/** The emergency path at the backend's real timings (see backend/app/workflows/emergency.py and outbound.py). */
const DANGER: NoteEvent[] = [
  { at: 0, stamp: "0:00", text: "You press the red button. No login, no form." },
  { at: 3, stamp: "0:03", text: "The cancel window closes. Until then, one tap stops everything." },
  { at: 8, stamp: "0:08", text: "Your location becomes a street address and a map link." },
  { at: 11, stamp: "0:11", text: "Your trusted contact gets a text with that link, and on WhatsApp where it is set up." },
  { at: 23, stamp: "0:23", text: "Their phone rings. The call tells them to check their messages and reach you." },
];

/** The report path. Hours, not seconds: nothing is rushed, and nothing leaves without her approval. */
const REPORT: NoteEvent[] = [
  { at: 0, stamp: "now", text: "You tell it in your own words, one gentle question at a time. Skip anything." },
  { at: 3, stamp: "review", text: "You read two versions: the complaint for the authorities, and a public one with your identity removed." },
  { at: 6, stamp: "0 h", text: "Only when you approve, the complaint is filed with the authorities." },
  { at: 24, stamp: "24 h", text: "If no one has acted, matched support groups and the press receive the version without your name." },
];

/**
 * First screen. An account is optional, and help is never behind a login:
 * the emergency button skips straight to alerting the trusted contact.
 */
export function Welcome({ onContinue, onEmergency }: { onContinue: () => void; onEmergency: () => void }) {
  const [tip, setTip] = useState(0);
  const [mood, setMood] = useState<Mood>("hello");
  const plain = useDiscreet();

  // She waves when the page opens and at each new tip, then settles.
  useEffect(() => {
    const t = setTimeout(() => setMood("idle"), 2200);
    return () => clearTimeout(t);
  }, [tip]);

  const nextTip = () => {
    setTip((t) => (t + 1) % TIPS.length);
    setMood("hello");
  };

  return (
    <div className="glow flex min-h-0 flex-1 flex-col lg:overflow-y-auto">
      <section
        className={`mx-auto grid w-full max-w-6xl flex-[1_0_auto] items-center gap-8 px-5 pb-12 pt-6 sm:px-8 lg:gap-14 lg:py-16 ${plain ? "" : "lg:grid-cols-[1.05fr_0.95fr]"}`}
      >
        {/* Companion and her speech bubble. First on phones, on the right on wide screens. Gone in discreet mode. */}
        <div className={`${plain ? "hidden" : "flex"} items-end gap-3 sm:gap-5 lg:order-2 lg:flex-col-reverse lg:items-center lg:gap-3`}>
          <button
            type="button"
            onClick={nextTip}
            className="shrink-0 rounded-full focus-visible:outline-offset-4"
            aria-label="Hear the next tip from the Awaaz companion"
          >
            <Companion mood={mood} size={340} className="hidden lg:block" />
            <Companion mood={mood} size={124} className="lg:hidden" />
          </button>
          <div className="bubble bubble-lg-center min-w-0 flex-1 px-4 py-3 sm:px-5 sm:py-4 lg:max-w-sm lg:flex-none lg:text-center" aria-live="polite">
            <p dir="auto" className="text-small text-ink sm:text-body">
              {TIPS[tip]}
            </p>
            <button type="button" onClick={nextTip} className="mt-1 inline-flex min-h-9 items-center gap-1 text-caption font-semibold text-accent-ink hover:underline">
              Next tip <ArrowRight size={14} strokeWidth={2} aria-hidden />
              <span className="tabular ml-1 font-normal text-muted">
                {tip + 1}/{TIPS.length}
              </span>
            </button>
          </div>
        </div>

        <div className="lg:order-1">
          {/* A dictionary entry for the name: what the word means is what the product does. */}
          <p className="flex flex-wrap items-baseline gap-x-2.5 border-l-2 border-accent pl-3 text-small text-ink-2">
            <span className="font-heading text-lead font-semibold text-ink">awaaz</span>
            <span lang="ur" className="urdu !leading-none text-lead text-accent-ink">
              آواز
            </span>
            <span className="italic text-muted">noun</span>
            <span>voice; the right to be heard.</span>
          </p>
          <h1 className="mt-6 text-display font-semibold sm:text-hero lg:text-[3.4rem] lg:leading-[1.04]">
            Help when you need it.{" "}
            <span className="block italic text-accent-ink">A report when you are ready.</span>
          </h1>
          <p className="mt-5 max-w-xl text-lead text-ink-2">
            Awaaz alerts someone you trust with your location in one tap, or helps you report harassment to the authorities without exposing who you are.
          </p>

          <div className="mt-8 max-w-xl space-y-3">
            <button className="btn btn-danger btn-lift w-full !min-h-16 text-lead" onClick={onEmergency}>
              I am in danger: get help now
            </button>
            <p className="text-small text-ink-2">No login needed. You get three seconds to cancel. Without an account, the demo contact is alerted.</p>
            <button className="btn btn-secondary w-full !min-h-14" onClick={onContinue}>
              Start a private session <ArrowRight size={18} strokeWidth={2} aria-hidden />
            </button>
            <p className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-1 text-small text-ink-2">
              <span>Want your contact saved?</span>
              <Link href="/account?next=/" className="font-semibold text-ink underline underline-offset-4">
                Sign in
              </Link>
              <Link href="/account?mode=register&next=/" className="font-semibold text-ink underline underline-offset-4">
                Create a free account
              </Link>
            </p>
          </div>
        </div>
      </section>

      <section className="border-t border-line bg-surface/70" aria-labelledby="how-title">
        <div className="mx-auto w-full max-w-6xl px-5 py-12 sm:px-8 lg:py-16">
          <h2 id="how-title" className="max-w-2xl text-title font-semibold sm:text-display">
            What happens, second by second.
          </h2>
          <p className="mt-3 max-w-2xl text-body text-ink-2">These are the real timings. Press play, or tap any step.</p>
          <div className="mt-10 grid gap-12 lg:grid-cols-2 lg:gap-16">
            <VoiceNote
              title="If you are in danger"
              events={DANGER}
              span={25}
              playMs={6500}
              duration="0:25"
              after="Every two minutes your new location follows, until you tap I'm safe."
            />
            <VoiceNote title="If you report" events={REPORT} span={24} playMs={5500} duration="24 h" />
          </div>
          <div className="mt-12 flex flex-wrap items-center justify-between gap-4 border-t border-line pt-6">
            <EmergencyNumbers />
            <Link href="/about" className="inline-flex min-h-11 items-center gap-1.5 text-small font-semibold text-ink underline underline-offset-4">
              How it works in detail <ArrowRight size={16} strokeWidth={2} aria-hidden />
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
