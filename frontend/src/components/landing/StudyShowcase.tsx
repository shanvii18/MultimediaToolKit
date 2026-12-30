"use client";

import Link from "next/link";
import {
  ArrowRight,
  Brain,
  Clock,
  FileDown,
  GraduationCap,
  Lightbulb,
  Link2,
  MessageCircleQuestion,
  Sparkles,
  Workflow,
} from "lucide-react";
import { MindMap } from "@/components/study/MindMap";
import { Reveal } from "@/components/landing/Reveal";

/** Taken from a real run on a public lecture (Binary Search, D62/D63), trimmed for the home page. */
const EXAMPLE_MAP = {
  center: "Binary Search",
  branches: [
    {
      label: "Introduction",
      t: 0,
      children: ["Array sorted hona zaroori hai", "Mid se search start karte hain"],
    },
    {
      label: "Example",
      t: 120,
      children: ["mid = floor((B + E) / 2)", "Bada item ho toh right half dekho"],
    },
    {
      label: "Algorithm",
      t: 377,
      children: ["While loop condition B ≤ E", "Mil gaya toh LOC = mid"],
    },
  ],
};

const FEATURES = [
  { icon: Brain, title: "Mind maps", body: "The whole lecture on one colourful page, like a revision guide." },
  { icon: Workflow, title: "Flowcharts", body: "Every process and algorithm drawn step by step." },
  { icon: Lightbulb, title: "Memory tricks", body: "Short tricks that help you remember the formulas and the steps." },
  { icon: GraduationCap, title: "Exam questions", body: "2, 5 and 10-mark questions with answers." },
  { icon: MessageCircleQuestion, title: "Ask a doubt", body: "Answers from the lecture, with the moment it was said." },
  { icon: FileDown, title: "PDF for your phone", body: "Download the notes and revise anywhere." },
];

const FLOW = ["Paste a YouTube link", "AI watches the lecture", "Notes, mind map & questions"];

const stamp = (t: number | null | undefined) =>
  t == null ? null : (
    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-crimson-300 bg-white/70 text-crimson-700 font-mono text-[11px] shrink-0">
      <Clock className="h-3 w-3" />
      {Math.floor(t / 60)}:{String(t % 60).padStart(2, "0")}
    </span>
  );

/** Home-page feature block for Study mode (Lecture to Notes). */
export function StudyShowcase() {
  return (
    <section id="study" className="relative border-y border-crimson-900/60 bg-[#070304]">
      <div
        className="absolute inset-0 pointer-events-none bg-[radial-gradient(ellipse_at_20%_0%,rgba(255,31,61,0.18),transparent_55%)]"
        aria-hidden
      />
      <div className="relative max-w-7xl mx-auto px-6 sm:px-10 py-24 grid lg:grid-cols-[0.9fr_1.1fr] gap-14 items-center">
        <Reveal className="space-y-7">
          <p className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-crimson-500/60 bg-crimson-500/10 font-mono text-[11px] uppercase tracking-[0.25em] text-crimson-300">
            <Sparkles className="h-3.5 w-3.5" /> New · Study mode
          </p>
          <h2 className="font-bold text-4xl sm:text-5xl text-white leading-[1.02]">
            Lecture in.
            <br />
            <span className="text-crimson-500 glow-text">Exam notes out.</span>
          </h2>
          <p className="font-mono text-sm leading-7 text-slate-400 max-w-lg">
            Paste a YouTube lecture (up to 60 minutes) and get short notes, detailed notes, mind maps, flowcharts and exam
            questions, in Hinglish, Hindi or English. Every section has a timestamp you can click.
          </p>

          <ol className="flex flex-wrap items-center gap-2 text-sm">
            {FLOW.map((step, i) => (
              <li key={step} className="flex items-center gap-2">
                <span className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-slate-900 border border-slate-700 text-slate-200">
                  <span className="h-5 w-5 rounded-full bg-crimson-500 text-black text-[11px] font-bold flex items-center justify-center">
                    {i + 1}
                  </span>
                  {step}
                </span>
                {i < FLOW.length - 1 && <ArrowRight className="h-4 w-4 text-crimson-500" />}
              </li>
            ))}
          </ol>

          <div className="grid sm:grid-cols-2 gap-3">
            {FEATURES.map((f) => (
              <div key={f.title} className="flex gap-3 p-3 rounded-xl bg-white/[0.03] border border-slate-800">
                <f.icon className="h-5 w-5 text-crimson-400 shrink-0 mt-0.5" />
                <div>
                  <div className="text-sm font-semibold text-white">{f.title}</div>
                  <div className="text-xs text-slate-400 leading-5">{f.body}</div>
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-4">
            <Link
              href="/study"
              className="cut-corner inline-flex items-center gap-2 px-7 py-4 bg-crimson-500 text-black text-[13px] font-bold uppercase tracking-[0.25em] shadow-[0_0_40px_rgba(255,31,61,0.45)] hover:brightness-125 transition"
            >
              Make my notes <ArrowRight className="h-4 w-4" />
            </Link>
            <span className="font-mono text-xs text-slate-500">Free · needs a free account</span>
          </div>
        </Reveal>

        <Reveal delay={120} className="space-y-3">
          <div className="flex items-center gap-2 p-2 pl-3 rounded-xl bg-slate-950 border border-slate-700">
            <Link2 className="h-4 w-4 text-slate-500 shrink-0" />
            <span className="flex-1 truncate font-mono text-xs text-slate-400">youtube.com/watch?v=…  (your lecture)</span>
            <span className="px-3 py-1.5 rounded-lg bg-crimson-600 text-white text-xs font-semibold">Make my notes</span>
          </div>
          <MindMap map={EXAMPLE_MAP} stamp={stamp} />
          <p className="font-mono text-[11px] text-slate-600">Example from a real run on a public Binary Search lecture.</p>
        </Reveal>
      </div>
    </section>
  );
}
