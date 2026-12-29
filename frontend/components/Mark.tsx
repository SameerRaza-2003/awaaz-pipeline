/**
 * The Awaaz mark: آ, the first letter of آواز (awaaz, "voice"). An alif, upright like a person standing, with the
 * madda above it, which is literally a small wave: a voice over someone who stood up. Drawn by hand as a calligraphic
 * stroke (heavy at the head, thin at the foot, a slight lean), so it reads as a letter first and a symbol second.
 */
export const MARK_PATHS = [
  // madda: one breath of a wave, heavier on the rising stroke as a qalam would leave it
  "M5 10.2c1.6-3.6 4.6-4.8 7.2-2.8 1.8 1.4 3 2.6 4.6 2.6 1.6 0 3-1.2 4.4-3.4.7-1.1 2.4-.5 2.1.8-.9 4-3.7 6.6-6.8 6.3-2.1-.2-3.5-1.7-5.1-2.9-1.5-1.1-3-.7-4.4.9-.9 1-2.6.3-2-1.5z",
  // alif: tapers from the head down, leaning slightly
  "M16.4 14.6c1.8-.6 3.6.2 3.8 1.9-.2 4.6-1.2 9.2-3 13.6-.6 1.4-2.6 1.2-2.7-.3.5-4.1.6-8.6.2-12.9-.1-1.1.6-2 1.7-2.3z",
];

export function Mark({ size = 28, className = "" }: { size?: number; className?: string }) {
  return (
    <svg viewBox="0 0 32 32" width={size} height={size} className={className} aria-hidden fill="currentColor">
      <g transform="translate(1.6 -1.2)">
        {MARK_PATHS.map((d) => (
          <path key={d} d={d} />
        ))}
      </g>
    </svg>
  );
}
