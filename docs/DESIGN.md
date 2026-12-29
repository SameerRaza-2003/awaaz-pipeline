# Awaaz design direction

## Mood

Warm, modern, direct. Warm paper and ink with a plum accent, and a companion who keeps her company. The interface
speaks in short plain sentences and never raises its voice except for danger.

It should **not** feel like: a wellness app (affirmations, pastel everything), a corporate dashboard (cold blue, dense
chrome), or a toy. Warmth comes from the companion and soft background colour, never at the cost of how fast the
emergency path reads.

## The mark

آ, the first letter of آواز (awaaz, "voice"): an alif, upright like a person standing, with the madda above it, which
is literally a small wave (`components/Mark.tsx`, also `app/icon.svg`). Drawn as a calligraphic stroke, heavy at the
head and thin at the foot. It sits beside the wordmark in plum, with no tile behind it.

## No template furniture

Nothing that could belong to any product: no "pill" badges with sparkle icons, no icon-tile feature grids, no stock
logo glyphs. Each element should only make sense here. The welcome screen opens with a dictionary entry for the name,
and explains the service as two **voice notes** (`components/VoiceNote.tsx`): press play and a playhead runs along a
waveform while the transcript lights up at the system's real timings (3 s to cancel, the text at about 11 s, the call
12 s after the text, location every 2 minutes, escalation at 24 h). The transcript is the content; the waveform only
illustrates it. It plays once when it scrolls into view and shows every step at once under reduced motion.

## The companion

A hand-drawn young South Asian woman in a dupatta (`components/Companion.tsx`, pure SVG, no library). Her face says
what the app is doing; the words beside her always say the same thing, so she is decorative to screen readers.

| Mood | When |
|---|---|
| `idle` | nothing is happening; eyes and head follow the pointer, she blinks |
| `listening` | the report interview; she nods as the survivor types |
| `thinking` | an agent is working (dots above her head) |
| `serious` | an emergency is active: concerned brows, no smile, no pointer tracking |
| `relieved` | marked safe, or the report went out |
| `hello` | she waves: welcome screen, and when tapped there for the next tip |

Where: the welcome hero (large, with a speech bubble of tips), the danger question, the session header and beside each
Awaaz message. **Discreet mode removes her everywhere**, so the page looks like nothing in particular. Under
`prefers-reduced-motion` she stays still. She never sits between the survivor and the emergency button.

Two registers, one family:

- **Survivor side:** large type, generous space, one decision per screen, thumb-reachable actions.
- **Police side:** the same tokens at a smaller step, tabular, dense, neutral. A working tool.

## Typography

| Role | Face | Why |
|---|---|---|
| Headings | Newsreader (variable, optical sizes) | Editorial and warm; reads as serious and human, not corporate |
| Body and UI | Atkinson Hyperlegible Next | Built by the Braille Institute for legibility; distinct letterforms help a stressed reader on a small screen |
| Data, tool calls, references | Atkinson Hyperlegible Mono | Same family as the body, so instrumentation looks related, not bolted on |
| Urdu | Noto Nastaliq Urdu | The script people expect; line height 2.1 because Nastaliq stacks diagonally |

