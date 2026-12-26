"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, AlertCircle, Loader2, RefreshCw, Search, Shuffle } from "lucide-react";
import { ApiClient, BackendStatus, cachedConversions, describeError, SNAPSHOT_CONVERSIONS } from "@/services/apiClient";
import { Conversion, MediaFormat } from "@/types";
import { FormatIcon, FORMAT_LABELS, StatusBadge } from "@/components/convert/ConvertUi";
import { isAccountless, useMe } from "@/services/session";
import { POPULAR_TASKS, SEARCH_WORDS } from "@/components/landing/conversions";

const FORMATS: MediaFormat[] = ["text", "image", "audio", "video", "animation"];

export default function ConvertCatalogPage() {
  // Render at once from the saved catalogue; the live engine status replaces it when the API answers.
  const accountless = isAccountless(useMe());
  const [conversions, setConversions] = useState<Conversion[]>(SNAPSHOT_CONVERSIONS);
  const [live, setLive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [waking, setWaking] = useState(false);
  const [query, setQuery] = useState("");

  const load = React.useCallback(() => {
    setError(null);
    ApiClient.listConversions()
      .then((list) => {
        setConversions(list);
        setLive(true);
        setError(null);
      })
      .catch((e) => setError(describeError(e)));
  }, []);

  useEffect(() => {
    setConversions(cachedConversions());
    load();
    // Requests are retried automatically while the server wakes up; reload as soon as it is back.
    const onStatus = (e: Event) => {
      const status = (e as CustomEvent<BackendStatus>).detail;
      setWaking(status === "waking");
      if (status === "online") setLive((isLive) => {
        if (!isLive) load();
        return isLive;
      });
    };
    window.addEventListener("mtk:backend-status", onStatus);
    return () => window.removeEventListener("mtk:backend-status", onStatus);
  }, [load]);

  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matches = (c: Conversion) => {
    if (!words.length) return true;
    const hay = `${c.title} ${c.description} ${c.source} ${c.target} ${SEARCH_WORDS[c.id] || ""}`.toLowerCase();
    return words.every((w) => hay.includes(w));
  };

  const bySource = useMemo(() => {
    const map: Record<string, Conversion[]> = {};
    conversions.forEach((c) => {
      (map[c.source] = map[c.source] || []).push(c);
    });
    return map;
  }, [conversions]);

  const unavailableCount = conversions.filter((c) => c.status !== "available").length;
  const shownCount = conversions.filter(matches).length;

  return (
    <div className="p-4 sm:p-8 max-w-7xl mx-auto space-y-8">
      <div className="space-y-2">
        <h1 className="text-2xl font-bold text-white flex items-center gap-3">
          <Shuffle className="h-6 w-6 text-crimson-400" />
          <span>Convert media</span>
        </h1>
        <p className="text-sm text-slate-400 max-w-3xl">Pick what you have and what you want. Free to try, no account needed.</p>
        {!live && waking && (
          <p className="text-xs text-slate-500 font-mono flex items-center gap-2">
            <Loader2 className="h-3 w-3 animate-spin" />
            Waking up the server (free hosting sleeps when idle). You can browse meanwhile.
          </p>
        )}
        {live && unavailableCount > 0 && (
          <p className="text-xs text-amber-300 font-mono">Some tools are temporarily unavailable on the server.</p>
        )}
      </div>

      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-slate-300 uppercase tracking-wider">Popular</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {POPULAR_TASKS.map((t) => {
            const c = conversions.find((x) => x.id === t.id);
            return (
              <Link
                key={t.id}
                href={`/convert/${t.id}`}
                className="p-4 border border-slate-800 bg-slate-900/60 hover:border-crimson-500/60 hover:bg-slate-900 transition-colors space-y-1.5"
              >
                <span className="flex items-center gap-2 text-white font-semibold text-sm">
                  {c && <FormatIcon format={c.source} className="h-4 w-4 text-slate-400" />}
                  <ArrowRight className="h-3.5 w-3.5 text-slate-500" />
                  {c && <FormatIcon format={c.target} className="h-4 w-4 text-crimson-400" />}
                  {t.label}
                </span>
                <span className="block text-xs text-slate-400">{t.hint}</span>
              </Link>
            );
          })}
        </div>
      </section>

      <div id="all" className="scroll-mt-24 space-y-2">
        <label htmlFor="tool-search" className="sr-only">
          Search tools
        </label>
        <div className="relative max-w-xl">
          <Search className="h-4 w-4 text-slate-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            id="tool-search"
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search tools, e.g. mp3, subtitles, gif, photo to text"
            className="w-full pl-10 pr-4 py-3 bg-slate-950 border border-slate-800 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-crimson-500"
          />
        </div>
        {words.length > 0 && (
          <p className="text-xs text-slate-500">
            {shownCount === 0 ? "No tool matches that. Try another word, like mp3, text or gif." : `${shownCount} tool${shownCount === 1 ? "" : "s"} found`}
          </p>
        )}
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-950/40 border border-rose-800/60 text-rose-300 text-sm flex items-center gap-3">
          <AlertCircle className="h-5 w-5 text-rose-400 shrink-0" />
          <span className="flex-1">{error}</span>
          <button
            onClick={load}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-900/50 hover:bg-rose-900 text-rose-100 text-xs font-medium"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Retry
          </button>
        </div>
      )}

      {FORMATS.filter((source) => (bySource[source] || []).some(matches)).map((source) => (
          <section key={source} className="space-y-3">
            <h2 className="text-sm font-semibold text-slate-300 uppercase tracking-wider flex items-center gap-2">
              <FormatIcon format={source} className="h-4 w-4 text-crimson-400" />
              <span>From {FORMAT_LABELS[source]}</span>
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
              {(bySource[source] || []).filter(matches).map((c) => {
                const runnable = c.status !== "coming_soon";
                const card = (
                  <div
                    className={`h-full p-5 rounded-2xl border space-y-3 transition-all ${
                      runnable
                        ? "bg-slate-900/60 border-slate-800 hover:border-crimson-500/50 hover:bg-slate-900"
                        : "bg-slate-900/30 border-slate-800/60 opacity-70"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-white font-semibold text-sm">
                        <FormatIcon format={c.source} className="h-4 w-4 text-slate-400" />
                        <ArrowRight className="h-3.5 w-3.5 text-slate-500" />
                        <FormatIcon format={c.target} className="h-4 w-4 text-crimson-400" />
                        <span>{c.title}</span>
                      </div>
                    </div>
                    <p className="text-xs text-slate-400 leading-relaxed">{c.description}</p>
                    <div className="flex flex-wrap items-center gap-2">
                      {c.status !== "available" && <StatusBadge status={c.status} />}
                      {accountless && (c.source === "video" || c.target === "video") && (
                        <span className="text-[10px] font-mono px-1.5 py-0.5 border border-crimson-500/40 text-crimson-300">
                          🔒 Sign up to use
                        </span>
                      )}
                    </div>
                  </div>
                );
                return runnable ? (
                  <Link key={c.id} href={`/convert/${c.id}`}>
                    {card}
                  </Link>
                ) : (
                  <div key={c.id}>{card}</div>
                );
              })}
            </div>
          </section>
        ))}
    </div>
  );
}
