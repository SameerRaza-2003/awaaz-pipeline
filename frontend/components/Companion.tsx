"use client";

import { useEffect, useId, useRef, useState } from "react";
import { discreet } from "@/lib/api";

/**
 * The Awaaz companion: a hand-drawn young woman in a dupatta whose face shows what the app is doing.
 *
 *   idle       soft smile, follows the pointer
 *   listening  head tilted towards her, nods while she types
 *   thinking   eyes up, dots above her head (agents are working)
 *   serious    concerned brows, no smile (an emergency is active)
 *   relieved   eyes closed, smiling (she is marked safe, or the report went out)
 *   hello      waves (welcome screen, on tap)
 *
 * Pure SVG and CSS: no library, nothing to download. Decorative: the state is always also said in words elsewhere.
 * Hidden in discreet mode, and still under prefers-reduced-motion.
 */
export type Mood = "idle" | "listening" | "thinking" | "serious" | "relieved" | "hello";

const BROWS: Record<Mood, [string, string]> = {
  idle: ["M98 112 Q106 108 114 111", "M126 111 Q134 108 142 112"],
  listening: ["M98 111 Q106 106 114 110", "M126 110 Q134 106 142 111"],
  thinking: ["M98 110 Q106 104 114 108", "M126 111 Q134 109 142 112"],
  serious: ["M98 112 Q107 111 115 107", "M125 107 Q133 111 142 112"],
  relieved: ["M98 110 Q106 105 114 108", "M126 108 Q134 105 142 110"],
  hello: ["M98 110 Q106 105 114 109", "M126 109 Q134 105 142 110"],
};

const MOUTH: Record<Mood, string> = {
  idle: "M110 151 Q120 158 130 151",
  listening: "M111 151 Q120 157 129 151",
  thinking: "M114 153 Q120 155 126 152",
  serious: "M111 155 Q120 151 129 155",
  relieved: "M108 149 Q120 162 132 149",
  hello: "M108 149 Q120 162 132 149",
};

/** True while discreet mode is on; the companion and anything that frames her should then be hidden. */
export function useDiscreet() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const sync = () => setOn(discreet.get());
    sync();
    window.addEventListener("awaaz-discreet", sync);
    return () => window.removeEventListener("awaaz-discreet", sync);
  }, []);
  return on;
}

type Props = {
  mood?: Mood;
  size?: number;
  /** Follow the pointer with eyes and head. */
  track?: boolean;
  /** Changes on every keystroke while she is listening, to make her nod. */
  nudge?: unknown;
  className?: string;
  onClick?: () => void;
  label?: string;
};

