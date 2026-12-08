"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { AlertCircle, CheckCircle2, KeyRound, Loader2 } from "lucide-react";
import { ApiClient, describeError } from "@/services/apiClient";

/** Landing page of the emailed reset link (/reset-password?token=...). */
export default function ResetPasswordPage() {
  // undefined = not read yet (first render), null = no token in the link
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    try {
      const t = new URLSearchParams(window.location.search).get("token");
      setToken(t);
      // Keep the single-use token out of the history and of any later Referer header.
      if (t) window.history.replaceState(null, "", "/reset-password");
    } catch (_) {
      setToken(null);
    }
  }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (password !== confirm) {
      setError("The two passwords do not match.");
      return;
    }
    if (!token) return;
    setBusy(true);
    try {
      await ApiClient.resetPassword(token, password);
      setDone(true);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  };

  const input =
    "w-full p-3 bg-slate-950 border border-slate-800 rounded-xl text-sm text-white placeholder-slate-500 focus:outline-none focus:border-orange-500";

  return (
    <div className="p-4 sm:p-8 max-w-md mx-auto space-y-6 pt-16">
      <div className="text-center space-y-2">
        <h1 className="text-2xl font-bold text-white">Choose a new password</h1>
        <p className="text-sm text-slate-400">For your security, every device will be signed out.</p>
      </div>

      {done ? (
        <div className="p-4 rounded-xl bg-emerald-950/40 border border-emerald-800/60 text-emerald-300 text-sm space-y-2">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" /> Your password was changed.
          </div>
          <Link href="/login" className="underline font-medium">
            Sign in with the new password
          </Link>
        </div>
      ) : token === undefined ? null : token === null ? (
        <div className="p-4 rounded-xl bg-rose-950/40 border border-rose-800/60 text-rose-300 text-sm">
          This page needs the link from the reset email.{" "}
          <Link href="/forgot-password" className="underline font-medium">
            Request a new link
          </Link>
        </div>
      ) : (
        <form onSubmit={submit} className="p-6 rounded-2xl bg-slate-900/60 border border-slate-800 space-y-4">
          <input
            type="password"
            autoComplete="new-password"
            aria-label="New password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="New password (at least 8 characters)"
            className={input}
          />
          <input
            type="password"
            autoComplete="new-password"
            aria-label="Repeat new password"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            placeholder="Repeat the new password"
            className={input}
          />
          {error && (
            <div className="p-3 rounded-xl bg-rose-950/40 border border-rose-800/60 text-rose-300 text-sm flex items-start gap-2">
              <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}
          <button
            type="submit"
            disabled={busy}
            className="w-full px-6 py-3 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 hover:from-orange-600 hover:to-amber-600 disabled:opacity-50 text-white font-medium text-sm inline-flex items-center justify-center gap-2"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <KeyRound className="h-4 w-4" />}
            <span>{busy ? "Saving…" : "Set new password"}</span>
          </button>
        </form>
      )}
    </div>
  );
}
