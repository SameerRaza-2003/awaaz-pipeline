"use client";

import { Loader2, MapPinOff, MessageSquare, Phone, UserRoundX, WifiOff } from "lucide-react";
import { Companion } from "@/components/Companion";
import { EmergencyNumbers, ICON, STROKE } from "./parts";
import { useEmergency } from "@/lib/emergency";

export type HelpProps = {
  contactName: string | null;
  onOpenSetup: () => void;
  armed: number | null;
  onSendNow: () => void;
  onCancelArmed: () => void;
  noContact: boolean;
  onCloseNoContact: () => void;
  locating: boolean;
  locDenied: { seconds: number; reason: string } | null;
  locText: string;
  setLocText: (v: string) => void;
  onSendWithoutLocation: () => void;
  /** The alert could not reach the server (no connection). Holds her position if the phone found one. */
  unreachable: { lat?: number; lng?: number } | null;
  contactPhone: string | null;
  onRetry: () => void;
  onCloseUnreachable: () => void;
};

export const helpActive = (p: HelpProps) => p.armed !== null || p.noContact || !!p.unreachable || p.locating || !!p.locDenied;

/** Countdown, no-contact fallback and location problems: shared by the gate and the "Get help now" shortcut. */
export function HelpStates(p: HelpProps) {
  if (p.armed !== null) return <Countdown seconds={p.armed} contactName={p.contactName} onSendNow={p.onSendNow} onCancel={p.onCancelArmed} />;
  if (p.noContact) return <NoContact onOpenSetup={p.onOpenSetup} onBack={p.onCloseNoContact} />;
  if (p.unreachable) return <Unreachable {...p} />;
  if (p.locating)
    return (
      <p className="flex min-h-16 items-center gap-3 text-lead" role="status">
        <Loader2 size={ICON.lg} strokeWidth={STROKE} className="animate-spin text-info" aria-hidden /> Finding your location…
      </p>
    );
  if (p.locDenied) return <LocationProblem {...p} />;
  return null;
}

type Props = HelpProps & {
  busy: boolean;
  onYes: () => void;
  onNo: () => void;
};

/**
 * The first and most important screen: one question, two answers within thumb reach.
 * Both answers stay in view on any screen: the panel sticks to the bottom and the text above scrolls behind it.
 * Short screens (small laptops, zoomed pages) drop the large companion; the session bar still shows her.
 */
export function Gate(p: Props) {
  return (
    <div className="scroll-thin flex min-h-0 flex-1 flex-col overflow-y-auto">
      <div className="glow flex flex-[1_0_auto] flex-col justify-center px-5 pb-6 pt-8 sm:px-8 [@media(max-height:50rem)]:pb-4 [@media(max-height:50rem)]:pt-5">
        <Companion mood={helpActive(p) ? "serious" : "idle"} size={112} className="mb-6 [@media(max-height:50rem)]:hidden" />
        <p className="label">Private and anonymous</p>
        <h1 className="mt-3 text-display font-semibold sm:text-hero">Are you in danger right now?</h1>
        {/* Once she has chosen, this reassurance would contradict the alert that is on its way. */}
        {!helpActive(p) && <p className="mt-3 max-w-md text-body text-ink-2">Take a breath. Answer when you are ready; nothing is sent until you choose.</p>}
      </div>

      <div className="sticky bottom-0 z-1 shrink-0 border-t border-line bg-surface px-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] pt-5 sm:px-8 [@media(max-height:50rem)]:pb-[max(0.75rem,env(safe-area-inset-bottom))] [@media(max-height:50rem)]:pt-4">
        {helpActive(p) ? (
          <HelpStates {...p} />
        ) : (
          <div className="space-y-3">
            <button className="btn btn-danger w-full !min-h-16 text-lead" disabled={p.busy} onClick={p.onYes}>
              Yes, I need help now
            </button>
            <button className="btn btn-secondary w-full !min-h-14" disabled={p.busy} onClick={p.onNo}>
              No, I want to report
            </button>
            <p className="pt-1 text-small text-ink-2">
              {p.contactName ? (
                <>Yes sends your location to {p.contactName} straight away.</>
              ) : (
                <>
                  Yes sends your location to your trusted contact.{" "}
                  <button className="btn-quiet font-semibold" onClick={p.onOpenSetup}>
                    Add one now
                  </button>
                </>
              )}
            </p>
            <EmergencyNumbers />
          </div>
        )}
      </div>
    </div>
  );
}

