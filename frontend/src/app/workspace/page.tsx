"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { AlertCircle, ArrowRight, Camera, Download, Loader2, Mic, Wand2 } from "lucide-react";
import { ApiClient, ApiError, describeError } from "@/services/apiClient";
import { AccountPrompt } from "@/components/auth/AccountPrompt";
import { Job } from "@/types";

const STYLES = [
  "Cinematic Sci-Fi",
  "Documentary Realism",
  "Anime Cyberpunk",
  "Commercial 3D",
  "Moody Film Noir",
  "Epic Fantasy",
];

const SAMPLE_IDEA =
  "A 30-second ad for a college fest: students rushing in, stage lights, a dance performance, the crowd cheering, the logo at the end.";

/** Studio: plan a video scene by scene from a one-line idea (the storyboard engine). */
export default function StudioPage() {
  const [idea, setIdea] = useState("");
  const [style, setStyle] = useState(STYLES[0]);
  const [duration, setDuration] = useState(30);
  const [submitting, setSubmitting] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [accountPrompt, setAccountPrompt] = useState<string | null>(null);

  useEffect(() => {
    if (!job || job.status === "succeeded" || job.status === "failed") return;
    const timer = setInterval(async () => {
      try {
        setJob(await ApiClient.getJob(job.id));
      } catch (_) {
        // a missed poll is retried on the next tick
      }
    }, 1500);
    return () => clearInterval(timer);
  }, [job]);

  const makePlan = async () => {
    const text = idea.trim();
    if (text.split(/\s+/).length < 3 || text.length < 12) {
      setError("Describe your idea in a few more words (at least 3 words).");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await ApiClient.ensureSession(); // works without an account (guest)
      setJob(await ApiClient.createJob("idea_to_storyboard", [], { concept: text, style, duration: Number(duration) }));
      window.dispatchEvent(new CustomEvent("mtk:signed-in")); // refresh the "free left" counter
    } catch (e) {
      if (e instanceof ApiError && e.needsAccount) setAccountPrompt(e.message);
      else setError(describeError(e));
    } finally {
      setSubmitting(false);
    }
  };

  const plan = job?.outputs?.[0]?.asset?.metadata_json?.storyboard_data;
  const busy = submitting || job?.status === "queued" || job?.status === "running";

  return (
    <div className="p-4 sm:p-8 max-w-6xl mx-auto space-y-8">
      <div className="space-y-2">
        <h1 className="text-3xl font-extrabold text-white tracking-tight">Studio: plan a video</h1>
        <p className="text-sm text-slate-400 max-w-2xl">
          Write your idea in one or two sentences. You get a scene-by-scene plan: what to film, what to say and which
          sounds to use. Handy for ads, reels and class projects.
        </p>
      </div>

      {error && (
        <div className="p-4 bg-rose-950/40 border border-rose-800/60 text-rose-300 text-sm flex items-center gap-3">
          <AlertCircle className="h-5 w-5 text-rose-400 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 items-start">
        <div className="p-6 bg-slate-900/60 border border-slate-800 space-y-5">
          <div className="flex items-center justify-between gap-3">
            <label htmlFor="idea" className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
              Your idea
            </label>
            <button
              type="button"
              onClick={() => setIdea(SAMPLE_IDEA)}
              className="px-3 py-1.5 border border-crimson-500/60 text-crimson-300 hover:bg-crimson-500 hover:text-black text-xs font-semibold uppercase tracking-wider"
            >
              Try with a sample
            </button>
          </div>
          <textarea
            id="idea"
            rows={5}
            value={idea}
            onChange={(e) => setIdea(e.target.value)}
            placeholder="e.g. A short video about our college library: early morning, students studying, a quiet ending."
            className="w-full p-3.5 bg-slate-950 border border-slate-800 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-crimson-500"
          />
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <label htmlFor="style" className="text-xs font-semibold text-slate-300">
                Look and feel
              </label>
              <select
                id="style"
                value={style}
                onChange={(e) => setStyle(e.target.value)}
                className="w-full p-2.5 bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-crimson-500"
              >
                {STYLES.map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </div>
            <div className="space-y-1.5">
              <label htmlFor="duration" className="text-xs font-semibold text-slate-300">
                Length (seconds)
              </label>
              <input
                id="duration"
                type="number"
                min={15}
                max={180}
                step={5}
                value={duration}
                onChange={(e) => setDuration(Number(e.target.value))}
                className="w-full p-2.5 bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-crimson-500"
              />
            </div>
          </div>
          <button
            onClick={makePlan}
            disabled={busy}
            className="w-full py-3 bg-crimson-600 hover:bg-crimson-700 disabled:opacity-50 text-white font-medium text-sm flex items-center justify-center gap-2"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}
            <span>{busy ? "Planning your scenes…" : "Make my plan"}</span>
          </button>
          <p className="text-xs text-slate-500">
            Want the sound from a video instead?{" "}
            <Link href="/convert/video_to_audio" className="text-crimson-300 hover:text-white underline">
              Use Video to MP3
            </Link>
            .
          </p>
        </div>

        <div className="p-6 bg-slate-900/60 border border-slate-800 space-y-4">
          <h2 className="text-base font-bold text-white">Your plan</h2>
          {!job && (
            <p className="py-16 text-center text-sm text-slate-500 border border-dashed border-slate-800">
              Your scenes will appear here.
            </p>
          )}
          {job && (job.status === "queued" || job.status === "running") && (
            <div className="py-16 text-center space-y-3">
              <Loader2 className="h-8 w-8 text-crimson-400 animate-spin mx-auto" />
              <p className="text-sm text-slate-300">Planning your scenes…</p>
            </div>
          )}
          {job?.status === "failed" && (
            <p className="p-4 bg-rose-950/40 border border-rose-800/60 text-sm text-rose-300">
              {job.error_message || "Something went wrong. Please try again."}
            </p>
          )}
          {job?.status === "succeeded" && (
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-3 p-3 bg-slate-950 border border-slate-800">
                <span className="text-sm text-emerald-300">
                  {plan?.scene_count || 0} scenes · {plan?.actual_total_duration ?? duration} s
                </span>
                {job.outputs?.[0]?.asset && (
                  <a
                    href={ApiClient.getDownloadUrl(job.outputs[0].asset)}
                    download
                    className="px-3 py-1.5 bg-crimson-500 hover:bg-crimson-600 text-white text-xs font-medium flex items-center gap-1.5"
                  >
                    <Download className="h-3.5 w-3.5" /> Download plan
                  </a>
                )}
              </div>
              <div className="space-y-3 max-h-[460px] overflow-y-auto pr-1">
                {plan?.scenes?.map((scene: any, i: number) => (
                  <div key={i} className="p-4 bg-slate-950/80 border border-slate-800/80 space-y-2 text-sm">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-crimson-400">{scene.title}</span>
                      <span className="font-mono text-xs text-slate-400">{scene.duration_seconds} s</span>
                    </div>
                    <p className="text-slate-300 flex gap-2">
                      <Camera className="h-4 w-4 text-crimson-400 shrink-0 mt-0.5" />
                      {scene.visual_action}
                    </p>
                    <p className="text-slate-300 flex gap-2">
                      <Mic className="h-4 w-4 text-crimson-400 shrink-0 mt-0.5" />
                      {scene.voiceover_script}
                    </p>
                  </div>
                ))}
              </div>
              <Link href="/convert/text_to_video" className="inline-flex items-center gap-1.5 text-sm text-crimson-300 hover:text-white">
                Turn a script into a video <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          )}
        </div>
      </div>
      {accountPrompt && (
        <AccountPrompt message={accountPrompt} onClose={() => setAccountPrompt(null)} onDone={() => setAccountPrompt(null)} />
      )}
    </div>
  );
}
