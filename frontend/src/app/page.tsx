"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowRight, ArrowUpRight, Sparkles } from "lucide-react";
import { FormatIcon, FORMAT_LABELS } from "@/components/convert/ConvertUi";
import { CoreHero } from "@/components/landing/CoreHero";
import { NeuralCanvas } from "@/components/landing/NeuralCanvas";
import { Reveal } from "@/components/landing/Reveal";
import { StudyShowcase } from "@/components/landing/StudyShowcase";
import { FORMATS, HERO_EXAMPLES, PAIR_LABELS, POPULAR_TASKS, pairId } from "@/components/landing/conversions";

const STEP_MS = 2800;
const GLYPHS = "!<>-_\\/[]{}=+*^?#ABCDEFGHJKLMNPQRSTUVWXYZ0123456789";

/** Numbers come from the measurement scripts in the repo (results/*.md); none are estimates. */
const STATS = [
  { value: "20", label: "directed conversions between five formats" },
  { value: "159×", label: "faster when you repeat a conversion (result cache)" },
  { value: "259", label: "automated tests on SQLite and PostgreSQL" },
  { value: "0", label: "failed jobs with 30 concurrent users in the load test" },
];

const STEPS = [
  { n: "01", title: "Add a file", body: "Drop a photo, song, video or GIF, or just type some text." },
  { n: "02", title: "Pick what you want", body: "Choose the result. Fast modes take seconds; AI modes are one click away." },
  { n: "03", title: "Download", body: "Watch it run, then download the result. No account needed to try." },
];

const LOG = [
  "video → MP3 · sound saved",
  "photo → text · words copied",
  "voice note → transcript",
  "video → subtitles · SRT ready",
  "text → speech · audio ready",
  "song → visualiser video",
  "GIF → poster",
  "video → GIF · ready to share",
];

/** Under the hood, for the curious: how the conversions run (details in the repository). */
const BUILT_WITH = [
  "Each conversion runs in its own isolated process with a 5-minute time limit, so one bad file cannot stall anyone else.",
  "Jobs wait in a PostgreSQL-backed queue and survive server restarts.",
  "FFmpeg, Tesseract, Whisper and Kokoro run on the server; AI modes use hosted models.",
  "Repeated requests are answered from a cache keyed on the file's SHA-256 fingerprint.",
];

/** Text that "decrypts" into its new value through random glyphs. */
function useScramble(target: string, delay = 0): string {
  const [shown, setShown] = useState(target);
  const prev = useRef(target);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setShown(target);
      prev.current = target;
      return;
    }
    let frame = 0;
    let timer: ReturnType<typeof setInterval> | undefined;
    const length = Math.max(target.length, prev.current.length);
    const start = setTimeout(() => {
      timer = setInterval(() => {
        let out = "";
        for (let i = 0; i < length; i++) {
          const ch = target[i] ?? "";
          out += i < frame / 2 || ch === " " ? ch : GLYPHS[Math.floor(Math.random() * GLYPHS.length)];
        }
        setShown(out);
        if (++frame > length * 2 + 2) {
          clearInterval(timer);
          setShown(target);
          prev.current = target;
        }
      }, 28);
    }, delay);
    return () => {
      clearTimeout(start);
      if (timer) clearInterval(timer);
    };
  }, [target, delay]);
  return shown;
}