function Countdown({ seconds, contactName, onSendNow, onCancel }: { seconds: number; contactName: string | null; onSendNow: () => void; onCancel: () => void }) {
  return (
    <div className="space-y-4" role="alert">
      <div className="flex items-center gap-4">
        {/* The ring drains over the whole cancel window, so the time left reads at a glance, not only as a digit. */}
        <span className="relative grid h-16 w-16 shrink-0 place-items-center rounded-full bg-danger font-heading text-display text-on-fill">
          <svg viewBox="0 0 64 64" className="absolute inset-0 -rotate-90" aria-hidden>
            <circle cx="32" cy="32" r="29" fill="none" stroke="currentColor" strokeOpacity=".25" strokeWidth="3" />
            <circle className="countdown-ring" cx="32" cy="32" r="29" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" pathLength={100} />
          </svg>
          <span className="tabular relative">{seconds}</span>
        </span>
        <p className="text-lead">
          Alerting {contactName ?? "your trusted contact"} in {seconds} second{seconds === 1 ? "" : "s"}.
        </p>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <button className="btn btn-danger !min-h-14" onClick={onSendNow}>
          Send now
        </button>
        <button className="btn btn-secondary !min-h-14" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}

function NoContact({ onOpenSetup, onBack }: { onOpenSetup: () => void; onBack: () => void }) {
  const emergency = useEmergency();
  return (
    <div className="space-y-4" role="alert">
      <div className="flex items-start gap-3">
        <UserRoundX size={ICON.lg} strokeWidth={STROKE} className="mt-0.5 shrink-0 text-danger-ink" aria-hidden />
        <div>
          <p className="text-lead font-semibold">No trusted contact is set up, so no one can be alerted for you.</p>
          <p className="mt-1 text-body text-ink-2">Call for help directly from this phone:</p>
        </div>
      </div>
      <div className={`grid gap-3 ${emergency.primary.length > 1 ? "grid-cols-2" : ""}`}>
        {emergency.primary.map((n) => (
          <a key={n.number} className="btn btn-danger !min-h-14" href={`tel:${n.number}`}>
            <Phone size={ICON.md} strokeWidth={STROKE} aria-hidden /> {n.label} {n.number}
          </a>
        ))}
      </div>
      <div className="flex flex-wrap gap-x-6">
        <button className="btn btn-quiet !px-0" onClick={onOpenSetup}>
          Add a trusted contact
        </button>
        <button className="btn btn-quiet !px-0" onClick={onBack}>
          Back
        </button>
      </div>
    </div>
  );
}

/**
 * No connection, so Awaaz cannot alert anyone. A text message and a phone call still work without mobile data, so
 * hand her both, with her location already in the message when the phone found it.
 */
function Unreachable(p: HelpProps) {
  const emergency = useEmergency();
  const who = p.contactName ?? "your trusted contact";
  const where = p.unreachable?.lat != null ? ` This is where I am: https://maps.google.com/?q=${p.unreachable.lat.toFixed(5)},${p.unreachable.lng!.toFixed(5)}` : "";
  const body = `I need help. Please call me now.${where}`;
  return (
    <div className="space-y-4" role="alert">
      <div className="flex items-start gap-3">
        <WifiOff size={ICON.lg} strokeWidth={STROKE} className="mt-0.5 shrink-0 text-danger-ink" aria-hidden />
        <div>
          <p className="text-lead font-semibold">There is no connection, so Awaaz could not alert {who}.</p>
          <p className="mt-1 text-body text-ink-2">
            {p.contactPhone
              ? "A text message and a call still work without mobile data. Reach them yourself:"
              : "A phone call still works without mobile data. Call for help directly:"}
          </p>
        </div>
      </div>
      {p.contactPhone && (
        <div className="grid grid-cols-2 gap-3">
          <a className="btn btn-danger !min-h-14" href={`sms:${p.contactPhone}?body=${encodeURIComponent(body)}`}>
            <MessageSquare size={ICON.md} strokeWidth={STROKE} aria-hidden /> Text {where ? "my location" : "for help"}
          </a>
          <a className="btn btn-secondary !min-h-14" href={`tel:${p.contactPhone}`}>
            <Phone size={ICON.md} strokeWidth={STROKE} aria-hidden /> Call them
          </a>
        </div>
      )}
      <div className={`grid gap-3 ${emergency.primary.length > 1 ? "grid-cols-2" : ""}`}>
        {emergency.primary.map((n) => (
          <a key={n.number} className={`btn ${p.contactPhone ? "btn-secondary" : "btn-danger"} !min-h-12`} href={`tel:${n.number}`}>
            <Phone size={ICON.md} strokeWidth={STROKE} aria-hidden /> {n.label} {n.number}
          </a>
        ))}
      </div>
      <div className="flex flex-wrap gap-x-6">
        <button className="btn btn-quiet !px-0" onClick={p.onRetry}>
          Try Awaaz again
        </button>
        <button className="btn btn-quiet !px-0" onClick={p.onCloseUnreachable}>
          Back
        </button>
      </div>
    </div>
  );
}

function LocationProblem(p: HelpProps) {
  const d = p.locDenied!;
  return (
    <div className="space-y-3" role="alert">
      <div className="flex items-start gap-3">
        <MapPinOff size={ICON.lg} strokeWidth={STROKE} className="mt-0.5 shrink-0 text-hold" aria-hidden />
        <div>
          <p className="text-lead font-semibold">Your location could not be found</p>
          <p className="mt-1 text-small text-ink-2">{d.reason}</p>
        </div>
      </div>
      <label className="block">
        <span className="text-small font-semibold">Where are you? (optional)</span>
        <input
          className="field mt-1"
          dir="auto"
          placeholder="Near Liberty Market, Gulberg"
          value={p.locText}
          onChange={(e) => p.setLocText(e.target.value)}
        />
      </label>
      <button className="btn btn-danger w-full !min-h-14" onClick={p.onSendWithoutLocation}>
        Send the alert now
      </button>
      <p className="tabular text-center text-small text-muted">The alert goes out by itself in {d.seconds} s.</p>
    </div>
  );
}
