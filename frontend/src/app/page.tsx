"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { FormatIcon, FORMAT_LABELS } from "@/components/convert/ConvertUi";
import { FormatNetwork } from "@/components/landing/FormatNetwork";
import { Reveal } from "@/components/landing/Reveal";
import { FORMATS, HERO_EXAMPLES, PAIR_LABELS, pairId } from "@/components/landing/conversions";

const STEP_MS = 2600;

/** Numbers come from the measurement scripts in the repo (results/*.md); none are estimates. */
const STATS = [
  { value: "20", label: "directed conversions between five formats" },
  { value: "159×", label: "faster when you repeat a conversion (result cache)" },
  { value: "259", label: "automated tests on SQLite and PostgreSQL" },
  { value: "0", label: "failed jobs with 30 concurrent users in the load test" },
];

const STEPS = [
  { n: "01", title: "Drop a file", body: "Or type text. Images, audio, video, GIFs: whatever you have." },
  { n: "02", title: "Pick what it becomes", body: "Fast on-server modes by default, AI modes one click away." },
  { n: "03", title: "Download", body: "Watch it run live, then keep it in your private history." },
];

export default function LandingPage() {
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    if (paused) return;
    const timer = setInterval(() => setIndex((i) => (i + 1) % HERO_EXAMPLES.length), STEP_MS);
    return () => clearInterval(timer);
  }, [paused]);

  const example = HERO_EXAMPLES[index];
  const marquee = Object.keys(PAIR_LABELS);

  return (
    <div className="overflow-hidden">
      {/* ---------- Hero ---------- */}
      <section
        className="relative isolate"
        onMouseMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          e.currentTarget.style.setProperty("--mx", `${e.clientX - r.left}px`);
          e.currentTarget.style.setProperty("--my", `${e.clientY - r.top}px`);
        }}
      >
        {/* Slow aurora light, a glow that follows the cursor, and film grain. */}
        <div className="absolute inset-0 -z-10 overflow-hidden pointer-events-none" aria-hidden>
          <div className="absolute -top-40 right-[-10%] h-[38rem] w-[38rem] rounded-full bg-blue-600/25 blur-[120px] animate-aurora" />
          <div className="absolute top-40 right-[20%] h-[26rem] w-[26rem] rounded-full bg-emerald-300/15 blur-[110px] animate-aurora-slow" />
          <div
            className="absolute inset-0"
            style={{ background: "radial-gradient(500px circle at var(--mx, 70%) var(--my, 40%), rgba(134, 239, 172, 0.10), transparent 60%)" }}
          />
          <div className="absolute inset-0 grain" />
        </div>
        <div className="relative max-w-7xl mx-auto px-4 sm:px-6 pt-14 pb-16 lg:pt-20 lg:pb-24 grid lg:grid-cols-[1.1fr_1fr] gap-10 items-center">
          <div className="space-y-8">
            <p className="inline-flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.22em] text-slate-400">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-300" />
              text · image · audio · video · animation
            </p>

            <h1
              className="font-display font-extrabold text-[2.6rem] leading-[1.02] sm:text-6xl xl:text-7xl text-white min-h-[5.2em] sm:min-h-[4.2em]"
              onMouseEnter={() => setPaused(true)}
              onMouseLeave={() => setPaused(false)}
            >
              Turn your
              <br />
              <span key={`f${index}`} className="inline-block animate-word-in text-blue-400">
                {example.from}
              </span>
              <br />
              into{" "}
              <span key={`t${index}`} className="inline-block animate-word-in text-emerald-300" style={{ animationDelay: "120ms" }}>
                {example.to}
                <span className="text-slate-600">.</span>
              </span>
            </h1>

            <p className="text-lg text-slate-300 max-w-xl leading-relaxed">
              One place to convert any media into any other. Most conversions run right on the server in seconds;
              AI modes are there when you want something new made.
            </p>

            <div className="flex flex-wrap items-center gap-3">
              <Link
                href={`/convert/${example.id}`}
                className="group inline-flex items-center gap-2 px-6 py-3.5 rounded-full bg-blue-600 hover:bg-blue-500 text-white font-semibold transition-colors"
              >
                Try {example.from} → {example.to.replace(/^an? /, "")}
                <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
              </Link>
              <Link
                href="/convert"
                className="inline-flex items-center gap-2 px-6 py-3.5 rounded-full border border-slate-700 text-slate-200 hover:border-emerald-300 hover:text-white font-semibold transition-colors"
              >
                See all conversions
              </Link>
            </div>

            <div className="flex gap-1.5" aria-hidden>
              {HERO_EXAMPLES.map((e, i) => (
                <button
                  key={e.id + i}
                  onClick={() => setIndex(i)}
                  className={`h-1 rounded-full transition-all ${i === index ? "w-8 bg-emerald-300" : "w-3 bg-slate-700 hover:bg-slate-500"}`}
                  tabIndex={-1}
                />
              ))}
            </div>
          </div>

          <FormatNetwork activeId={example.id} />
        </div>
      </section>

      {/* ---------- Marquee ---------- */}
      <div className="bg-emerald-300 text-slate-950 py-3 -rotate-1 scale-[1.02] border-y border-emerald-400">
        <div className="flex w-max animate-marquee">
          {[...marquee, ...marquee].map((id, i) => (
            <span key={i} className="flex items-center gap-3 px-4 font-display font-bold uppercase text-sm tracking-wide whitespace-nowrap">
              {id.replace("_to_", " → ")}
              <span className="text-blue-700">✺</span>
            </span>
          ))}
        </div>
      </div>

      {/* ---------- Matrix ---------- */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 py-24 space-y-10">
        <Reveal className="flex flex-col md:flex-row md:items-end justify-between gap-4">
          <h2 className="font-display font-extrabold text-4xl sm:text-5xl text-white max-w-2xl leading-[1.05]">
            Every pair.
            <br />
            <span className="text-slate-500">One click away.</span>
          </h2>
          <p className="text-slate-400 max-w-sm">
            Rows are what you have, columns are what you want. Pick a square to start.
          </p>
        </Reveal>

        <Reveal delay={120} className="overflow-x-auto -mx-4 px-4">
          <div className="grid grid-cols-[7rem_repeat(5,minmax(8.5rem,1fr))] gap-2 min-w-[50rem]">
            <div className="font-mono text-[10px] uppercase tracking-widest text-slate-500 self-end pb-2">from ↓ to →</div>
            {FORMATS.map((to) => (
              <div key={to} className="flex items-center gap-2 pb-2 text-sm font-semibold text-slate-300">
                <FormatIcon format={to} className="h-4 w-4 text-emerald-300" />
                {FORMAT_LABELS[to]}
              </div>
            ))}
            {FORMATS.map((from) => (
              <React.Fragment key={from}>
                <div className="flex items-center gap-2 text-sm font-semibold text-slate-300">
                  <FormatIcon format={from} className="h-4 w-4 text-blue-400" />
                  {FORMAT_LABELS[from]}
                </div>
                {FORMATS.map((to) =>
                  from === to ? (
                    <div
                      key={to}
                      className="rounded-xl border border-dashed border-slate-800 bg-[repeating-linear-gradient(135deg,transparent,transparent_6px,rgba(148,163,184,0.06)_6px,rgba(148,163,184,0.06)_7px)]"
                    />
                  ) : (
                    <Link
                      key={to}
                      href={`/convert/${pairId(from, to)}`}
                      className="group relative rounded-xl border border-slate-800 bg-slate-900/60 p-3.5 min-h-[5.5rem] flex flex-col justify-between hover:bg-blue-600 hover:border-blue-400 hover:-translate-y-0.5 hover:shadow-[0_12px_40px_-8px_rgba(59,130,246,0.7)] transition-all duration-200"
                    >
                      <span className="text-[13px] font-semibold text-slate-200 group-hover:text-white leading-snug">
                        {PAIR_LABELS[pairId(from, to)]}
                      </span>
                      <span className="flex items-center justify-between font-mono text-[10px] text-slate-500 group-hover:text-blue-100">
                        {from.slice(0, 4)} → {to.slice(0, 4)}
                        <ArrowUpRight className="h-3.5 w-3.5 opacity-0 group-hover:opacity-100 transition-opacity" />
                      </span>
                    </Link>
                  ),
                )}
              </React.Fragment>
            ))}
          </div>
        </Reveal>
      </section>

      {/* ---------- How it works ---------- */}
      <section className="border-y border-slate-800/80 bg-slate-900/40">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-20 grid md:grid-cols-3 gap-10">
          {STEPS.map((s, i) => (
            <Reveal key={s.n} delay={i * 120} className="space-y-3">
              <div className="font-display font-extrabold text-6xl text-transparent [-webkit-text-stroke:1.5px_#3B82F6]">{s.n}</div>
              <h3 className="font-display font-bold text-xl text-white">{s.title}</h3>
              <p className="text-slate-400 leading-relaxed">{s.body}</p>
            </Reveal>
          ))}
        </div>
      </section>

      {/* ---------- Numbers ---------- */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 py-24 space-y-12">
        <Reveal>
          <h2 className="font-display font-extrabold text-4xl sm:text-5xl text-white leading-[1.05]">
            Numbers, <span className="text-emerald-300">not adjectives.</span>
          </h2>
        </Reveal>
        <Reveal delay={120} className="grid sm:grid-cols-2 lg:grid-cols-4 gap-px bg-slate-800 rounded-2xl overflow-hidden border border-slate-800">
          {STATS.map((s) => (
            <div key={s.label} className="bg-slate-950 p-7 space-y-2">
              <div className="font-display font-extrabold text-5xl text-white">{s.value}</div>
              <p className="text-sm text-slate-400 leading-relaxed">{s.label}</p>
            </div>
          ))}
        </Reveal>
        <p className="font-mono text-xs text-slate-500">Every figure is measured by a script in the repository and can be re-run.</p>
      </section>

      {/* ---------- Closing CTA ---------- */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 pb-24">
        <div className="relative overflow-hidden rounded-[2rem] bg-blue-600 px-8 py-16 sm:px-14 flex flex-col md:flex-row md:items-center justify-between gap-8">
          <div className="absolute -left-20 -top-28 h-72 w-72 rounded-full bg-emerald-300/30 blur-2xl animate-aurora" aria-hidden />
          <div className="absolute right-10 -bottom-32 h-64 w-64 rounded-full border-[28px] border-emerald-300/40" aria-hidden />
          <h2 className="relative font-display font-extrabold text-4xl sm:text-6xl text-white leading-[1.02]">
            Make
            <br />
            something.
          </h2>
          <div className="relative flex flex-wrap gap-3">
            <Link
              href="/login?mode=signup"
              className="inline-flex items-center gap-2 px-6 py-3.5 rounded-full bg-slate-950 text-white font-semibold hover:bg-slate-900"
            >
              Create a free account <ArrowRight className="h-4 w-4" />
            </Link>
            <Link href="/convert" className="inline-flex items-center gap-2 px-6 py-3.5 rounded-full bg-white/15 text-white font-semibold hover:bg-white/25">
              Just browse
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
