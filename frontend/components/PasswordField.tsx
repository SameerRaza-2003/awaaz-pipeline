"use client";

import { Eye, EyeOff } from "lucide-react";
import { useState } from "react";
import { ApiError } from "@/lib/api";

/** A password input with a show/hide toggle, so a long password can be checked before signing in. */
export function PasswordField({
  id,
  value,
  onChange,
  autoComplete = "current-password",
  compact = false,
  describedBy,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  autoComplete?: string;
  compact?: boolean;
  describedBy?: string;
}) {
  const [show, setShow] = useState(false);
  return (
    <div className="relative mt-1">
      <input
        id={id}
        className={`field pr-12 ${compact ? "!min-h-11" : ""}`}
        type={show ? "text" : "password"}
        autoComplete={autoComplete}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-describedby={describedBy}
      />
      <button
        type="button"
        onClick={() => setShow((s) => !s)}
        className="absolute inset-y-0 right-0 flex w-12 items-center justify-center text-ink-2 hover:text-ink"
        aria-label={show ? "Hide password" : "Show password"}
        aria-pressed={show}
      >
        {show ? <EyeOff size={20} strokeWidth={1.75} aria-hidden /> : <Eye size={20} strokeWidth={1.75} aria-hidden />}
      </button>
    </div>
  );
}

/** What went wrong with a sign-in, in words: a refusal, too many attempts, or no server at all. */
export function signInError(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 429) return e.message || "Too many sign-in attempts. Please wait 15 minutes and try again.";
    if (e.status === 401 || e.status === 403) return "Wrong username or password.";
    if (e.status >= 500) return "The server had a problem. Please try again in a moment.";
    return e.message || "Could not sign in.";
  }
  return "Cannot reach the server. Check your connection and try again.";
}
