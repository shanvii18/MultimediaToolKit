"use client";

import React, { useState } from "react";
import { Loader2, UserPlus, X } from "lucide-react";
import { ApiClient, describeError } from "@/services/apiClient";

/**
 * Sign up (or sign in) without leaving the page, so the visitor's text, file and settings stay where they are.
 * From a guest session the same account is kept, so the conversions they already ran stay in their history.
 */
export function AccountPrompt({
  message,
  onDone,
  onClose,
}: {
  message: string;
  onDone: () => void;
  onClose: () => void;
}) {
  const [mode, setMode] = useState<"signup" | "signin">("signup");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (mode === "signup" && password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    setBusy(true);
    try {
      if (mode === "signup") await ApiClient.signUp(email.trim(), password);
      else await ApiClient.signIn(email.trim(), password);
      window.dispatchEvent(new CustomEvent("mtk:signed-in"));
      onDone();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70" role="dialog" aria-modal="true" aria-labelledby="account-prompt-title">
      <form onSubmit={submit} className="w-full max-w-sm p-6 bg-slate-900 border border-crimson-500/40 space-y-4 shadow-2xl shadow-crimson-500/10">
        <div className="flex items-start justify-between gap-3">
          <h2 id="account-prompt-title" className="text-lg font-bold text-white">
            {mode === "signup" ? "Create a free account" : "Sign in"}
          </h2>
          <button type="button" onClick={onClose} className="p-1 text-slate-400 hover:text-white" aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </div>
        <p className="text-sm text-slate-300">{message}</p>
        <p className="text-xs text-slate-500">Your text, file and settings stay on this page.</p>
        <input
          type="email"
          required
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="Email"
          aria-label="Email"
          className="w-full p-3 bg-slate-950 border border-slate-800 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-crimson-500"
        />
        <input
          type="password"
          required
          autoComplete={mode === "signup" ? "new-password" : "current-password"}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder={mode === "signup" ? "Password (8+ characters)" : "Password"}
          aria-label="Password"
          className="w-full p-3 bg-slate-950 border border-slate-800 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-crimson-500"
        />
        {error && <p className="text-sm text-rose-300">{error}</p>}
        <button
          type="submit"
          disabled={busy}
          className="w-full py-3 bg-crimson-600 hover:bg-crimson-700 disabled:opacity-50 text-white text-sm font-medium inline-flex items-center justify-center gap-2"
        >
          {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <UserPlus className="h-4 w-4" />}
          {mode === "signup" ? "Sign up and continue" : "Sign in and continue"}
        </button>
        <button
          type="button"
          onClick={() => setMode(mode === "signup" ? "signin" : "signup")}
          className="w-full text-xs text-slate-400 hover:text-white"
        >
          {mode === "signup" ? "Already have an account? Sign in" : "New here? Create a free account"}
        </button>
      </form>
    </div>
  );
}
