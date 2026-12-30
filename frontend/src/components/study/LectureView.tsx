"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Clock, Download, Lightbulb, Loader2, MessageCircleQuestion, RefreshCw, Send } from "lucide-react";
import {
  ApiClient,
  describeError,
  type Doubt,
  type ExamQuestion,
  type LectureData,
  type LectureDiagram,
  type LectureTopic,
} from "@/services/apiClient";
import { Formula } from "@/components/study/Formula";
import { MermaidDiagram } from "@/components/study/MermaidDiagram";
import { MindMap, mindMapFor } from "@/components/study/MindMap";

type Tab = "short" | "long" | "questions" | "doubts";
const TABS: [Tab, string][] = [
  ["short", "Short notes"],
  ["long", "Detailed notes"],
  ["questions", "Questions"],
  ["doubts", "Ask a doubt"],
];

/** Which topic each diagram belongs under (by time); the rest go at the end. */
function placeDiagrams(topics: LectureTopic[], diagrams: LectureDiagram[]) {
  const byTopic = new Map<number, LectureDiagram[]>();
  const rest: LectureDiagram[] = [];
  for (const d of diagrams) {
    let at = -1;
    if (d.t !== null) topics.forEach((t, i) => t.t !== null && t.t <= d.t! + 5 && (at = i));
    if (at < 0) rest.push(d);
    else byTopic.set(at, [...(byTopic.get(at) || []), d]);
  }
  return { byTopic, rest };
}

function DiagramFigure({ d, onSeek }: { d: LectureDiagram; onSeek: (t: number) => void }) {
  return (
    <figure className="space-y-2 break-inside-avoid">
      <figcaption className="font-semibold text-white flex flex-wrap items-center gap-2">
        {d.title} <Stamp t={d.t} onSeek={onSeek} />
      </figcaption>
      <MermaidDiagram code={d.mermaid} points={d.points} />
    </figure>
  );
}
// Reasons where trying again can help (the finished parts are kept).
const RETRYABLE = new Set(["ai_quota", "ai_failed", "quota_user", "quota_project", "internal"]);

export function mmss(t: number): string {
  const s = Math.max(0, Math.floor(t));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

function Stamp({ t, onSeek }: { t: number | null | undefined; onSeek: (t: number) => void }) {
  if (t === null || t === undefined) return null;
  return (
    <button
      type="button"
      onClick={() => onSeek(t)}
      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-crimson-500/10 border border-crimson-500/30 text-crimson-300 text-[11px] font-mono hover:bg-crimson-500/20 print:border-0 print:p-0"
      title="Play from here"
    >
      <Clock className="h-3 w-3 print:hidden" />
      {mmss(t)}
    </button>
  );
}

/** Video player that can jump to a moment: YouTube (iframe API messages) or the uploaded recording. */
function Player({ lecture, seekRef }: { lecture: LectureData; seekRef: React.MutableRefObject<(t: number) => void> }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const media = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    seekRef.current = (t: number) => {
      if (frame.current?.contentWindow) {
        const send = (func: string, args: unknown[] = []) =>
          frame.current?.contentWindow?.postMessage(JSON.stringify({ event: "command", func, args }), "*");
        send("seekTo", [t, true]);
        send("playVideo");
      } else if (media.current) {
        media.current.currentTime = t;
        void media.current.play().catch(() => undefined);
      }
      frame.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    };
  }, [seekRef]);

  if (lecture.source === "youtube" && lecture.video_id) {
    return (
      <div className="aspect-video w-full rounded-xl overflow-hidden border border-slate-800 bg-black">
        <iframe
          ref={frame}
          className="w-full h-full"
          src={`https://www.youtube-nocookie.com/embed/${lecture.video_id}?enablejsapi=1&rel=0&playsinline=1`}
          title={lecture.title || "Lecture video"}
          allow="accelerometer; autoplay; encrypted-media; gyroscope; picture-in-picture"
          allowFullScreen
        />
      </div>
    );
  }
  if (lecture.asset_id) {
    return (
      <video
        ref={media}
        controls
        playsInline
        className="w-full rounded-xl border border-slate-800 bg-black"
        src={ApiClient.getDownloadUrl({ download_url: `/api/v1/assets/${lecture.asset_id}/download` })}
      />
    );
  }
  return null;
}

function QuestionList({ title, items, onSeek }: { title: string; items: ExamQuestion[]; onSeek: (t: number) => void }) {
  if (!items.length) return null;
  return (
    <section className="space-y-3">
      <h3 className="text-lg font-bold text-white">{title}</h3>
      {items.map((q, i) => (
        <details key={i} className="group p-4 rounded-xl bg-slate-900/60 border border-slate-800 break-inside-avoid" open={false}>
          <summary className="cursor-pointer text-slate-100 font-medium flex gap-2 items-start">
            <span className="text-crimson-400 font-mono">Q{i + 1}.</span>
            <span className="flex-1">{q.q}</span>
            <Stamp t={q.t} onSeek={onSeek} />
          </summary>
          <p className="mt-3 text-sm text-slate-300 whitespace-pre-line">{q.a}</p>
        </details>
      ))}
    </section>
  );
}

