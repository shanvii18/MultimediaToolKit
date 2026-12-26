"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Download,
  Loader2,
  Play,
  Upload,
} from "lucide-react";
import { ApiClient, ApiError, cachedConversions, describeError } from "@/services/apiClient";
import { isAccountless, useMe } from "@/services/session";
import { AccountPrompt } from "@/components/auth/AccountPrompt";
import { Asset, Conversion, ConversionParam, Job } from "@/types";
import { FormatIcon, StatusBadge, formatBytes, KindBadge } from "@/components/convert/ConvertUi";

const TERMINAL = new Set(["succeeded", "failed", "cancelled"]);
const VIDEO_EXT = [".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv", ".wmv", ".m4v"];

function extOf(name: string): string {
  const i = name.lastIndexOf(".");
  return i >= 0 ? name.slice(i).toLowerCase() : "";
}

function initialValues(conversion: Conversion): Record<string, any> {
  const values: Record<string, any> = {};
  conversion.params.forEach((p) => {
    values[p.name] = p.default ?? (p.type === "boolean" ? false : "");
  });
  return values;
}

const runnable = (status: string) => status === "available" || status === "temporarily_unavailable";

/**
 * Fast on-server modes first (and selected by default): they finish in seconds and never depend on an AI
 * provider's quota. Hosted-AI modes follow, except for Text -> Image, where an AI picture is what people
 * come for. Modes that cannot run right now go last.
 */
function sortModes(found: Conversion): Conversion {
  const aiFirst = found.id === "text_to_image";
  const kindRank = (kind: string) =>
    kind === "ai_provider" ? (aiFirst ? 0 : 2) : kind === "ai_local" ? 1 : aiFirst ? 2 : 0;
  const rank = (m: Conversion["modes"][number]) =>
    (m.status === "available" ? 0 : runnable(m.status) ? 5 : m.status === "coming_soon" ? 20 : 10) +
    kindRank(m.kind);
  return { ...found, modes: [...found.modes].sort((x, y) => rank(x) - rank(y)) };
}