export function Companion({ mood = "idle", size = 160, track = true, nudge, className = "", onClick, label }: Props) {
  const hidden = useDiscreet();
  const svg = useRef<SVGSVGElement>(null);
  const clip = `companion-clip-${useId().replace(/:/g, "")}`;
  const [look, setLook] = useState({ x: 0, y: 0 });
  const [blink, setBlink] = useState(false);
  const [nod, setNod] = useState(false);

  // Eyes and head follow the pointer, at most once a frame.
  useEffect(() => {
    if (!track || mood === "serious" || mood === "relieved") {
      setLook({ x: 0, y: mood === "thinking" ? -1 : 0 });
      return;
    }
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let frame = 0;
    const onMove = (e: PointerEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const r = svg.current?.getBoundingClientRect();
        if (!r) return;
        const dx = (e.clientX - (r.left + r.width / 2)) / Math.max(window.innerWidth / 2, 1);
        const dy = (e.clientY - (r.top + r.height * 0.45)) / Math.max(window.innerHeight / 2, 1);
        setLook({ x: Math.max(-1, Math.min(1, dx)), y: Math.max(-1, Math.min(1, dy)) });
      });
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onMove);
    };
  }, [track, mood]);

  // Blink every few seconds, at a slightly irregular pace like a person.
  useEffect(() => {
    if (mood === "relieved" || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let t: ReturnType<typeof setTimeout>;
    const next = () => {
      t = setTimeout(() => {
        setBlink(true);
        setTimeout(() => setBlink(false), 140);
        next();
      }, 2600 + Math.random() * 3200);
    };
    next();
    return () => clearTimeout(t);
  }, [mood]);

  // A small nod while she types.
  useEffect(() => {
    if (nudge === undefined || mood !== "listening") return;
    setNod(true);
    const t = setTimeout(() => setNod(false), 260);
    return () => clearTimeout(t);
  }, [nudge, mood]);

  if (hidden) return null;

  const eyesClosed = mood === "relieved";
  const lookY = mood === "thinking" ? -1 : look.y;
  const lookX = mood === "thinking" ? 0.6 : look.x;
  const tilt = mood === "listening" ? -5 : mood === "serious" ? 0 : look.x * 4;
  const [browL, browR] = BROWS[mood];
  const head = { transform: `rotate(${tilt}deg) translate(${look.x * 2}px, ${lookY * 1.5}px)` };

  return (
    <svg
      ref={svg}
      viewBox="0 0 240 250"
      width={size}
      height={(size * 250) / 240}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      onClick={onClick}
      className={`companion companion-${mood} ${onClick ? "cursor-pointer" : ""} ${className}`}
    >
      {/* backdrop; she is drawn inside the circle like a portrait */}
      <defs>
        <clipPath id={clip}>
          <circle cx="120" cy="132" r="104" />
          <rect x="16" y="0" width="208" height="132" />
        </clipPath>
      </defs>
      <circle cx="120" cy="132" r="104" className="fill-accent-soft" />
      <circle cx="120" cy="132" r="104" fill="none" className="stroke-accent/25" strokeWidth="1.5" strokeDasharray="2 7" />

      <g className="companion-breathe" clipPath={`url(#${clip})`}>
        {/* waving hand, behind the shoulder */}
        <g className="companion-wave" style={{ opacity: mood === "hello" ? 1 : 0 }}>
          <path d="M184 250 C186 222 190 200 196 178" stroke="#5E3F78" strokeWidth="20" strokeLinecap="round" fill="none" />
          <g transform="translate(198 162)">
            <g className="companion-hand">
              <ellipse rx="13" ry="15" fill="#B97A56" />
              <path d="M-9 -12 l-2 -9 M-3 -15 l-1 -10 M3 -15 l1 -10 M9 -12 l3 -8" stroke="#B97A56" strokeWidth="5" strokeLinecap="round" />
            </g>
          </g>
        </g>

        {/* shoulders and kameez */}
        <path d="M26 250 C30 212 66 192 120 192 C174 192 210 212 214 250 Z" fill="#5E3F78" />
        <path d="M100 194 Q120 216 140 194" fill="#4A2F60" />
        <path d="M70 214 Q76 232 74 250 M170 214 Q164 232 166 250" stroke="#4A2F60" strokeWidth="2" fill="none" opacity=".6" />

        {/* neck */}
        <path d="M106 160 L106 196 Q120 206 134 196 L134 160 Z" fill="#A3684A" />

        {/* head, tilts with the pointer and the mood */}
        <g className={`companion-head ${nod ? "companion-nod" : ""}`} style={head}>
          <ellipse cx="120" cy="116" rx="50" ry="56" fill="#2A1D17" />
          <ellipse cx="120" cy="126" rx="36" ry="42" fill="#B97A56" />
          {/* hair, centre parting */}
          <path d="M84 116 C84 92 100 80 120 82 C140 80 156 92 156 116 C150 100 136 94 120 99 C104 94 90 100 84 116 Z" fill="#2A1D17" />
          <path d="M120 84 L120 98" stroke="#3B2A22" strokeWidth="1.5" />

          {/* earrings (jhumka) */}
          <g fill="#D4A537">
            <circle cx="85" cy="143" r="2.6" />
            <path d="M80 147 h10 l-2 6 h-6 z" />
            <circle cx="155" cy="143" r="2.6" />
            <path d="M150 147 h10 l-2 6 h-6 z" />
          </g>

          {/* eyebrows */}
          <path d={browL} className="companion-feature" stroke="#2A1D17" strokeWidth="3" strokeLinecap="round" fill="none" />
          <path d={browR} className="companion-feature" stroke="#2A1D17" strokeWidth="3" strokeLinecap="round" fill="none" />

          {/* eyes */}
          {eyesClosed ? (
            <g stroke="#2A1D17" strokeWidth="2.6" strokeLinecap="round" fill="none">
              <path d="M99 127 Q106 121 113 127" />
              <path d="M127 127 Q134 121 141 127" />
            </g>
          ) : (
            <g className="companion-eyes" style={{ transform: `scaleY(${blink ? 0.08 : 1})` }}>
              {[106, 134].map((cx) => (
                <g key={cx}>
                  <ellipse cx={cx} cy="125" rx="7.5" ry="5.6" fill="#FFFDF9" />
                  <g style={{ transform: `translate(${lookX * 2.6}px, ${lookY * 1.6}px)` }} className="companion-pupil">
                    <circle cx={cx} cy="125.5" r="3.7" fill="#2A1D17" />
                    <circle cx={cx + 1.3} cy="124.2" r="1.1" fill="#FFFDF9" />
                  </g>
                  <path d={`M${cx - 8} 122 Q${cx} 117 ${cx + 8} 122`} stroke="#2A1D17" strokeWidth="1.8" fill="none" strokeLinecap="round" />
                </g>
              ))}
            </g>
          )}

          {/* nose, cheeks, mouth */}
          <path d="M120 129 Q116 139 121 141" stroke="#8C5639" strokeWidth="1.8" fill="none" strokeLinecap="round" />
          <ellipse cx="101" cy="142" rx="7" ry="4" fill="#D98A72" opacity={mood === "serious" ? 0.12 : 0.38} />
          <ellipse cx="139" cy="142" rx="7" ry="4" fill="#D98A72" opacity={mood === "serious" ? 0.12 : 0.38} />
          <path d={MOUTH[mood]} className="companion-feature" stroke="#7E3B33" strokeWidth="2.6" fill={mood === "relieved" || mood === "hello" ? "#9C4A40" : "none"} strokeLinecap="round" strokeLinejoin="round" />
        </g>

        {/* dupatta over the head and down both shoulders; moves with the head so the face stays framed */}
        <g className={`companion-head ${nod ? "companion-nod" : ""}`} style={head}>
          <path
            d="M64 132 C60 76 88 52 120 52 C152 52 180 76 176 132 C178 162 190 194 208 226 L190 234 C172 204 162 176 158 150 C158 108 144 84 120 84 C96 84 82 108 82 150 C78 176 68 204 50 234 L32 226 C50 194 62 162 64 132 Z"
            fill="#E2A23B"
          />
          <path d="M88 64 Q120 50 152 64" stroke="#C98A2A" strokeWidth="2" fill="none" opacity=".7" />
          <path d="M60 170 Q54 200 40 226 M180 170 Q186 200 200 226" stroke="#C98A2A" strokeWidth="2" fill="none" opacity=".6" />
          {/* a border of small dots along the dupatta's edge */}
          <path d="M84 150 C86 110 100 88 120 88 C140 88 154 110 156 150" stroke="#FFFDF9" strokeWidth="2" strokeDasharray="0.1 6" strokeLinecap="round" fill="none" opacity=".75" />
        </g>
      </g>

      {/* thinking: three dots rise above her head */}
      {mood === "thinking" && (
        <g className="companion-dots fill-accent">
          <circle cx="176" cy="54" r="4" />
          <circle cx="190" cy="40" r="5" />
          <circle cx="206" cy="24" r="6" />
        </g>
      )}
      {/* listening: sound arcs by her ear */}
      {mood === "listening" && (
        <g className="companion-arcs stroke-accent" fill="none" strokeWidth="2.5" strokeLinecap="round">
          <path d="M44 112 Q36 126 44 140" />
          <path d="M32 104 Q20 126 32 148" />
        </g>
      )}
      {/* relieved: a small heart */}
      {mood === "relieved" && <path className="companion-float fill-accent" d="M188 58 c-6 -10 -20 -4 -14 8 l14 12 l14 -12 c6 -12 -8 -18 -14 -8 z" />}
    </svg>
  );
}
