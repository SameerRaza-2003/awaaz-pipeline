"use client";

import { ArrowRight, Clock3, Languages, MessageCircleHeart, ShieldCheck, Siren, Sparkles } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Companion, Mood, useDiscreet } from "@/components/Companion";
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

const STEPS = [
  { icon: Siren, title: "One tap for help", text: "Someone you trust gets your location by text and a phone call, with live updates until you are safe." },
  { icon: MessageCircleHeart, title: "Tell it your way", text: "A calm conversation in English, Roman Urdu or Urdu. One question at a time, and you can stop whenever you like." },
  { icon: ShieldCheck, title: "Protected before it is shared", text: "A full report for the authorities, and a public version with every identifying detail removed. You approve both." },
  { icon: Clock3, title: "Not left waiting", text: "If the authorities do not respond within 24 hours, matched support groups and the press are told, without your name." },
];

/**
 * First screen. An account is optional, and help is never behind a login:
 * the emergency button skips straight to alerting the trusted contact.
 */
export function Welcome({ onContinue, onEmergency }: { onContinue: () => void; onEmergency: () => void }) {
  const [tip, setTip] = useState(0);
  const [mood, setMood] = useState<Mood>("hello");
  const plain = useDiscreet();

  // She waves once when the page opens, then settles.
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
        className={`mx-auto grid w-full max-w-6xl flex-[1_0_auto] items-center gap-8 px-5 pb-10 pt-6 sm:px-8 lg:gap-14 lg:py-16 ${plain ? "" : "lg:grid-cols-[1.05fr_0.95fr]"}`}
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
          <span className="eyebrow">
            <Sparkles size={14} strokeWidth={2} aria-hidden /> Private, free, and no login needed
          </span>
          <h1 className="mt-5 text-display font-semibold sm:text-hero lg:text-[3.4rem] lg:leading-[1.04]">
            Help when you need it.{" "}
            <span className="block italic text-accent-ink">A report when you are ready.</span>
          </h1>
          <p className="mt-5 max-w-xl text-lead text-ink-2">
            Awaaz alerts someone you trust with your location in one tap, or helps you report harassment to the authorities without exposing who you are.
          </p>

          <div className="card mt-8 max-w-xl space-y-3 p-4 sm:p-5">
            <button className="btn btn-danger btn-lift w-full !min-h-16 text-lead" onClick={onEmergency}>
              <Siren size={22} strokeWidth={2} aria-hidden /> I am in danger: get help now
            </button>
            <p className="text-small text-ink-2">You get three seconds to cancel. Without an account, the demo contact is alerted.</p>
            <button className="btn btn-primary btn-lift w-full !min-h-14" onClick={onContinue}>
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

          <ul className="mt-6 flex flex-wrap gap-2 text-small text-ink-2" aria-label="What to expect">
            <li className="chip border border-line bg-surface !px-3 !py-1.5 !font-normal">
              <ShieldCheck size={14} strokeWidth={2} className="text-safe-ink" aria-hidden /> Your name is never published
            </li>
            <li className="chip border border-line bg-surface !px-3 !py-1.5 !font-normal">
              <Languages size={14} strokeWidth={2} className="text-accent-ink" aria-hidden /> English · Roman Urdu · <span className="urdu !leading-none">اردو</span>
            </li>
          </ul>
        </div>
      </section>

      <section className="border-t border-line bg-surface/70" aria-labelledby="how-title">
        <div className="mx-auto w-full max-w-6xl px-5 py-12 sm:px-8 lg:py-16">
          <p className="label">How Awaaz helps</p>
          <h2 id="how-title" className="mt-2 max-w-2xl text-title font-semibold sm:text-display">
            Four things, done carefully.
          </h2>
          <ol className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map(({ icon: Icon, title, text }, i) => (
              <li key={title} className="card flex flex-col p-5">
                <span className="flex items-center justify-between">
                  <span className="grid h-11 w-11 place-items-center rounded-md bg-accent-soft text-accent-ink">
                    <Icon size={22} strokeWidth={1.75} aria-hidden />
                  </span>
                  <span className="tabular font-mono text-caption text-muted">0{i + 1}</span>
                </span>
                <h3 className="mt-4 text-lead font-semibold">{title}</h3>
                <p className="mt-2 text-small text-ink-2">{text}</p>
              </li>
            ))}
          </ol>
          <div className="mt-10 flex flex-wrap items-center justify-between gap-4 border-t border-line pt-6">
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
