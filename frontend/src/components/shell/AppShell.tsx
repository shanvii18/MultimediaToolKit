"use client";

import React, { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ExternalLink, KeyRound, LogIn, LogOut, Menu, Moon, Sun, UserCog, X } from "lucide-react";
import { setCurrentMe } from "@/services/session";
import { ApiClient, API_BASE, BackendStatus, Me, getBackendStatus } from "@/services/apiClient";

interface AppShellProps {
  children: React.ReactNode;
}

type Theme = "dark" | "light";

function currentTheme(): Theme {
  if (typeof document === "undefined") return "dark";
  return document.documentElement.classList.contains("light") ? "light" : "dark";
}

export function AppShell({ children }: AppShellProps) {
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [theme, setTheme] = useState<Theme>("dark");
  const [me, setMe] = useState<Me | null>(null);
  const [needsSignIn, setNeedsSignIn] = useState(false);
  const [backendStatus, setBackendStatus] = useState<BackendStatus>("checking");

  const loadMe = useCallback(
    () =>
      ApiClient.getMe(true) // a first-time visitor is not "signed out": no sign-in banner for them
        .then((user) => {
          setMe(user);
          setCurrentMe(user);
          setNeedsSignIn(false);
        })
        .catch(() => {
          setMe(null);
          setCurrentMe(null);
        }),
    [],
  );

  useEffect(() => {
    setTheme(currentTheme());
    let isMounted = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    // Every API call reports reachability (see apiClient); this keeps the badge truthful between calls.
    // Online: re-check every 60 s. Not reachable: keep probing every 10 s until the server is back.
    const probe = () => {
      ApiClient.getHealth()
        .catch(() => undefined)
        .finally(() => {
          if (!isMounted) return;
          timer = setTimeout(probe, getBackendStatus() === "online" ? 60000 : 10000);
        });
    };
    ApiClient.getHealth(true)
      .then(() => loadMe())
      .catch(() => undefined)
      .then(() => ApiClient.recordVisit()) // anonymous visitor count (D59); after the session is known
      .finally(() => {
        if (isMounted) timer = setTimeout(probe, getBackendStatus() === "online" ? 60000 : 10000);
      });

    const onStatus = (e: Event) => setBackendStatus((e as CustomEvent<BackendStatus>).detail);
    // A guest who hits a limit is offered sign-up where they are; the banner is for signed-out visitors.
    const onUnauthorized = () => setNeedsSignIn(true);
    const onSignedIn = () => loadMe();
    window.addEventListener("mtk:backend-status", onStatus);
    window.addEventListener("mtk:unauthorized", onUnauthorized);
    window.addEventListener("mtk:signed-in", onSignedIn);
    return () => {
      isMounted = false;
      if (timer) clearTimeout(timer);
      window.removeEventListener("mtk:backend-status", onStatus);
      window.removeEventListener("mtk:unauthorized", onUnauthorized);
      window.removeEventListener("mtk:signed-in", onSignedIn);
    };
  }, [loadMe]);

  useEffect(() => setMobileOpen(false), [pathname]);

  const toggleTheme = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    const cl = document.documentElement.classList;
    cl.remove("dark", "light");
    cl.add(next);
    try {
      localStorage.setItem("mtk_theme", next);
    } catch (_) {}
    setTheme(next);
  };

  const signOut = async () => {
    await ApiClient.signOut();
    setMe(null);
    setCurrentMe(null);
    router.push("/login");
  };

  const navItems = [
    ...(me && me.role !== "guest" ? [{ label: "Dashboard", href: "/dashboard" }] : []),
    { label: "Convert", href: "/convert" },
    { label: "Studio", href: "/workspace" },
    { label: "Modules", href: "/modules" },
    { label: "Library", href: "/projects" },
    { label: "History", href: "/jobs" },
    ...(me?.role === "admin" ? [{ label: "Admin", href: "/admin" }] : []),
  ];

  const isDevUser = me?.auth_mode === "dev_open" && me.email.endsWith("@localhost");
  const isActive = (href: string) => pathname === href || pathname.startsWith(href + "/");
  const statusLabel =
    backendStatus === "online"
      ? "Online"
      : backendStatus === "waking"
      ? "Waking up…"
      : backendStatus === "checking"
      ? "Checking"
      : "Unreachable";
  const statusDot =
    backendStatus === "online" ? "bg-emerald-400" : backendStatus === "unreachable" ? "bg-rose-400" : "bg-amber-400 animate-pulse";

  return (
    <div className="min-h-screen flex flex-col bg-slate-950 text-slate-100 antialiased selection:bg-crimson-500 selection:text-white">
      <header className="sticky top-0 z-40 border-b border-slate-800/80 bg-slate-950/85 backdrop-blur-md">
        <div className="max-w-7xl mx-auto h-16 px-3 sm:px-6 flex items-center gap-3 sm:gap-6">
          <Link href="/" className="flex items-center gap-2 sm:gap-2.5 shrink-0 min-w-0" aria-label="MultimediaToolKit home">
            <BrandMark />
            <span className="font-bold text-[14px] sm:text-[15px] tracking-[0.28em] text-white leading-none">
              MMTK<span className="text-crimson-500">{"//"}</span>CORE
            </span>
          </Link>

          <nav className="hidden lg:flex items-center gap-1 flex-1">
            {navItems.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                className={`relative px-3 py-2 text-[12px] font-medium uppercase tracking-[0.18em] transition-colors ${
                  isActive(item.href) ? "text-white" : "text-slate-500 hover:text-crimson-400"
                }`}
              >
                {item.label}
                {isActive(item.href) && <span className="absolute left-3 right-3 -bottom-[13px] h-0.5 bg-crimson-500 shadow-[0_0_10px_#FF1F3D]" />}
              </Link>
            ))}
          </nav>

          <div className="ml-auto flex items-center gap-1.5 sm:gap-3">
            <span
              className="hidden sm:inline-flex items-center gap-1.5 text-[11px] font-mono text-slate-400"
              title={`Processing API: ${statusLabel}`}
            >
              <span className={`h-2 w-2 rounded-full ${statusDot}`} />
              <span className="hidden md:inline">{statusLabel}</span>
            </span>
            <a
              href={`${API_BASE}/docs`}
              target="_blank"
              rel="noopener noreferrer"
              className="hidden md:flex text-xs text-slate-400 hover:text-white transition-colors items-center gap-1 font-mono"
            >
              API <ExternalLink className="h-3 w-3" />
            </a>
            <button
              onClick={toggleTheme}
              className="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800/60 transition-colors"
              title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
              aria-label="Toggle colour theme"
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            {me?.role === "guest" ? (
              <div className="flex items-center gap-2">
                <span className="hidden sm:inline text-[11px] font-mono text-slate-400" data-testid="guest-left">
                  Guest · {Math.max(0, (me.guest?.limit ?? 3) - (me.guest?.used ?? 0))} free left
                </span>
                <Link
                  href="/login?mode=signup"
                  className="flex items-center gap-1.5 text-[12px] font-semibold uppercase tracking-[0.2em] px-3 sm:px-4 py-2 bg-crimson-600 hover:bg-crimson-700 text-white transition-colors"
                >
                  <LogIn className="h-4 w-4" />
                  <span className="hidden sm:inline">Sign up</span>
                </Link>
              </div>
            ) : me ? (
              <div className="flex items-center gap-1">
                <span
                  className="h-8 w-8 hex bg-crimson-500 text-[11px] font-bold text-black uppercase flex items-center justify-center"
                  aria-hidden
                >
                  {me.email.slice(0, 2)}
                </span>
                <span className="text-xs text-slate-300 font-medium hidden xl:inline max-w-[11rem] truncate ml-1" title={me.email}>
                  {isDevUser ? "Local developer" : me.email}
                </span>
                {!isDevUser && (
                  <Link href="/account" className="p-1.5 rounded-lg text-slate-400 hover:text-white" title="Account and security">
                    <UserCog className="h-4 w-4" />
                  </Link>
                )}
                {!isDevUser && (
                  <button onClick={signOut} className="p-1.5 rounded-lg text-slate-400 hover:text-white" title="Sign out">
                    <LogOut className="h-4 w-4" />
                  </button>
                )}
              </div>
            ) : (
              <Link
                href="/login"
                className="flex items-center gap-1.5 text-[12px] font-semibold uppercase tracking-[0.2em] px-3 sm:px-4 py-2 border border-crimson-500 text-crimson-400 hover:bg-crimson-500 hover:text-black transition-colors"
                aria-label="Sign in"
              >
                <LogIn className="h-4 w-4" />
                <span className="hidden sm:inline">Sign in</span>
              </Link>
            )}
            <button
              className="lg:hidden p-2 rounded-lg text-slate-300 hover:bg-slate-800/60"
              onClick={() => setMobileOpen(!mobileOpen)}
              aria-label={mobileOpen ? "Close menu" : "Open menu"}
            >
              {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {mobileOpen && (
          <nav className="lg:hidden border-t border-slate-800/80 px-4 py-3 grid grid-cols-2 gap-1">
            {navItems.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                className={`px-3 py-2.5 rounded-lg text-sm font-medium ${
                  isActive(item.href) ? "bg-slate-800 text-white" : "text-slate-400 hover:text-white"
                }`}
              >
                {item.label}
              </Link>
            ))}
          </nav>
        )}
      </header>

      {needsSignIn && !["/login", "/forgot-password", "/reset-password"].includes(pathname) && (
        <div className="px-4 sm:px-6 py-3 bg-amber-950/40 border-b border-amber-800/50 text-amber-300 text-sm flex flex-wrap items-center justify-center gap-3">
          <KeyRound className="h-4 w-4 shrink-0" />
          <span>Sign in or create a free account to convert files and see your history.</span>
          <Link href="/login" className="underline font-medium">
            Sign in
          </Link>
          <Link href="/login?mode=signup" className="underline font-medium">
            Create account
          </Link>
        </div>
      )}

      <main className="flex-1">{children}</main>

      <footer className="border-t border-slate-800/80">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-8 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-slate-500">
          <div className="flex items-center gap-2">
            <BrandMark small />
            <span className="font-mono">MMTK//CORE · five formats, twenty conversions · built by a final-year CS student</span>
          </div>
          <div className="flex items-center gap-4 font-mono">
            <Link href="/convert" className="hover:text-white">convert</Link>
            <Link href="/modules" className="hover:text-white">modules</Link>
            <a href={`${API_BASE}/docs`} target="_blank" rel="noopener noreferrer" className="hover:text-white">
              api docs
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}

/** A pulsing crimson core: the brand mark. */
export function BrandMark({ small = false }: { small?: boolean }) {
  return (
    <span
      aria-hidden
      className={`${small ? "h-2.5 w-2.5" : "h-3 w-3"} shrink-0 bg-crimson-500 shadow-[0_0_14px_#FF1F3D] animate-pulse`}
    />
  );
}