All fonts are self-hosted through `next/font` (no request to Google from the survivor's phone), `font-display: swap`.
Only Atkinson Hyperlegible Next is preloaded; Nastaliq downloads only when Urdu text is on screen.

Scale (rem, 16 px root):

| Token | Size | Use |
|---|---|---|
| `--text-caption` | 0.8125 (13 px) | smallest allowed; metadata only |
| `--text-small` | 0.9375 (15 px) | secondary text |
| `--text-body` | 1.0625 (17 px) | survivor body |
| `--text-lead` | 1.25 (20 px) | emphasised body, status sentence |
| `--text-title` | 1.5 (24 px) | section titles |
| `--text-display` | 2 (32 px) | screen question |
| `--text-hero` | 2.5 (40 px) | the danger question on larger screens |

Police uses `--text-small` as body and `--text-caption` for table metadata. Line height 1.55 for Latin text, 2.1 for
Urdu. Weights: 400 body, 600 labels, 600 to 700 headings. Figures in timers and tables are tabular.

## Colour

One accent is reserved for danger. Ordinary primary actions are ink, not colour.

| Token | Light | Dark | Role |
|---|---|---|---|
| `--paper` | `#F6F3EC` | `#131110` | page background |
| `--surface` | `#FFFDF9` | `#1B1916` | raised areas (sheets, inputs, table) |
| `--sunken` | `#EEEAE1` | `#24211D` | wells, code, quiet fills |
| `--ink` | `#1F1B16` | `#EFEAE2` | text, primary buttons |
| `--ink-2` | `#474037` | `#D2CABD` | secondary text |
| `--muted` | `#655D52` | `#A59D90` | metadata (5.4:1 or better everywhere) |
| `--line` | `#DED7CA` | `#302C27` | dividers |
| `--line-strong` | `#8F8576` | `#776F63` | input and control borders (3:1 or better) |
| `--danger` | `#A3231A` | `#A3231A` | emergency actions only; white text 7.5:1 |
| `--danger-ink` | `#8C1D14` | `#FFA195` | danger text |
| `--danger-soft` | `#F8E6E2` | `#3A1A16` | danger backgrounds |
| `--safe` | `#25593F` | `#25593F` | "I'm safe", confirmed; white text 8.1:1 |
| `--safe-ink` | `#255A40` | `#8FD2AC` | confirmed text |
| `--safe-soft` | `#E3EEE7` | `#16291F` | confirmed backgrounds |
| `--hold` | `#7F4E00` | `#E9B65E` | waiting, on hold, deadline near |
| `--hold-soft` | `#F6EAD3` | `#30250F` | |
| `--info` | `#2C5682` | `#8DB4E8` | running (instrumentation only), focus ring |
| `--info-soft` | `#E4ECF5` | `#18233A` | |
| `--accent` | `#5E3F78` | `#C9A8E3` | brand plum: wordmark, links in focus, eyebrow chips, the companion's kameez |
| `--accent-ink` | `#4F3366` | `#DCC3EF` | accent text, the italic second line of the hero |
| `--accent-soft` | `#EEE6F3` | `#2A2232` | her messages' avatar backdrop, the survivor's own chat bubbles, icon tiles |
| `--glow-a`, `--glow-b` | `#EAD9F2`, `#F8E3C4` | `#2C2136`, `#2F2414` | the static radial glow behind the hero and the danger question |

Rules: never use red for decoration or for non-emergency actions. Plum is never used for danger or for "safe". Every coloured state also has an icon or a word.
Dark mode is designed separately (warm near-black, lighter tonal text colours), not inverted.

## Space, shape, depth

- Spacing: 4 px base (Tailwind scale). Rhythm tiers 8 / 16 / 24 / 40 / 64.
- Radius: `--radius-sm` 6 px (chips, tags), `--radius` 10 px (buttons, inputs, panels), `--radius-lg` 16 px (sheets).
  Pills only for status chips.
- Depth: mostly borders and dividers. `--shadow-overlay` for the drawer and sheets; `.card` (one border, one soft
  shadow) for raised panels; `.btn-lift` gives the two main calls to action on the welcome screen a coloured shadow.
  The survivor header is frosted glass (`.glass`), solid paper where blur is unsupported.
- Prefer one surface with dividers over cards inside cards.
- Z-index: `--z-sticky` 10, `--z-header` 20, `--z-overlay` 40, `--z-toast` 50.
- Touch targets: 48 px minimum on survivor screens, 40 px on police screens (pointer use).

## Icons

Lucide only, outline, stroke 1.75, sizes 16 / 20 / 24 (`--icon-sm/md/lg`). Icons beside text are `aria-hidden`.
No emoji anywhere. The one exception is the WhatsApp button's hand-drawn glyph, in the same stroke style.

## Motion

Interface motion communicates a state change: alert sending, location pinging, agent running, panel opening. Durations
150 / 200 / 250 ms (`--dur-fast`, `--dur`, `--dur-slow`), ease-out `cubic-bezier(0.2, 0, 0, 1)`. No springs, no
bounce, no scroll reveals, no hover scaling. The companion alone has idle life (breathing, blinking, following the
pointer). Everything, the companion included, is still under `prefers-reduced-motion`.

## Copy

Short, specific, second person, no exclamation marks, no em-dashes, no "empower / seamless / journey" language. Say what
happened and what happens next. Example: "Amma was alerted by text 2 min ago."