function DoubtChat({ lecture, onSeek }: { lecture: LectureData; onSeek: (t: number) => void }) {
  const [doubts, setDoubts] = useState<Doubt[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (lecture.sample) return;
    ApiClient.listDoubts(lecture.id).then(setDoubts).catch(() => undefined);
  }, [lecture.id, lecture.sample]);

  if (lecture.sample) {
    return (
      <p className="text-sm text-slate-400">
        Doubt chat works on your own lectures.{" "}
        <Link href="/login?mode=signup" className="text-crimson-400 underline">
          Create a free account
        </Link>{" "}
        and make notes for any public YouTube lecture.
      </p>
    );
  }

  const ask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (question.trim().length < 3 || busy) return;
    setBusy(true);
    setError(null);
    try {
      const d = await ApiClient.askDoubt(lecture.id, question.trim());
      setDoubts((x) => [...x, d]);
      setQuestion("");
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <p className="text-xs text-slate-500">
        Answers come from this lecture&apos;s transcript and notes, with the moments they are based on.
      </p>
      {doubts.map((d) => (
        <div key={d.id} className="space-y-2">
          <p className="ml-auto max-w-[85%] w-fit px-3 py-2 rounded-xl bg-crimson-600/20 border border-crimson-500/30 text-sm text-slate-100">
            {d.question}
          </p>
          <div className="max-w-[95%] px-3 py-2 rounded-xl bg-slate-900/70 border border-slate-800 text-sm text-slate-200 space-y-2">
            {d.in_lecture ? (
              <>
                <p className="whitespace-pre-line">{d.answer}</p>
                <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                  From the lecture at {d.timestamps.map((t) => <Stamp key={t} t={t} onSeek={onSeek} />)}
                </div>
              </>
            ) : (
              <>
                <p className="text-amber-300 text-xs font-semibold">This lecture doesn&apos;t cover this.</p>
                {d.outside_answer && (
                  <div>
                    <p className="text-[11px] uppercase tracking-wider text-slate-500 mb-1">Outside this lecture</p>
                    <p className="whitespace-pre-line text-slate-300">{d.outside_answer}</p>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      ))}
      <form onSubmit={ask} className="flex gap-2">
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={1000}
          placeholder="Ask a doubt about this lecture…"
          aria-label="Your doubt"
          className="flex-1 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-slate-100 focus:outline-none focus:border-crimson-500"
        />
        <button
          type="submit"
          disabled={busy || question.trim().length < 3}
          className="px-3 py-2 rounded-lg bg-crimson-600 hover:bg-crimson-700 disabled:opacity-50 text-white text-sm flex items-center gap-1.5"
        >
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
          Ask
        </button>
      </form>
      {error && <p className="text-sm text-rose-300">{error}</p>}
    </div>
  );
}

/** Progress, errors and the finished notes for one lecture (also used for the public sample). */
export function LectureView({ initial }: { initial: LectureData }) {
  const [lecture, setLecture] = useState(initial);
  const [tab, setTab] = useState<Tab>("short");
  const [retrying, setRetrying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const seekRef = useRef<(t: number) => void>(() => undefined);
  const onSeek = useCallback((t: number) => seekRef.current(t), []);

  // "Download PDF" prints every answer: open all collapsed questions first.
  useEffect(() => {
    const open = () => document.querySelectorAll<HTMLDetailsElement>(".lecture-print details").forEach((d) => (d.open = true));
    window.addEventListener("beforeprint", open);
    return () => window.removeEventListener("beforeprint", open);
  }, []);

  const busy = lecture.status === "queued" || lecture.status === "running";
  useEffect(() => {
    if (!busy || lecture.sample) return;
    const timer = setInterval(() => {
      ApiClient.getLecture(lecture.id)
        .then(setLecture)
        .catch(() => undefined);
    }, 3000);
    return () => clearInterval(timer);
  }, [busy, lecture.id, lecture.sample]);

  const retry = async () => {
    setRetrying(true);
    setError(null);
    try {
      setLecture(await ApiClient.retryLecture(lecture.id));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setRetrying(false);
    }
  };

  const notes = lecture.notes;
  const mindMap = notes ? mindMapFor(notes.mind_map, notes.title || lecture.title || "", notes.long) : null;
  const tricks = notes?.memory_tricks || [];
  const placed = notes ? placeDiagrams(notes.long, notes.diagrams) : null;
  const stamp = (t: number | null | undefined) => <Stamp t={t} onSeek={onSeek} />;
  return (
    <div className="p-4 sm:p-8 max-w-7xl mx-auto space-y-6 lecture-print">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <Link href="/study" className="text-xs text-slate-400 hover:text-white print:hidden">
            ← All lectures
          </Link>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight break-words">
            {notes?.title || lecture.title || "Lecture"}
          </h1>
          <p className="text-xs text-slate-500">
            {lecture.sample ? "Sample lecture · " : ""}
            {lecture.language === "hinglish" ? "Hinglish" : lecture.language === "hindi" ? "Hindi" : "English"}
            {lecture.subject ? ` · ${lecture.subject}` : ""}
            {lecture.duration_seconds ? ` · ${Math.round(lecture.duration_seconds / 60)} min` : ""}
          </p>
        </div>
        {notes && (
          <button
            type="button"
            onClick={() => window.print()}
            className="print:hidden px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-100 text-sm flex items-center gap-2 w-fit"
          >
            <Download className="h-4 w-4" /> Download PDF
          </button>
        )}
      </div>

      {busy && (
        <div className="p-5 rounded-2xl bg-slate-900/60 border border-slate-800 space-y-3" data-testid="lecture-progress">
          <div className="flex items-center gap-2 text-white font-medium">
            <Loader2 className="h-5 w-5 animate-spin text-crimson-400" />
            {lecture.step || "Starting…"}
          </div>
          <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
            <div className="h-full bg-crimson-500 transition-all" style={{ width: `${Math.max(3, lecture.progress)}%` }} />
          </div>
          <p className="text-xs text-slate-500">
            {lecture.parts_done} part{lecture.parts_done === 1 ? "" : "s"} saved. A one-hour lecture takes a few minutes; you
            can leave this page and come back.
          </p>
        </div>
      )}

      {lecture.status === "failed" && lecture.error && (
        <div className="p-5 rounded-2xl bg-rose-950/30 border border-rose-800/50 space-y-3" data-testid="lecture-error">
          <p className="text-rose-200">{lecture.error.message}</p>
          {lecture.parts_done > 0 && <p className="text-xs text-slate-400">{lecture.parts_done} part(s) are saved.</p>}
          {RETRYABLE.has(lecture.error.reason) && (
            <button
              type="button"
              onClick={retry}
              disabled={retrying}
              className="px-4 py-2 rounded-lg bg-crimson-600 hover:bg-crimson-700 disabled:opacity-60 text-white text-sm flex items-center gap-2"
            >
              <RefreshCw className={`h-4 w-4 ${retrying ? "animate-spin" : ""}`} /> Try again
            </button>
          )}
          {error && <p className="text-sm text-rose-300">{error}</p>}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] gap-6 items-start">
        <div className="lg:sticky lg:top-20 space-y-3 print:hidden">
          <Player lecture={lecture} seekRef={seekRef} />
          <p className="text-[11px] text-slate-500">Click any time like 12:30 in the notes to jump the video there.</p>
        </div>

        {notes && (
          <div className="space-y-4 min-w-0">
            <div role="tablist" className="flex gap-1 overflow-x-auto border-b border-slate-800 print:hidden">
              {TABS.map(([id, label]) => (
                <button
                  key={id}
                  role="tab"
                  aria-selected={tab === id}
                  onClick={() => setTab(id)}
                  className={`px-3 py-2 text-sm whitespace-nowrap border-b-2 -mb-px ${
                    tab === id ? "border-crimson-500 text-white" : "border-transparent text-slate-400 hover:text-white"
                  }`}
                >
                  {id === "doubts" && <MessageCircleQuestion className="inline h-4 w-4 mr-1" />}
                  {label}
                </button>
              ))}
            </div>
            {notes.coverage_note && <p className="text-xs text-amber-300">{notes.coverage_note}</p>}

            {/* Every panel stays in the page (hidden on screen) so "Download PDF" prints them all. */}
            <section className={tab === "short" ? "space-y-4" : "hidden print:block space-y-4"}>
              <h2 className="hidden print:block text-xl font-bold">Short notes</h2>
              {notes.short.summary && <p className="text-slate-200 leading-relaxed">{notes.short.summary}</p>}
              {mindMap && <MindMap map={mindMap} stamp={stamp} />}
              {notes.diagrams.length > 0 && (
                <div className="space-y-5">
                  <h3 className="text-lg font-bold text-white">Flowcharts</h3>
                  {notes.diagrams.map((d, i) => (
                    <DiagramFigure key={i} d={d} onSeek={onSeek} />
                  ))}
                </div>
              )}
              <h3 className="text-lg font-bold text-white">Key points</h3>
              <ul className="space-y-2">
                {notes.short.key_points.map((k, i) => (
                  <li key={i} className="flex gap-2 items-start text-slate-200 break-inside-avoid">
                    <span className="text-crimson-400 mt-0.5">•</span>
                    <span className="flex-1">{k.text}</span>
                    <Stamp t={k.t} onSeek={onSeek} />
                  </li>
                ))}
              </ul>
              {tricks.length > 0 && (
                <div className="p-4 rounded-xl bg-amber-50 border-2 border-amber-300 text-amber-950 break-inside-avoid space-y-2">
                  <h3 className="text-sm font-bold text-amber-800 flex items-center gap-2">
                    <Lightbulb className="h-4 w-4" /> Memory tricks
                  </h3>
                  <ul className="space-y-1.5 text-sm">
                    {tricks.map((m, i) => (
                      <li key={i}>
                        <span className="font-semibold text-amber-950">{m.trick}</span>
                        {m.helps_with && <span className="text-amber-800/80"> · {m.helps_with}</span>}
                      </li>
                    ))}
                  </ul>
                  <p className="text-[11px] text-amber-800/70">Memory aids only; the facts come from the lecture.</p>
                </div>
              )}
              {notes.short.must_remember.length > 0 && (
                <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 break-inside-avoid">
                  <h3 className="text-sm font-bold text-white mb-2">Must remember</h3>
                  <dl className="space-y-1 text-sm">
                    {notes.short.must_remember.map((d, i) => (
                      <div key={i}>
                        <dt className="inline font-semibold text-crimson-300">{d.term}: </dt>
                        <dd className="inline text-slate-300">{d.meaning}</dd>
                      </div>
                    ))}
                  </dl>
                </div>
              )}
              {notes.short.formulas.map((f, i) => (
                <Formula key={i} f={f} />
              ))}
            </section>

            <section className={tab === "long" ? "space-y-6" : "hidden print:block space-y-6"}>
              <h2 className="hidden print:block text-xl font-bold">Detailed notes</h2>
              {/* The mind map and diagrams are already in the short notes, so the PDF shows them once. */}
              {mindMap && (
                <div className="print:hidden">
                  <MindMap map={mindMap} stamp={stamp} />
                </div>
              )}
              {notes.long.map((topic, i) => (
                <article key={i} className="space-y-2">
                  <h3 className="text-lg font-bold text-white flex flex-wrap items-center gap-2">
                    {topic.title} <Stamp t={topic.t} onSeek={onSeek} />
                  </h3>
                  {topic.explanation && <p className="text-slate-300 leading-relaxed">{topic.explanation}</p>}
                  {topic.points.length > 0 && (
                    <ul className="list-disc pl-5 space-y-1 text-sm text-slate-300">
                      {topic.points.map((p, j) => (
                        <li key={j}>{p}</li>
                      ))}
                    </ul>
                  )}
                  {topic.definitions.map((d, j) => (
                    <p key={j} className="text-sm">
                      <span className="font-semibold text-crimson-300">{d.term}:</span>{" "}
                      <span className="text-slate-300">{d.meaning}</span>
                    </p>
                  ))}
                  {topic.examples.map((e, j) => (
                    <p key={j} className="text-sm text-slate-400 border-l-2 border-slate-700 pl-3">
                      <span className="text-slate-500">Example: </span>
                      {e}
                    </p>
                  ))}
                  {topic.formulas.map((f, j) => (
                    <Formula key={j} f={f} />
                  ))}
                  {(placed?.byTopic.get(i) || []).map((d, j) => (
                    <div key={j} className="pt-2 print:hidden">
                      <DiagramFigure d={d} onSeek={onSeek} />
                    </div>
                  ))}
                </article>
              ))}
              {placed && placed.rest.length > 0 && (
                <div className="space-y-5 print:hidden">
                  <h3 className="text-lg font-bold text-white">More diagrams</h3>
                  {placed.rest.map((d, i) => (
                    <DiagramFigure key={i} d={d} onSeek={onSeek} />
                  ))}
                </div>
              )}
            </section>

            <section className={tab === "questions" ? "space-y-6" : "hidden print:block space-y-6"}>
              <h2 className="hidden print:block text-xl font-bold">Important questions</h2>
              <QuestionList title="2 marks" items={notes.questions.two_marks} onSeek={onSeek} />
              <QuestionList title="5 marks" items={notes.questions.five_marks} onSeek={onSeek} />
              <QuestionList title="10 marks" items={notes.questions.ten_marks} onSeek={onSeek} />
            </section>

            <section className={tab === "doubts" ? "" : "hidden"}>
              <DoubtChat lecture={lecture} onSeek={onSeek} />
            </section>
          </div>
        )}
      </div>
    </div>
  );
}
