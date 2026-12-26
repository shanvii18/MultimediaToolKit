"use client";

import { useEffect, useState } from "react";
import type { Me } from "@/services/apiClient";

/**
 * Who is using the site, shared by the shell and the pages: null = not signed in (yet),
 * role "guest" = trying it without an account (D59). The shell loads it; pages read it with useMe().
 */
let current: Me | null = null;

export function setCurrentMe(me: Me | null): void {
  current = me;
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("mtk:me", { detail: me }));
}

export function useMe(): Me | null {
  const [me, setMe] = useState<Me | null>(current);
  useEffect(() => {
    setMe(current);
    const onMe = (e: Event) => setMe((e as CustomEvent<Me | null>).detail);
    window.addEventListener("mtk:me", onMe);
    return () => window.removeEventListener("mtk:me", onMe);
  }, []);
  return me;
}

/** True for visitors without a real account (signed out, or a guest session). */
export function isAccountless(me: Me | null): boolean {
  return !me || me.role === "guest";
}
