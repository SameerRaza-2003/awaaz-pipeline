import Link from "next/link";
import { Mark } from "@/components/Mark";
import { EmergencyNumbers } from "@/components/chat/parts";

/** A wrong link should never be a dead end on a safety site: the way home and the emergency numbers are always here. */
export default function NotFound() {
  return (
    <div className="glow flex flex-1 items-center justify-center px-5 py-16">
      <div className="w-full max-w-md">
        <Mark size={44} className="text-accent" />
        <p className="tabular mt-6 font-mono text-small text-muted">404</p>
        <h1 className="mt-1 text-display font-semibold">This page does not exist.</h1>
        <p className="mt-3 text-lead text-ink-2">The link may be old or mistyped. Nothing you entered has been lost.</p>
        <div className="mt-8 grid gap-3 sm:grid-cols-2">
          <Link href="/" className="btn btn-primary">
            Go to Awaaz
          </Link>
          <Link href="/about" className="btn btn-secondary">
            How it works
          </Link>
        </div>
        {/* Numbers for where this phone is, from its time zone (112 when unknown). */}
        <EmergencyNumbers className="mt-8 border-l-4 border-danger pl-4 !text-body" />
      </div>
    </div>
  );
}
