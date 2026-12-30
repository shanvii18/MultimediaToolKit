"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { BookOpen, Loader2, Sparkles, Upload } from "lucide-react";
import { ApiClient, describeError, type LectureData, type StudyStatus, type StudyUsage } from "@/services/apiClient";
import { useMe, isAccountless } from "@/services/session";
import { AccountPrompt } from "@/components/auth/AccountPrompt";
import { formatBytes } from "@/components/convert/ConvertUi";

const LANGUAGES: [string, string][] = [
  ["hinglish", "Hinglish (Roman script)"],
  ["english", "English"],
  ["hindi", "Hindi"],
];
const MEDIA_EXT = [".mp3", ".wav", ".m4a", ".ogg", ".flac", ".mp4", ".mov", ".webm", ".mkv"];
const MAX_UPLOAD = 100 * 1024 * 1024; // the general upload limit of the site

export default function StudyPage() {
  const router = useRouter();
  const me = useMe();
  const [url, setUrl] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [language, setLanguage] = useState("hinglish");
  const [subject, setSubject] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<StudyStatus | null>(null);
  const [usage, setUsage] = useState<StudyUsage | null>(null);
  const [lectures, setLectures] = useState<LectureData[]>([]);
  const [prompt, setPrompt] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    ApiClient.studyStatus().then(setStatus).catch(() => undefined);
  }, []);
  useEffect(() => {
    if (isAccountless(me)) return;
    ApiClient.listLectures().then(setLectures).catch(() => undefined);
    ApiClient.studyUsage().then(setUsage).catch(() => undefined);
  }, [me]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || (!url.trim() && !file)) return;
    // Right after a page load the account may still be loading: ask once instead of showing "sign up".
    let who = me;
    if (!who && ApiClient.isSignedIn()) who = await ApiClient.getMe(true).catch(() => null);
    if (isAccountless(who)) {
      setPrompt("Lecture notes use Google's Gemini AI, so they need a free account. Your link stays here.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      let lecture: LectureData;
      if (file) {
        const asset = await ApiClient.uploadMedia(file);
        lecture = await ApiClient.createLecture({ asset_id: asset.id, language, subject: subject || undefined });
      } else {
        lecture = await ApiClient.createLecture({ url: url.trim(), language, subject: subject || undefined });
      }
      router.push(`/study/${lecture.id}`);
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  };

  const pickFile = (f: File | null) => {
    setError(null);
    if (f && f.size > MAX_UPLOAD) {
      setError(`This file is ${formatBytes(f.size)}. Recordings can be up to ${formatBytes(MAX_UPLOAD)}.`);
      return;
    }
    setFile(f);
    if (f) setUrl("");
  };

  return (
    <div className="p-4 sm:p-8 max-w-3xl mx-auto space-y-8">
      <div className="space-y-2 text-center">
        <h1 className="text-3xl sm:text-4xl font-extrabold text-white tracking-tight flex items-center justify-center gap-3">
          <BookOpen className="h-8 w-8 text-crimson-400" /> Lecture to Notes
        </h1>
        <p className="text-slate-400">
          Paste a YouTube lecture. Get revision notes, full notes, diagrams and exam questions, with every point linked
          to its moment in the video.
        </p>
      </div>

      {status && !status.enabled && (
        <p className="p-3 rounded-xl bg-amber-950/30 border border-amber-800/50 text-amber-300 text-sm">
          Lecture notes aren&apos;t switched on on this server yet.
        </p>
      )}

      <form onSubmit={submit} className="space-y-3">
        <input
          type="url"
          inputMode="url"
          value={url}
          onChange={(e) => {
            setUrl(e.target.value);
            if (e.target.value) setFile(null);
          }}
          placeholder="https://www.youtube.com/watch?v=…"
          aria-label="YouTube lecture link"
          className="w-full px-4 py-4 rounded-xl bg-slate-950 border border-slate-700 text-base text-slate-100 focus:outline-none focus:border-crimson-500"
        />
        <button
          type="submit"
          disabled={busy || (!url.trim() && !file) || status?.enabled === false}
          className="w-full py-4 rounded-xl bg-crimson-600 hover:bg-crimson-700 disabled:opacity-50 text-white font-semibold text-base flex items-center justify-center gap-2"
        >
          {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : <Sparkles className="h-5 w-5" />}
          Make my notes
        </button>
        {error && <p className="text-sm text-rose-300">{error}</p>}

        <details className="text-sm text-slate-400">
          <summary className="cursor-pointer select-none">More options (language, subject, upload a recording)</summary>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <label className="space-y-1">
              <span className="block text-xs text-slate-400">Notes language</span>
              <select
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              >
                {LANGUAGES.map(([id, label]) => (
                  <option key={id} value={id}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="block text-xs text-slate-400">Subject (optional)</span>
              <input
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                maxLength={120}
                placeholder="e.g. Data Structures"
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              />
            </label>
            <div className="sm:col-span-2 space-y-1">
              <span className="block text-xs text-slate-400">Or upload a recording (audio or video, up to 60 min)</span>
              <button
                type="button"
                onClick={() => fileInput.current?.click()}
                className="w-full px-3 py-3 rounded-lg border-2 border-dashed border-slate-700 hover:border-crimson-500/60 text-slate-300 flex items-center justify-center gap-2"
              >
                <Upload className="h-4 w-4" />
                {file ? `${file.name} (${formatBytes(file.size)})` : `Choose a file · max ${formatBytes(MAX_UPLOAD)}`}
              </button>
              <input
                ref={fileInput}
                type="file"
                className="hidden"
                accept={MEDIA_EXT.join(",")}
                onChange={(e) => pickFile(e.target.files?.[0] || null)}
              />
            </div>
          </div>
        </details>
      </form>

      <div className="text-center space-y-2">
        {status?.sample_id && (
          <Link href="/study/sample" className="inline-block text-crimson-400 hover:text-crimson-300 underline text-sm">
            See a sample lecture (no account needed)
          </Link>
        )}
        <p className="text-xs text-slate-500">
          Public YouTube videos up to {status?.max_minutes ?? 60} minutes. The lecture is sent to Google&apos;s Gemini API to
          make the notes. Your notes and uploads are private to your account.
        </p>
        {usage && (
          <p className="text-xs text-slate-500" data-testid="study-usage">
            Today: {usage.video_minutes_used} of {usage.video_minutes_limit} minutes of new lectures used · {usage.doubts_used}{" "}
            of {usage.doubts_limit} doubts · resets at {usage.resets_at_ist} IST
          </p>
        )}
      </div>

      {lectures.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-lg font-bold text-white">Your lectures</h2>
          <ul className="space-y-2">
            {lectures.map((l) => (
              <li key={l.id}>
                <Link
                  href={`/study/${l.id}`}
                  className="flex items-center justify-between gap-3 p-3 rounded-xl bg-slate-900/60 border border-slate-800 hover:border-slate-700"
                >
                  <span className="text-sm text-slate-200 truncate">{l.title || "Lecture"}</span>
                  <span
                    className={`text-[11px] font-mono shrink-0 ${
                      l.status === "succeeded" ? "text-emerald-400" : l.status === "failed" ? "text-rose-400" : "text-amber-400"
                    }`}
                  >
                    {l.status === "succeeded" ? "ready" : l.status === "failed" ? "stopped" : "working…"}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      {prompt && <AccountPrompt message={prompt} onClose={() => setPrompt(null)} onDone={() => setPrompt(null)} />}
    </div>
  );
}