function Clock() {
  const [now, setNow] = useState("");
  useEffect(() => {
    const tick = () => setNow(new Date().toTimeString().slice(0, 8));
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, []);
  return <span>{now}</span>;
}

export default function LandingPage() {
  const [index, setIndex] = useState(0);

  useEffect(() => {
    const timer = setInterval(() => setIndex((i) => (i + 1) % HERO_EXAMPLES.length), STEP_MS);
    return () => clearInterval(timer);
  }, []);

  const example = HERO_EXAMPLES[index];
  const from = useScramble(example.from);
  const to = useScramble(example.to, 180);

  return (
    <div className="always-dark overflow-hidden bg-[#030303]">
      {/* ---------- Hero ---------- */}
      <section className="relative isolate min-h-[calc(100vh-4rem)] flex flex-col">
        <div className="absolute inset-0 -z-10 pointer-events-none" aria-hidden>
          <NeuralCanvas className="absolute inset-0 w-full h-full" />
          <div className="sweep" />
          <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_60%_50%,transparent_40%,#000_100%)]" />
          <div className="absolute inset-0 scanlines" />
        </div>
        {[
          "left-4 top-4 border-l-2 border-t-2",
          "right-4 top-4 border-r-2 border-t-2",
          "left-4 bottom-12 border-l-2 border-b-2",
          "right-4 bottom-12 border-r-2 border-b-2",
        ].map((c) => (
          <span key={c} className={`absolute h-6 w-6 border-crimson-500/70 pointer-events-none ${c}`} aria-hidden />
        ))}

        <div className="flex-1 max-w-7xl w-full mx-auto px-6 sm:px-10 py-12 lg:py-0 grid lg:grid-cols-[1.05fr_1fr] gap-12 items-center">
          <div>
            <Link
              href="/#study"
              className="mb-6 inline-flex items-center gap-2 px-3 py-1.5 rounded-full border border-crimson-500/60 bg-crimson-500/10 text-xs text-crimson-200 hover:bg-crimson-500/20 transition"
            >
              <Sparkles className="h-3.5 w-3.5 text-crimson-400" />
              <span>
                <b className="text-white">New:</b> turn any YouTube lecture into notes & mind maps
              </span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <p className="flex items-center gap-3 font-mono text-[11px] uppercase tracking-[0.35em] text-crimson-500">
              <span className="h-px w-9 bg-crimson-500" />
              Free online media converter
            </p>

            <h1 className="mt-6 mb-7 font-bold text-[2.7rem] sm:text-6xl xl:text-[5.5rem] leading-[0.92] text-white min-h-[3.9em]">
              Turn your
              <br />
              <span className="text-crimson-500 glow-text">{from}</span>
              <br />
              into <span className="text-crimson-500 glow-text">{to}</span>
            </h1>

            <p className="font-mono text-sm leading-7 text-slate-400 max-w-lg">
              Turn videos into MP3s, photos into text, text into speech and more. Free to try, no account needed.
            </p>

            <div className="mt-9 flex flex-wrap gap-3.5">
              <Link
                href="/convert"
                className="cut-corner inline-flex items-center gap-2 px-7 py-4 bg-crimson-500 text-black text-[13px] font-bold uppercase tracking-[0.25em] shadow-[0_0_40px_rgba(255,31,61,0.55)] hover:brightness-125 hover:-translate-x-0.5 hover:-translate-y-0.5 transition"
              >
                Start converting <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                href="/convert#all"
                className="inline-flex items-center px-7 py-4 border border-crimson-500 text-crimson-400 text-[13px] font-bold uppercase tracking-[0.25em] hover:bg-crimson-500/30 hover:text-white transition"
              >
                See all tools
              </Link>
            </div>

            <div className="mt-8">
              <p className="font-mono text-[11px] uppercase tracking-[0.25em] text-slate-500 mb-3">Popular</p>
              <div className="flex flex-wrap gap-2">
                {POPULAR_TASKS.map((t) => (
                  <Link
                    key={t.id}
                    href={`/convert/${t.id}`}
                    title={t.hint}
                    className="px-3.5 py-2 border border-slate-700 bg-black/60 text-sm text-slate-200 hover:border-crimson-500 hover:text-white transition-colors"
                  >
                    {t.label}
                  </Link>
                ))}
              </div>
            </div>
          </div>

          <CoreHero activeId={example.id} />
        </div>

        <div className="hidden md:block absolute left-10 bottom-14 font-mono text-[10px] uppercase tracking-[0.2em] leading-5 text-slate-500" aria-hidden>
          <span className="text-crimson-500">5</span> formats · <span className="text-crimson-500">20</span> tools
          <br />
          <Clock />
        </div>

        <div className="relative border-t border-slate-800 bg-black/90 h-9 overflow-hidden whitespace-nowrap font-mono text-[11px] text-slate-500">
          <div className="inline-block py-2.5 animate-marquee">
            {[...LOG, ...LOG].map((line, i) => (
              <span key={i} className="px-4">
                <span className="text-crimson-500">▲</span> {line}
                <span className="pl-8 text-slate-700">{"//"}</span>
              </span>
            ))}
          </div>
        </div>
      </section>

      <StudyShowcase />

      {/* ---------- Matrix ---------- */}
      <section className="max-w-7xl mx-auto px-6 sm:px-10 py-24 space-y-10">
        <Reveal className="flex flex-col md:flex-row md:items-end justify-between gap-4">
          <div>
            <p className="font-mono text-[11px] uppercase tracking-[0.35em] text-crimson-500 mb-4">{"// all tools"}</p>
            <h2 className="font-bold text-4xl sm:text-5xl text-white leading-[1.02]">
              Every pair.
              <br />
              <span className="text-slate-600">One click away.</span>
            </h2>
          </div>
          <p className="font-mono text-sm text-slate-500 max-w-sm">Rows: what you have. Columns: what you want. Pick a cell.</p>
        </Reveal>

        <Reveal delay={120} className="overflow-x-auto -mx-6 px-6">
          <div className="grid grid-cols-[7rem_repeat(5,minmax(8.5rem,1fr))] gap-1.5 min-w-[50rem]">
            <div className="font-mono text-[10px] uppercase tracking-widest text-slate-600 self-end pb-2">from ↓ to →</div>
            {FORMATS.map((t) => (
              <div key={t} className="flex items-center gap-2 pb-2 text-xs font-bold uppercase tracking-[0.2em] text-slate-300">
                <FormatIcon format={t} className="h-4 w-4 text-crimson-500" />
                {FORMAT_LABELS[t]}
              </div>
            ))}
            {FORMATS.map((f) => (
              <React.Fragment key={f}>
                <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-[0.2em] text-slate-300">
                  <FormatIcon format={f} className="h-4 w-4 text-crimson-500" />
                  {FORMAT_LABELS[f]}
                </div>
                {FORMATS.map((t) =>
                  f === t ? (
                    <div
                      key={t}
                      className="border border-dashed border-slate-800 bg-[repeating-linear-gradient(135deg,transparent,transparent_6px,rgba(255,31,61,0.06)_6px,rgba(255,31,61,0.06)_7px)]"
                    />
                  ) : (
                    <Link
                      key={t}
                      href={`/convert/${pairId(f, t)}`}
                      className="group relative border border-slate-800 bg-[#0a0a0a] p-3.5 min-h-[5.5rem] flex flex-col justify-between hover:border-crimson-500 hover:bg-crimson-950 hover:shadow-[0_0_30px_-6px_#FF1F3D] transition-all duration-200"
                    >
                      <span className="text-[13px] font-semibold text-slate-200 group-hover:text-white leading-snug">
                        {PAIR_LABELS[pairId(f, t)]}
                      </span>
                      <span className="flex items-center justify-between font-mono text-[10px] text-slate-600 group-hover:text-crimson-300">
                        {f.slice(0, 4)}→{t.slice(0, 4)}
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

      {/* ---------- Steps ---------- */}
      <section className="border-y border-slate-800 bg-[#070707]">
        <div className="max-w-7xl mx-auto px-6 sm:px-10 py-20 grid md:grid-cols-3 gap-10">
          {STEPS.map((s, i) => (
            <Reveal key={s.n} delay={i * 120} className="space-y-3">
              <div className="font-bold text-6xl text-transparent [-webkit-text-stroke:1.5px_#FF1F3D]">{s.n}</div>
              <h3 className="font-bold text-xl uppercase tracking-[0.15em] text-white">{s.title}</h3>
              <p className="font-mono text-sm text-slate-500 leading-7">{s.body}</p>
            </Reveal>
          ))}
        </div>
      </section>

      {/* ---------- Numbers ---------- */}
      <section className="max-w-7xl mx-auto px-6 sm:px-10 py-24 space-y-12">
        <Reveal>
          <p className="font-mono text-[11px] uppercase tracking-[0.35em] text-crimson-500 mb-4">{"// under the hood"}</p>
          <h2 className="font-bold text-4xl sm:text-5xl text-white leading-[1.02]">
            How it&apos;s <span className="text-crimson-500 glow-text">built.</span>
          </h2>
        </Reveal>
        <Reveal delay={60} className="grid md:grid-cols-2 gap-x-10 gap-y-3 font-mono text-sm text-slate-400 leading-7">
          {BUILT_WITH.map((line) => (
            <p key={line} className="flex gap-3">
              <span className="text-crimson-500">▸</span>
              {line}
            </p>
          ))}
        </Reveal>
        <Reveal delay={120} className="grid sm:grid-cols-2 lg:grid-cols-4 gap-px bg-slate-800 border border-slate-800">
          {STATS.map((s) => (
            <div key={s.label} className="bg-[#050505] p-7 space-y-2">
              <div className="font-bold text-5xl text-white">{s.value}</div>
              <p className="font-mono text-xs text-slate-500 leading-6">{s.label}</p>
            </div>
          ))}
        </Reveal>
        <p className="font-mono text-xs text-slate-600">Every figure is measured by a script in the repository and can be re-run.</p>
      </section>

      {/* ---------- Closing CTA ---------- */}
      <section className="max-w-7xl mx-auto px-6 sm:px-10 pb-24">
        <div className="relative overflow-hidden border border-crimson-500/60 bg-[radial-gradient(ellipse_at_left,rgba(255,31,61,0.25),transparent_60%)] px-8 py-16 sm:px-14 flex flex-col md:flex-row md:items-center justify-between gap-8">
          <div className="absolute inset-0 scanlines pointer-events-none" aria-hidden />
          <h2 className="relative font-bold text-4xl sm:text-6xl text-white leading-[0.95]">
            Try it
            <br />
            <span className="text-crimson-500 glow-text">now.</span>
          </h2>
          <div className="relative flex flex-wrap gap-3">
            <Link
              href="/convert"
              className="cut-corner inline-flex items-center gap-2 px-7 py-4 bg-crimson-500 text-black text-[13px] font-bold uppercase tracking-[0.25em] hover:brightness-125"
            >
              Start converting <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              href="/login?mode=signup"
              className="inline-flex items-center px-7 py-4 border border-slate-700 text-slate-300 text-[13px] font-bold uppercase tracking-[0.25em] hover:border-crimson-500 hover:text-white"
            >
              Create free account
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
