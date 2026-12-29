"use client";

import { LogOut, UserRound } from "lucide-react";
import { Mark } from "@/components/Mark";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, auth, Health, quickExit } from "@/lib/api";
import { CallLinks } from "@/components/chat/parts";

function ModeNote({ health }: { health: Health | null }) {
  if (!health || health.outbound_mode === "live") return null;
  return (
    <span
      className="hidden whitespace-nowrap text-caption text-muted xl:inline"
      title={health.outbound_mode === "dry_run" ? "Nothing is sent to real people" : "Messages only go to allow-listed test recipients"}
    >
      {health.outbound_mode === "dry_run" ? "Dry run: nothing is sent" : "Sandbox: test recipients only"}
    </span>
  );
}

function DownBanner() {
  return (
    <p className="border-t border-line bg-danger-soft px-4 py-2 text-small text-danger-ink sm:px-6" role="alert">
      Awaaz cannot reach its server. If you are in danger, call <CallLinks />.
    </p>
  );
}

/** Mobile data drops. Say so at once, and point to the one thing that still works without it: a phone call. */
function OfflineBanner() {
  return (
    <p className="border-t border-line bg-hold-soft px-4 py-2 text-small text-hold sm:px-6" role="alert">
      You are offline. What you have written stays on this page. A phone call still works without data: <CallLinks />.
    </p>
  );
}

function useOnline() {
  const [online, setOnline] = useState(true);
  useEffect(() => {
    const sync = () => setOnline(navigator.onLine);
    sync();
    window.addEventListener("online", sync);
    window.addEventListener("offline", sync);
    return () => {
      window.removeEventListener("online", sync);
      window.removeEventListener("offline", sync);
    };
  }, []);
  return online;
}

/**
 * Publishes the header's real height (banners included) as --nav-h, so a full-height screen below it never pushes
 * its bottom actions, such as the emergency buttons, off a phone screen when a banner appears.
 */
function useHeaderHeight() {
  const observer = useRef<ResizeObserver | null>(null);
  return useCallback((el: HTMLElement | null) => {
    observer.current?.disconnect();
    if (!el) return;
    const set = () => document.documentElement.style.setProperty("--nav-h", `${el.offsetHeight}px`);
    set();
    observer.current = new ResizeObserver(set);
    observer.current.observe(el);
  }, []);
}

function Wordmark({ sub }: { sub?: string }) {
  return (
    <Link href="/" className="mr-2 flex min-h-11 items-center gap-2 sm:mr-6" aria-label="Awaaz home">
      <Mark size={30} className="-mr-0.5 text-accent" />
      <span className="font-heading text-title font-semibold leading-none tracking-tight">Awaaz</span>
      {sub && <span className="ml-1 border-l border-line pl-3 text-small font-semibold text-ink-2">{sub}</span>}
    </Link>
  );
}

export function Nav() {
  const path = usePathname();
  const [health, setHealth] = useState<Health | null>(null);
  const [down, setDown] = useState(false);
  const online = useOnline();
  const measure = useHeaderHeight();
  const [user, setUser] = useState<string | null>(null);

  useEffect(() => {
    const sync = () => setUser(auth.get()?.username ?? null);
    sync();
    // A saved token can be stale (account deleted, secret rotated): check it once, drop it if refused.
    if (auth.token())
      api("/api/me").catch((e) => {
        if (e instanceof ApiError && e.status === 401) auth.forget();
      });
    window.addEventListener("awaaz-auth", sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener("awaaz-auth", sync);
      window.removeEventListener("storage", sync);
    };
  }, []);

  // Checked on load and again whenever the connection comes back, so a stale "cannot reach" banner clears itself.
  useEffect(() => {
    if (!online) return;
    api<Health>("/healthz")
      .then((h) => {
        setHealth(h);
        setDown(false);
      })
      .catch(() => setDown(true));
  }, [online]);

  // The staff tools have their own, plainer header: no survivor navigation, no Quick exit.
  const tool = path.startsWith("/authorities")
    ? ["Authorities", "Complaint queue"]
    : path.startsWith("/review")
      ? ["Reviewer", "Case review"]
      : path.startsWith("/oversight")
        ? ["Higher authority", "Oversight"]
        : path.startsWith("/gateway")
          ? ["Operator", "AI Control Center"]
          : null;
  if (tool) {
    return (
      <header ref={measure} className="sticky top-0 z-(--z-header) border-b border-line bg-surface">
        <nav aria-label={tool[0]} className="flex h-(--header-h) items-center gap-4 px-4 lg:px-6">
          <Wordmark sub={tool[1]} />
          <span className="ml-auto">
            <ModeNote health={health} />
          </span>
        </nav>
        {!online ? <OfflineBanner /> : down && <DownBanner />}
      </header>
    );
  }

  const links = [
    { href: "/", label: "Home", short: "Home" },
    { href: "/about", label: "How it works", short: "About" },
  ];
  // Each opens its own staff sign-in. Hidden on phones and tablets, so the header keeps room for Exit;
  // the word "dashboard" is only added when the screen is wide enough for every link.
  const staff = [
    { href: "/authorities", label: "Authorities", dashboard: true },
    { href: "/oversight", label: "Oversight", dashboard: true },
    { href: "/review", label: "Reviewer", dashboard: true },
    { href: "/gateway", label: "AI Control Center", dashboard: false },
  ];

  return (
    <header ref={measure} className="glass sticky top-0 z-(--z-header) border-b border-line">
      <nav aria-label="Main" className="mx-auto flex h-(--header-h) w-full max-w-screen-2xl items-center gap-1 px-3 sm:px-6">
        <Wordmark />
        {links.map((l) => (
          <Link
            key={l.href}
            href={l.href}
            aria-current={path === l.href ? "page" : undefined}
            className={`flex min-h-11 items-center whitespace-nowrap px-2 text-small sm:px-3 ${
              path === l.href ? "font-semibold text-ink underline decoration-accent decoration-2 underline-offset-8" : "text-ink-2 hover:text-ink"
            }`}
          >
            <span className="hidden sm:inline">{l.label}</span>
            <span className="sm:hidden">{l.short}</span>
          </Link>
        ))}
        {staff.map((l) => (
          <Link
            key={l.href}
            href={l.href}
            className="hidden min-h-11 items-center whitespace-nowrap px-2 text-small text-ink-2 hover:text-ink lg:flex xl:px-3"
          >
            {l.label}
            {l.dashboard && <span className="hidden 2xl:inline">&nbsp;dashboard</span>}
          </Link>
        ))}
        <div className="ml-auto flex shrink-0 items-center gap-2">
          <ModeNote health={health} />
          <Link
            href="/account"
            aria-label={user ? `Account: ${user}` : "Sign in"}
            aria-current={path === "/account" ? "page" : undefined}
            className="flex min-h-11 min-w-11 items-center justify-center gap-2 px-2 text-small text-ink-2 hover:text-ink"
          >
            <UserRound size={20} strokeWidth={1.75} aria-hidden />
            <span className="hidden max-w-32 truncate sm:inline">{user ?? "Sign in"}</span>
          </Link>
          <button
            onClick={quickExit}
            className="btn btn-secondary btn-compact !min-h-11"
            title="Leaves this site at once and clears this session. Shortcut: press Esc twice."
          >
            <LogOut size={18} strokeWidth={1.75} aria-hidden />
            <span>Exit</span>
            <span className="sr-only">: leave this site now</span>
          </button>
        </div>
      </nav>
      {!online ? <OfflineBanner /> : down && <DownBanner />}
    </header>
  );
}