export default function ConversionWorkspacePage() {
  const params = useParams<{ id: string }>();
  const conversionId = params?.id;

  const [conversion, setConversion] = useState<Conversion | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [modeId, setModeId] = useState<string>("");
  const [values, setValues] = useState<Record<string, any>>({});
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [finishedAt, setFinishedAt] = useState<number | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const me = useMe();
  const accountless = isAccountless(me);
  // Sign-up offered in place (D59): the message, and what to do once they have an account.
  const [accountPrompt, setAccountPrompt] = useState<string | null>(null);

  // Show the form at once from the saved catalogue (no wait on a sleeping server), then swap in the live
  // engine status. The user's chosen mode and typed values survive the swap.
  useEffect(() => {
    if (!conversionId) return;
    let cancelled = false;
    const apply = (all: Conversion[], isLive: boolean) => {
      if (cancelled) return;
      const found = all.find((c) => c.id === conversionId);
      if (!found) {
        if (isLive) setLoadError(`Unknown conversion "${conversionId}".`);
        return;
      }
      const sorted = sortModes(found);
      setConversion(sorted);
      setLoadError(null);
      setValues((current) => ({ ...initialValues(sorted), ...current }));
      setModeId((current) => {
        const still = sorted.modes.find((m) => m.id === current);
        if (still && (!isLive || runnable(still.status))) return current;
        return (sorted.modes.find((m) => runnable(m.status)) || sorted.modes[0])?.id || "";
      });
    };
    apply(cachedConversions(), false);
    ApiClient.listConversions()
      .then((all) => apply(all, true))
      .catch((e) => {
        if (!cancelled) setLoadError((current) => current ?? describeError(e));
      });
    return () => {
      cancelled = true;
    };
  }, [conversionId]);

  // Local preview (video scrubbing for frame picking, image preview)
  useEffect(() => {
    if (!file) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  // Stop the elapsed-time clock when the job finishes
  useEffect(() => {
    if (job && TERMINAL.has(job.status)) setFinishedAt((t) => t ?? Date.now());
  }, [job]);

  // Poll the running job
  useEffect(() => {
    if (!job || TERMINAL.has(job.status)) return;
    const timer = setInterval(async () => {
      try {
        setJob(await ApiClient.getJob(job.id));
      } catch (e: any) {
        setError(describeError(e));
      }
    }, 800); // jobs start instantly server-side; poll often so results appear without delay
    return () => clearInterval(timer);
  }, [job]);

  const mode = conversion?.modes.find((m) => m.id === modeId);
  const visibleParams = useMemo(
    () => (conversion?.params || []).filter((p) => !p.modes || p.modes.includes(modeId)),
    [conversion, modeId]
  );
  const textParam = visibleParams.find((p) => p.name === "text");
  const otherParams = visibleParams.filter((p) => p.name !== "text");
  const needsFile = conversion?.input_kind === "file";
  const allowsFile = conversion?.input_kind !== "text";
  const isVideoFile = file ? VIDEO_EXT.includes(extOf(file.name)) : false;
  const isImageFile = file ? file.type.startsWith("image/") : false;
  const running = submitting || (job !== null && !TERMINAL.has(job.status));

  const setValue = (name: string, value: any) => setValues((v) => ({ ...v, [name]: value }));

  const handleFile = (f: File | null) => {
    setError(null);
    if (f && conversion && conversion.accepted_extensions.length > 0) {
      const ext = extOf(f.name);
      if (!conversion.accepted_extensions.includes(ext)) {
        setError(`This conversion accepts ${conversion.accepted_extensions.join(", ")} files.`);
        setFile(null);
        return;
      }
    }
    setFile(f);
  };

  useEffect(() => {
    if (!conversion || !accountless) return;
    const current = conversion.modes.find((m) => m.id === modeId);
    if (current && current.kind === "ai_provider") {
      const fast = conversion.modes.find((m) => m.kind !== "ai_provider" && runnable(m.status));
      if (fast) setModeId(fast.id);
    }
  }, [conversion, accountless, modeId]);

  const isVideoTool = !!conversion && (conversion.source === "video" || conversion.target === "video");
  const needsAccountFor = (m?: { kind: string } | null) => accountless && (isVideoTool || m?.kind === "ai_provider");

  const submit = async (fresh = false) => {
    if (!conversion || !mode) return;
    if (needsAccountFor(mode)) {
      setAccountPrompt(
        isVideoTool ? "Video tools need a free account." : "AI modes need a free account. Fast modes work without one.",
      );
      return;
    }
    setError(null);
    setJob(null);
    setFinishedAt(null);
    if (needsFile && !file) {
      setError("Choose an input file first.");
      return;
    }
    setSubmitting(true);
    setStartedAt(Date.now());
    try {
      await ApiClient.ensureSession(); // no account yet: a private guest session with a few free conversions
      const inputIds: string[] = [];
      if (file && allowsFile) {
        const asset = await ApiClient.uploadMedia(file);
        inputIds.push(asset.id);
      }
      const payload: Record<string, any> = { mode: mode.id };
      visibleParams.forEach((p) => {
        if (p.name === "text" && file) return; // the uploaded file wins over the text box
        payload[p.name] = values[p.name];
      });
      setJob(await ApiClient.createJob(conversion.id, inputIds, payload, undefined, { fresh }));
      if (accountless) window.dispatchEvent(new CustomEvent("mtk:signed-in")); // refresh "N free left"
    } catch (e: any) {
      if (e instanceof ApiError && e.needsAccount) {
        setStartedAt(null);
        setAccountPrompt(e.message);
      } else setError(describeError(e));
    } finally {
      setSubmitting(false);
    }
  };

  if (loadError && !conversion) {
    return (
      <div className="p-4 sm:p-8 max-w-7xl mx-auto space-y-4">
        <Link href="/convert" className="text-xs text-slate-400 hover:text-white inline-flex items-center gap-1">
          <ArrowLeft className="h-3.5 w-3.5" /> All conversions
        </Link>
        <div className="p-4 rounded-xl bg-rose-950/40 border border-rose-800/60 text-rose-300 text-sm">{loadError}</div>
      </div>
    );
  }

  if (!conversion) {
    return (
      <div className="p-4 sm:p-8 max-w-7xl mx-auto flex items-center gap-2 text-slate-400 text-sm">
        <Loader2 className="h-4 w-4 animate-spin" /> Loading…
      </div>
    );
  }

  return (
    <div className="p-4 sm:p-8 max-w-7xl mx-auto space-y-6">
      <Link href="/convert" className="text-xs text-slate-400 hover:text-white inline-flex items-center gap-1">
        <ArrowLeft className="h-3.5 w-3.5" /> All conversions
      </Link>

      <div className="space-y-2">
        <h1 className="text-2xl font-bold text-white flex items-center gap-3">
          <FormatIcon format={conversion.source} className="h-6 w-6 text-slate-400" />
          <ArrowRight className="h-5 w-5 text-slate-500" />
          <FormatIcon format={conversion.target} className="h-6 w-6 text-crimson-400" />
          <span>{conversion.title}</span>
        </h1>
        <p className="text-sm text-slate-400">{conversion.description}</p>
      </div>

      {accountless && isVideoTool && (
        <div className="p-4 border border-crimson-500/40 bg-crimson-500/5 text-sm text-slate-200 flex flex-wrap items-center gap-3">
          <span className="flex-1">Video tools need a free account. Everything else works without one.</span>
          <button
            type="button"
            onClick={() => setAccountPrompt("Video tools need a free account.")}
            className="px-4 py-2 bg-crimson-600 hover:bg-crimson-700 text-white text-xs font-semibold uppercase tracking-wider"
          >
            Sign up free
          </button>
        </div>
      )}

      {conversion.status === "coming_soon" && (
        <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 text-slate-300 text-sm">
          This conversion is coming soon. It is not implemented yet, so it cannot be run.
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 items-start">
        {/* ---------------- Input form ---------------- */}
        <div className="p-6 rounded-2xl bg-slate-900/60 border border-slate-800 space-y-5">
          {/* Modes */}
          {conversion.modes.length > 1 && (
            <div className="space-y-2">
              <label className="text-xs font-semibold text-slate-300 uppercase tracking-wider">Mode</label>
              <div className="grid grid-cols-1 gap-2">
                {conversion.modes.map((m) => {
                  const selectable = m.status === "available" || m.status === "temporarily_unavailable";
                  return (
                    <button
                      key={m.id}
                      type="button"
                      disabled={!selectable || running}
                      onClick={() => setModeId(m.id)}
                      className={`text-left p-3 rounded-xl border transition-colors ${
                        modeId === m.id
                          ? "border-crimson-500 bg-crimson-500/10"
                          : "border-slate-800 bg-slate-950 hover:border-slate-700"
                      } ${!selectable ? "opacity-60 cursor-not-allowed" : ""}`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-medium text-white">{m.label}</span>
                        <span className="flex items-center gap-1.5">
                          <KindBadge kind={m.kind} />
                          {needsAccountFor(m) && !isVideoTool ? (
                            <span className="text-[10px] font-mono px-1.5 py-0.5 border border-crimson-500/40 text-crimson-300">
                              Sign up to use
                            </span>
                          ) : (
                            <StatusBadge status={m.status} reason={m.reason} />
                          )}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-400 mt-1">{m.description}</p>
                      {m.status !== "available" && m.status !== "coming_soon" && m.reason && (
                        <p className="text-[11px] text-amber-300 mt-1">
                          {m.status === "needs_config"
                            ? "Not configured on this server yet: the site owner must add an AI provider key."
                            : m.reason}
                        </p>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
          {conversion.modes.length === 1 && mode && mode.status !== "available" && mode.status !== "coming_soon" && (
            <div className="p-3 rounded-xl bg-amber-950/30 border border-amber-800/50 text-amber-300 text-xs">
              {mode.reason}
            </div>
          )}

          {/* Text input */}
          {textParam && (
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-300 uppercase tracking-wider">{textParam.label}</label>
              <textarea
                rows={6}
                value={values.text || ""}
                maxLength={textParam.max_length || undefined}
                disabled={!!file || running}
                onChange={(e) => setValue("text", e.target.value)}
                placeholder="Type or paste text…"
                className="w-full p-3.5 bg-slate-950 border border-slate-800 rounded-xl text-sm text-white placeholder-slate-500 focus:outline-none focus:border-crimson-500 disabled:opacity-50"
              />
              <p className="text-[11px] text-slate-500">
                {(values.text || "").length}/{textParam.max_length} characters. {textParam.help}
              </p>
            </div>
          )}

          {/* File input */}
          {allowsFile && conversion.accepted_extensions.length > 0 && (
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
                {conversion.input_kind === "file_or_text" ? "Or upload a file" : "Input file"}
              </label>
              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  if (!running) setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragging(false);
                  if (!running) handleFile(e.dataTransfer.files?.[0] || null);
                }}
                className={`flex flex-col sm:flex-row items-center gap-3 p-6 rounded-xl border-2 border-dashed cursor-pointer transition-colors ${
                  dragging ? "border-crimson-500 bg-crimson-500/10" : "border-slate-700 bg-slate-950 hover:border-crimson-500/60"
                }`}
              >
                <Upload className="h-6 w-6 text-crimson-400 shrink-0" />
                <span className="text-sm text-slate-300 truncate text-center sm:text-left">
                  {file ? (
                    `${file.name} (${formatBytes(file.size)})`
                  ) : (
                    <>
                      <span className="font-medium text-white">Drop a file here</span> or click to browse
                      <span className="block text-[11px] text-slate-500 mt-0.5">{conversion.accepted_extensions.join(", ")}</span>
                    </>
                  )}
                </span>
                <input
                  type="file"
                  className="hidden"
                  disabled={running}
                  accept={conversion.accepted_extensions.join(",")}
                  onChange={(e) => handleFile(e.target.files?.[0] || null)}
                />
              </label>
              {file && conversion.input_kind === "file_or_text" && (
                <button type="button" className="text-[11px] text-slate-400 hover:text-white" onClick={() => setFile(null)}>
                  Remove file and use the text box
                </button>
              )}
            </div>
          )}

          {/* Local previews */}
          {previewUrl && isVideoFile && (
            <div className="space-y-2">
              <video ref={videoRef} src={previewUrl} controls className="w-full rounded-xl bg-black max-h-72" />
              {(() => {
                // Frame picker: fills "timestamp" (Video→Image) or "start" (Video→Animation).
                const target = visibleParams.find((p) => p.name === "timestamp" || p.name === "start")?.name;
                if (!target) return null;
                return (
                  <button
                    type="button"
                    onClick={() => setValue(target, Number((videoRef.current?.currentTime || 0).toFixed(2)))}
                    className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-white"
                  >
                    Use current position as {target === "start" ? "start" : "frame"} (
                    {Number(values[target] || 0).toFixed(2)}s selected)
                  </button>
                );
              })()}
            </div>
          )}
          {previewUrl && isImageFile && (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={previewUrl} alt="Input preview" className="w-full rounded-xl max-h-72 object-contain bg-slate-950" />
          )}

          {/* Parameters */}
          {otherParams.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {otherParams.map((p) => (
                <ParamField key={p.name} param={p} value={values[p.name]} disabled={running} onChange={(v) => setValue(p.name, v)} />
              ))}
            </div>
          )}

          {error && (
            <div className="p-3 rounded-xl bg-rose-950/40 border border-rose-800/60 text-rose-300 text-sm flex items-start gap-2">
              <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <button
            type="button"
            onClick={() => submit()}
            disabled={running || !mode || !(mode.status === "available" || mode.status === "temporarily_unavailable")}
            className="w-full px-6 py-3 rounded-xl bg-crimson-600 hover:bg-crimson-700 disabled:opacity-50 disabled:cursor-not-allowed text-white font-medium text-sm inline-flex items-center justify-center gap-2 shadow-lg shadow-crimson-500/25"
          >
            {running ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
            <span>{running ? "Processing…" : `Run ${conversion.title}`}</span>
          </button>
          {accountless && !isVideoTool && (
            <p className="text-[11px] text-slate-500 text-center" data-testid="guest-note">
              {me?.role === "guest"
                ? `${Math.max(0, (me.guest?.limit ?? 3) - (me.guest?.used ?? 0))} of ${me.guest?.limit ?? 3} free conversions left without an account.`
                : "No account needed: 3 free conversions. Files are private and deleted after 24 hours."}
            </p>
          )}
        </div>

        {/* ---------------- Job progress & outputs ---------------- */}
        <div className="p-6 rounded-2xl bg-slate-900/60 border border-slate-800 space-y-4 min-h-[16rem]">
          <h3 className="text-base font-bold text-white">Result</h3>
          {!job && <p className="text-sm text-slate-500">Run the conversion to see real output files here.</p>}

          {job && (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span className="font-mono">{job.status}</span>
                <span>{job.progress}%</span>
              </div>
              <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
                <div
                  className={`h-full transition-all ${job.status === "failed" ? "bg-rose-500" : "bg-crimson-500"}`}
                  style={{ width: `${job.status === "failed" ? 100 : job.progress}%` }}
                />
              </div>
              {job.status === "queued" && (job.jobs_ahead ?? 0) > 0 ? (
                <p className="text-xs text-amber-300">
                  Waiting in line: {job.jobs_ahead} conversion{job.jobs_ahead === 1 ? "" : "s"} ahead of yours on
                  this free server. It starts automatically.
                </p>
              ) : (
                job.progress_message && <p className="text-xs text-slate-400">{job.progress_message}</p>
              )}
              {startedAt !== null && (
                <p className="text-[11px] text-slate-500" data-testid="elapsed">
                  {TERMINAL.has(job.status) && finishedAt !== null
                    ? `Took ${((finishedAt - startedAt) / 1000).toFixed(1)} s`
                    : `${Math.round((Date.now() - startedAt) / 1000)} s elapsed`}
                </p>
              )}
            </div>
          )}

          {job?.status === "failed" && (
            <div className="p-3 rounded-xl bg-rose-950/40 border border-rose-800/60 text-rose-300 text-sm">
              <p className="font-medium">Conversion failed{job.error_code ? ` (${job.error_code})` : ""}</p>
              <p className="text-xs mt-1">{job.error_message}</p>
            </div>
          )}

          {job?.status === "succeeded" && (
            <div className="space-y-4">
              <p className="text-sm text-emerald-300 flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4" /> Done. {job.outputs?.length || 0} file(s) produced.
              </p>
              {job.cached_from && (
                <p className="text-xs text-slate-400">
                  Same file and options as an earlier run, so its result was reused instantly.{" "}
                  <button type="button" onClick={() => submit(true)} className="underline hover:text-white">
                    Run again
                  </button>
                </p>
              )}
              {(job.outputs || []).map((o) => o.asset && <OutputCard key={o.id} asset={o.asset} outputType={o.output_type} />)}
            </div>
          )}
        </div>
      </div>
      {accountPrompt && (
        <AccountPrompt
          message={accountPrompt}
          onClose={() => setAccountPrompt(null)}
          onDone={() => {
            setAccountPrompt(null);
            setError(null);
          }}
        />
      )}
    </div>
  );
}

function ParamField({
  param,
  value,
  disabled,
  onChange,
}: {
  param: ConversionParam;
  value: any;
  disabled: boolean;
  onChange: (v: any) => void;
}) {
  const base =
    "w-full p-2.5 bg-slate-950 border border-slate-800 rounded-xl text-sm text-white focus:outline-none focus:border-crimson-500 disabled:opacity-50";
  return (
    <div className="space-y-1.5">
      <label className="text-xs font-semibold text-slate-300">{param.label}</label>
      {param.type === "select" && (
        <select className={base} value={value ?? ""} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
          {(param.choices || []).map((c) => (
            <option key={c.value} value={c.value}>
              {c.label}
            </option>
          ))}
        </select>
      )}
      {param.type === "number" && (
        <input
          type="number"
          className={base}
          value={value ?? ""}
          min={param.min ?? undefined}
          max={param.max ?? undefined}
          step={param.step ?? "any"}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))}
        />
      )}
      {param.type === "boolean" && (
        <label className="flex items-center gap-2 text-sm text-slate-300 p-2.5">
          <input type="checkbox" checked={!!value} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
          <span>Enabled</span>
        </label>
      )}
      {(param.type === "text" || param.type === "textarea") && (
        <input className={base} value={value ?? ""} disabled={disabled} onChange={(e) => onChange(e.target.value)} />
      )}
      {param.help && <p className="text-[11px] text-slate-500">{param.help}</p>}
    </div>
  );
}

function OutputCard({ asset, outputType }: { asset: Asset; outputType: string }) {
  const url = ApiClient.getDownloadUrl(asset);
  const preview: string | undefined = asset.metadata_json?.preview_text;
  return (
    <div className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm text-white truncate">{asset.filename}</p>
          <p className="text-[11px] text-slate-500 font-mono">
            {outputType} · {formatBytes(asset.size)}
          </p>
        </div>
        <a
          href={url}
          className="px-3 py-1.5 rounded-lg bg-crimson-500 hover:bg-crimson-600 text-white text-xs font-medium inline-flex items-center gap-1.5 shrink-0"
        >
          <Download className="h-3.5 w-3.5" /> Download
        </a>
      </div>
      {asset.media_type.startsWith("audio/") && <audio controls src={url} className="w-full h-10" />}
      {asset.media_type.startsWith("image/") && asset.media_type !== "image/svg+xml" && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={url} alt={asset.filename} className="w-full rounded-lg max-h-80 object-contain bg-black" />
      )}
      {preview && (
        <pre className="max-h-64 overflow-auto whitespace-pre-wrap text-xs text-slate-300 bg-slate-900 p-3 rounded-lg">
          {preview}
        </pre>
      )}
    </div>
  );
}
