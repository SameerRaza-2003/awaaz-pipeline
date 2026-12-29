"use client";

import { Pause, Play, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

/**
 * What Awaaz does, told as a voice note: awaaz means voice, and a voice note is how many people here already
 * talk. Press play and a playhead runs along the waveform while the transcript below lights up, step by step, at
 * the system's real timings. It plays once by itself when it scrolls into view; under reduced motion it simply
 * shows every step.
 */
export type NoteEvent = { at: number; stamp: string; text: string };

const BARS = 64;

/** A fixed, speech-like waveform: syllables rise and fall, louder where something happens. */
function heights(events: NoteEvent[], span: number) {
  return Array.from({ length: BARS }, (_, i) => {
    const x = i / (BARS - 1);
    const voice = 0.28 + 0.22 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * 0.43)) + 0.12 * Math.abs(Math.sin(i * 0.31));
    const near = Math.max(...events.map((e) => Math.max(0, 1 - Math.abs(x - e.at / span) * 18)));
    return Math.min(1, voice + near * 0.55);
  });
}

export function VoiceNote({
  title,
  events,
  span,
  playMs,
  duration,
  after,
}: {
  title: string;
  events: NoteEvent[];
  /** The timeline's length in the same units as `at`. */
  span: number;
  /** How long playback takes, in milliseconds. */
  playMs: number;
  /** Shown like a voice note's length, e.g. "0:25". */
  duration: string;
  /** A closing line shown once playback reaches the end. */
  after?: string;
}) {
  const [t, setT] = useState(0); // 0..1
  const [playing, setPlaying] = useState(false);
  const raf = useRef(0);
  const box = useRef<HTMLDivElement>(null);
  const started = useRef(false);
  const bars = useMemo(() => heights(events, span), [events, span]);

  const play = useCallback(
    (from = 0) => {
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        setT(1);
        return;
      }
      cancelAnimationFrame(raf.current);
      setPlaying(true);
      const t0 = performance.now() - from * playMs;
      const step = (now: number) => {
        const p = Math.min(1, (now - t0) / playMs);
        setT(p);
        if (p < 1) raf.current = requestAnimationFrame(step);
        else setPlaying(false);
      };
      raf.current = requestAnimationFrame(step);
    },
    [playMs],
  );

  const pause = () => {
    cancelAnimationFrame(raf.current);
    setPlaying(false);
  };

  // Play once, the first time it is mostly on screen.
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const io = new IntersectionObserver(
      ([e]) => {
        if (e.isIntersecting && !started.current) {
          started.current = true;
          play(0);
        }
      },
      { threshold: 0.6 },
    );
    io.observe(el);
    return () => {
      io.disconnect();
      cancelAnimationFrame(raf.current);
    };
  }, [play]);

  const reached = (e: NoteEvent) => t >= e.at / span - 0.001;
  const done = t >= 1;
  const seek = (p: number) => {
    pause();
    setT(p);
  };

  return (
    <div ref={box} className="min-w-0">
      <h3 className="text-lead font-semibold">{title}</h3>

      <div className="mt-4 flex items-center gap-3 rounded-lg rounded-bl-sm border border-line bg-surface p-3 pr-4">
        <button
          type="button"
          onClick={() => (playing ? pause() : play(done ? 0 : t))}
          className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-accent text-surface"
          aria-label={playing ? `Pause: ${title}` : done ? `Play again: ${title}` : `Play: ${title}`}
        >
          {playing ? <Pause size={18} strokeWidth={2.25} aria-hidden /> : done ? <RotateCcw size={18} strokeWidth={2.25} aria-hidden /> : <Play size={18} strokeWidth={2.25} className="translate-x-px" aria-hidden />}
        </button>

        {/* Waveform. Tap anywhere on it to jump there. */}
        <div
          className="relative flex h-10 min-w-0 flex-1 cursor-pointer items-center gap-[2px]"
          onClick={(e) => {
            const r = e.currentTarget.getBoundingClientRect();
            seek(Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)));
          }}
          aria-hidden
        >
          {bars.map((h, i) => (
            <span
              key={i}
              className={`flex-1 rounded-full transition-colors duration-150 ${i / (BARS - 1) <= t ? "bg-accent" : "bg-line-strong/45"}`}
              style={{ height: `${Math.round(h * 100)}%` }}
            />
          ))}
          {events.map((e) => (
            <span
              key={e.stamp}
              className={`absolute -top-1.5 h-1.5 w-1.5 -translate-x-1/2 rounded-full ${reached(e) ? "bg-accent" : "bg-line-strong"}`}
              style={{ left: `${(e.at / span) * 100}%` }}
            />
          ))}
        </div>

        <span className="tabular w-12 shrink-0 text-right font-mono text-caption text-muted">{duration}</span>
      </div>

      {/* The transcript is the real content; the waveform only illustrates it. */}
      <ol className="mt-5 space-y-3" aria-label={`${title}, step by step`}>
        {events.map((e) => (
          <li key={e.stamp} className={`grid grid-cols-[4.5rem_1fr] gap-3 transition-colors duration-200 ${reached(e) ? "text-ink" : "text-muted"}`}>
            <button type="button" onClick={() => seek(e.at / span)} className="tabular self-start text-left font-mono text-small leading-[1.5] hover:text-accent-ink" aria-label={`Jump to ${e.stamp}`}>
              {e.stamp}
            </button>
            <p className="text-small">{e.text}</p>
          </li>
        ))}
        {after && (
          <li className={`grid grid-cols-[4.5rem_1fr] gap-3 transition-colors duration-200 ${done ? "text-ink" : "text-muted"}`}>
            <span className="tabular font-mono text-small">then</span>
            <p className="text-small">{after}</p>
          </li>
        )}
      </ol>
    </div>
  );
}
