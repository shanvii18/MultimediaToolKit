"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertCircle, Loader2, LogOut, ShieldCheck, ShieldOff } from "lucide-react";
import { AdminStats, AdminUser, ApiClient, Me, describeError } from "@/services/apiClient";

/** Administrator overview (role "admin"; the API enforces it, this page only hides the controls). */
export default function AdminPage() {
  const [me, setMe] = useState<Me | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [who, list, numbers] = await Promise.all([ApiClient.getMe(), ApiClient.adminListUsers(), ApiClient.adminStats()]);
      setMe(who);
      setUsers(list);
      setStats(numbers);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (id: string, action: () => Promise<unknown>) => {
    setBusyId(id);
    setError(null);
    try {
      await action();
      await load();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusyId(null);
    }
  };

  const tile = (label: string, value: number | string) => (
    <div className="p-4 rounded-2xl bg-slate-900/60 border border-slate-800">
      <div className="text-xs text-slate-400 uppercase tracking-wider">{label}</div>
      <div className="text-2xl font-semibold text-white mt-1 tabular-nums">{value}</div>
    </div>
  );

  return (
    <div className="p-4 sm:p-8 max-w-5xl mx-auto space-y-6">
      <h1 className="text-2xl font-bold text-white flex items-center gap-2">
        <ShieldCheck className="h-6 w-6 text-crimson-400" /> Admin
      </h1>

      {error && (
        <div className="p-3 rounded-xl bg-rose-950/40 border border-rose-800/60 text-rose-300 text-sm flex items-start gap-2">
          <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {loading && <Loader2 className="h-5 w-5 animate-spin text-slate-400" />}

      {stats && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {tile("Users", stats.users)}
          {tile("Admins", stats.admins)}
          {tile("Active sessions", stats.active_sessions)}
          {tile("Jobs succeeded", stats.jobs_by_status.succeeded ?? 0)}
        </div>
      )}

      {stats && (
        <div className="space-y-2">
          <h2 className="text-sm font-semibold text-slate-300 uppercase tracking-wider">Visitors</h2>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            {tile("Unique visitors (all time)", stats.visitors_total)}
            {tile("Visitors, last 30 days", stats.visitors_30d)}
            {tile("Visitors, last 24 h", stats.visitors_24h)}
            {tile("People who converted", stats.people_who_converted)}
            {tile("Guest accounts", stats.guest_accounts)}
          </div>
          <p className="text-[11px] text-slate-500">
            Visitors are unique browsers (anonymous id), not verified people: one person on two devices counts twice.
            Bots are not counted. Counting started with this release.
          </p>
        </div>
      )}

      {users.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-slate-800">
          <table className="w-full text-sm">
            <thead className="bg-slate-900/80 text-slate-400 text-xs uppercase tracking-wider">
              <tr>
                <th className="text-left p-3">Email</th>
                <th className="text-left p-3">Role</th>
                <th className="text-right p-3">Sessions</th>
                <th className="text-right p-3">Jobs</th>
                <th className="text-left p-3">Joined</th>
                <th className="p-3" />
              </tr>
            </thead>
            <tbody>
              {users.map((u) => {
                const self = me?.id === u.id;
                const busy = busyId === u.id;
                return (
                  <tr key={u.id} className="border-t border-slate-800 text-slate-200">
                    <td className="p-3 max-w-[16rem] truncate" title={u.email}>
                      {u.email}
                      {self && <span className="ml-2 text-xs text-slate-500">(you)</span>}
                    </td>
                    <td className="p-3">
                      <span
                        className={`text-xs px-2 py-0.5 rounded-md border ${
                          u.role === "admin"
                            ? "border-crimson-500/40 text-crimson-300 bg-crimson-500/10"
                            : "border-slate-700 text-slate-300"
                        }`}
                      >
                        {u.role}
                      </span>
                    </td>
                    <td className="p-3 text-right tabular-nums">{u.active_sessions}</td>
                    <td className="p-3 text-right tabular-nums">{u.jobs}</td>
                    <td className="p-3 text-slate-400">{new Date(u.created_at + "Z").toLocaleDateString()}</td>
                    <td className="p-3">
                      <div className="flex justify-end gap-2">
                        {!self && (
                          <button
                            disabled={busy}
                            onClick={() => act(u.id, () => ApiClient.adminSetRole(u.id, u.role === "admin" ? "user" : "admin"))}
                            className="px-2.5 py-1.5 rounded-lg border border-slate-700 text-xs text-slate-300 hover:text-white inline-flex items-center gap-1 disabled:opacity-50"
                          >
                            {u.role === "admin" ? <ShieldOff className="h-3.5 w-3.5" /> : <ShieldCheck className="h-3.5 w-3.5" />}
                            {u.role === "admin" ? "Make user" : "Make admin"}
                          </button>
                        )}
                        <button
                          disabled={busy || u.active_sessions === 0}
                          onClick={() => act(u.id, () => ApiClient.adminSignOutUser(u.id))}
                          className="px-2.5 py-1.5 rounded-lg border border-rose-800/60 text-xs text-rose-300 hover:bg-rose-950/40 inline-flex items-center gap-1 disabled:opacity-40"
                          title="End all of this user's sessions"
                        >
                          <LogOut className="h-3.5 w-3.5" /> Sign out
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
