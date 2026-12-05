"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertCircle, CheckCircle2, KeyRound, Loader2, LogOut } from "lucide-react";
import { ApiClient, Me, describeError } from "@/services/apiClient";

/** Account security: change password, sign out on every device. */
export default function AccountPage() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    ApiClient.getMe()
      .then(setMe)
      .catch(() => setMe(null));
  }, []);

  const changePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setMessage(null);
    if (next.length < 8) {
      setMessage({ ok: false, text: "The new password must be at least 8 characters." });
      return;
    }
    setBusy(true);
    try {
      await ApiClient.changePassword(current, next);
      setCurrent("");
      setNext("");
      setMessage({ ok: true, text: "Password changed. Your other devices were signed out." });
    } catch (err) {
      setMessage({ ok: false, text: describeError(err) });
    } finally {
      setBusy(false);
    }
  };

  const signOutEverywhere = async () => {
    try {
      await ApiClient.signOutEverywhere();
    } catch (_) {}
    router.push("/login");
  };

  const input =
    "w-full p-3 bg-slate-950 border border-slate-800 rounded-xl text-sm text-white placeholder-slate-500 focus:outline-none focus:border-orange-500";

  return (
    <div className="p-4 sm:p-8 max-w-xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Account and security</h1>
        {me && (
          <p className="text-sm text-slate-400 mt-1">
            Signed in as <span className="text-slate-200">{me.email}</span> · role {me.role}
          </p>
        )}
      </div>

      <form onSubmit={changePassword} className="p-6 rounded-2xl bg-slate-900/60 border border-slate-800 space-y-4">
        <h2 className="text-sm font-semibold text-white">Change password</h2>
        <input
          type="password"
          autoComplete="current-password"
          aria-label="Current password"
          value={current}
          onChange={(e) => setCurrent(e.target.value)}
          placeholder="Current password"
          className={input}
        />
        <input
          type="password"
          autoComplete="new-password"
          aria-label="New password"
          value={next}
          onChange={(e) => setNext(e.target.value)}
          placeholder="New password (at least 8 characters)"
          className={input}
        />
        {message && (
          <div
            className={`p-3 rounded-xl text-sm flex items-start gap-2 border ${
              message.ok
                ? "bg-emerald-950/40 border-emerald-800/60 text-emerald-300"
                : "bg-rose-950/40 border-rose-800/60 text-rose-300"
            }`}
          >
            {message.ok ? <CheckCircle2 className="h-4 w-4 mt-0.5" /> : <AlertCircle className="h-4 w-4 mt-0.5" />}
            <span>{message.text}</span>
          </div>
        )}
        <button
          type="submit"
          disabled={busy || !current || !next}
          className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-orange-500 to-amber-500 disabled:opacity-50 text-white font-medium text-sm inline-flex items-center gap-2"
        >
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <KeyRound className="h-4 w-4" />}
          Change password
        </button>
      </form>

      <div className="p-6 rounded-2xl bg-slate-900/60 border border-slate-800 space-y-3">
        <h2 className="text-sm font-semibold text-white">Sessions</h2>
        <p className="text-sm text-slate-400">
          Lost a device or signed in on a shared computer? End every session, including this one.
        </p>
        <button
          onClick={signOutEverywhere}
          className="px-5 py-2.5 rounded-xl border border-rose-800/60 text-rose-300 hover:bg-rose-950/40 text-sm inline-flex items-center gap-2"
        >
          <LogOut className="h-4 w-4" /> Sign out everywhere
        </button>
      </div>
    </div>
  );
}
