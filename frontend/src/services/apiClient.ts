import conversionsSnapshot from "@/data/conversions.snapshot.json";
import { Project, Asset, Job, Conversion } from "@/types";

/**
 * Same origin: next.config.mjs proxies /api, /health and /docs to the API (API_PROXY_TARGET), so the
 * refresh cookie is a first-party cookie and no cross-site cookie settings are needed.
 */
export const API_BASE = "";
/** Large uploads and downloads go straight to the API when its public URL is known (no proxy hop/limits). */
export const DIRECT_API_BASE = (process.env.NEXT_PUBLIC_API_URL || "").replace(/\/$/, "");

// The conversion catalogue (formats, modes, parameters) changes only when the backend is redeployed, so
// pages render from a copy instead of waiting for a possibly sleeping server (D58), then refresh the live
// engine status in the background. Regenerate with: npm run snapshot:conversions
const CATALOG_KEY = "mtk:conversions:v1";
export const SNAPSHOT_CONVERSIONS = conversionsSnapshot as unknown as Conversion[];

/** Best catalogue available without the network: the last live copy in this browser, else the snapshot. */
export function cachedConversions(): Conversion[] {
  try {
    const saved = window.localStorage.getItem(CATALOG_KEY);
    if (saved) {
      const list = JSON.parse(saved) as Conversion[];
      if (Array.isArray(list) && list.length) return list;
    }
  } catch {
    // unreadable copy: fall back to the snapshot
  }
  return SNAPSHOT_CONVERSIONS;
}

export interface Me {
  id: string;
  email: string;
  role: string;
  auth_mode: "access_key" | "dev_open";
  /** Only for guests (role "guest"): free conversions used and the limit. */
  guest?: { used: number; limit: number };
}

export interface AuthSession {
  access_token: string;
  token_type: string;
  expires_in: number;
  expires_at: string;
  user: { id: string; email: string; role: string };
}

export interface AdminUser {
  id: string;
  email: string;
  role: "user" | "admin" | string;
  created_at: string;
  has_password: boolean;
  active_sessions: number;
  jobs: number;
}

export interface AdminStats {
  users: number;
  admins: number;
  active_sessions: number;
  jobs_by_status: Record<string, number>;
  /** Unique browsers, not verified people (D59). */
  visitors_total: number;
  visitors_30d: number;
  visitors_24h: number;
  people_who_converted: number;
  guest_accounts: number;
}

// ---------------------------------------------------------------------------
// Sign-in session
//   access token  - 15-minute JWT, kept ONLY in this module's memory (never localStorage, so an XSS
//                   bug cannot read a long-lived credential from storage)
//   refresh token - httpOnly cookie set by the API; JavaScript never sees it
//   mtk_csrf      - readable cookie echoed in X-CSRF-Token when refreshing (double-submit CSRF check);
//                   its presence also tells us a session probably exists after a page reload
// ---------------------------------------------------------------------------
const CSRF_COOKIE = "mtk_csrf";
let accessToken: string | null = null;
let accessExpiresAt = 0; // epoch ms
let refreshing: Promise<boolean> | null = null;

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const hit = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : null;
}

function hasSessionCookie(): boolean {
  return !!readCookie(CSRF_COOKIE);
}

function setAccess(session: AuthSession): void {
  accessToken = session.access_token;
  accessExpiresAt = Date.now() + session.expires_in * 1000;
}

function clearAccess(): void {
  accessToken = null;
  accessExpiresAt = 0;
}

// Anonymous visitor id (random, stays in this browser): counts unique visitors, holds no personal data.
const VISITOR_KEY = "mtk_visitor";
const VISIT_SENT_KEY = "mtk_visit_sent";

function visitorId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    let id = window.localStorage.getItem(VISITOR_KEY);
    if (!id) {
      id = crypto.randomUUID();
      window.localStorage.setItem(VISITOR_KEY, id);
    }
    return id;
  } catch (_) {
    return null;
  }
}

/** New access token from the refresh cookie. One request at a time, shared by every caller. */
async function refreshAccess(): Promise<boolean> {
  if (!hasSessionCookie()) return false;
  if (!refreshing) {
    refreshing = (async () => {
      for (let attempt = 0; attempt < 2; attempt++) {
        let res: Response;
        try {
          res = await fetchOnce(
            `${API_BASE}/api/v1/auth/refresh`,
            { method: "POST", headers: { "X-CSRF-Token": readCookie(CSRF_COOKIE) || "" } },
            DEFAULT_TIMEOUT_MS,
          );
        } catch (_) {
          return false; // offline: keep the session, the next call tries again
        }
        if (res.ok) {
          setAccess((await res.json()) as AuthSession);
          return true;
        }
        let reason = "";
        try {
          reason = (await res.json())?.error?.reason || "";
        } catch (_) {}
        // Another tab rotated the refresh cookie a moment ago: retry once with the new cookie.
        if (reason !== "refresh_race") break;
        await sleep(300);
      }
      clearAccess();
      return false;
    })().finally(() => {
      refreshing = null;
    });
  }
  return refreshing;
}

async function authHeaders(): Promise<Record<string, string>> {
  // Refresh shortly before expiry so requests never carry a token that dies in flight.
  if ((!accessToken || Date.now() > accessExpiresAt - 30000) && hasSessionCookie()) await refreshAccess();
  return accessToken ? { Authorization: `Bearer ${accessToken}` } : {};
}

if (typeof window !== "undefined") {
  try {
    // Older builds kept bearer tokens in localStorage; they are no longer used.
    window.localStorage.removeItem("mtk_session");
    window.localStorage.removeItem("mtk_access_key");
  } catch (_) {}
}

/** Fired when the API answers 401 so the shell can send the user to the sign-in page. */
function notifyUnauthorizedListeners(): void {
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("mtk:unauthorized"));
}

// ---------------------------------------------------------------------------
// Backend reachability + error classification
// ---------------------------------------------------------------------------
/**
 * online      - the last request reached the API
 * waking      - the API is starting (Render Free sleeps when idle, or restarts); requests are retried
 * unreachable - retries were exhausted without reaching the API
 */
export type BackendStatus = "checking" | "online" | "waking" | "unreachable";

export type ApiErrorKind =
  | "waking" // proxy answered 502/503/504 without an API body: server starting or restarting
  | "network" // the request never reached the API (offline, DNS, server down, proxy error without CORS)
  | "timeout" // no answer within the time limit
  | "auth" // 401: not signed in / session expired
  | "rate_limited" // 429
  | "server" // 5xx answered by the API itself
  | "client"; // other 4xx answered by the API (validation, not found...)

export class ApiError extends Error {
  kind: ApiErrorKind;
  status?: number;
  /** Stable machine code from the API, e.g. "guest_limit" (error.reason in the body). */
  reason?: string;
  constructor(message: string, kind: ApiErrorKind, status?: number, reason?: string) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.reason = reason;
  }
  /** A guest asked for something that needs an account (limit used up, video tool, AI mode, large file). */
  get needsAccount(): boolean {
    return (this.reason || "").startsWith("guest_");
  }
  /** Transient problems that are safe to retry for idempotent requests. */
  get transient(): boolean {
    return this.kind === "waking" || this.kind === "network" || this.kind === "timeout";
  }
}

let backendStatus: BackendStatus = "checking";
function setBackendStatus(next: BackendStatus): void {
  if (next === backendStatus) return;
  backendStatus = next;
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("mtk:backend-status", { detail: next }));
}
export function getBackendStatus(): BackendStatus {
  return backendStatus;
}

/** Human-readable message for any error thrown by ApiClient. */
export function describeError(err: unknown): string {
  if (err instanceof ApiError) {
    switch (err.kind) {
      case "waking":
        return "The server is starting up (free hosting sleeps when idle). Please wait about a minute and try again.";
      case "network":
        return "Cannot reach the server right now. It may be restarting; please try again in a minute.";
      case "timeout":
        return "The server took too long to answer. Please try again.";
      default:
        return err.message;
    }
  }
  return (err as any)?.message || "Something went wrong.";
}

const RETRY_DELAYS_MS = [1000, 2000, 4000, 8000, 15000, 20000]; // ~50 s in total: covers a Render cold start
const DEFAULT_TIMEOUT_MS = 30000;
const AUTH_TIMEOUT_MS = 60000; // scrypt on a 0.1-CPU server right after a cold start can be slow
let wakePromise: Promise<void> | null = null;
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

interface RequestOpts extends RequestInit {
  /** Retry transient failures with exponential backoff (default: GET/HEAD only). */
  retry?: boolean;
  timeoutMs?: number;
  /** Do not raise the "please sign in" banner on 401 (e.g. checking who is visiting). */
  silentAuth?: boolean;
}

async function fetchOnce(url: string, init: RequestInit, timeoutMs: number): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } catch (e: any) {
    if (e?.name === "AbortError") throw new ApiError("Request timed out.", "timeout");
    throw new ApiError("Network error.", "network");
  } finally {
    clearTimeout(timer);
  }
}

async function toApiError(res: Response): Promise<ApiError> {
  const isJson = (res.headers.get("content-type") || "").includes("application/json");
  let detail = "";
  let reason: string | undefined;
  if (isJson) {
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
      reason = typeof body?.error?.reason === "string" ? body.error.reason : undefined;
    } catch (_) {}
  }
  if (res.status === 401) return new ApiError(detail || "Please sign in to continue.", "auth", 401);
  if (res.status === 429) return new ApiError(detail || "Too many requests. Please wait a moment.", "rate_limited", 429);
  if ([502, 503, 504].includes(res.status) && !isJson) return new ApiError("Server is starting.", "waking", res.status);
  if (res.status >= 500) return new ApiError(detail || `Server error (${res.status}).`, "server", res.status);
  return new ApiError(detail || `Request failed (${res.status}).`, "client", res.status, reason);
}

async function sendWithRetry(url: string, init: RequestInit, retry: boolean, timeoutMs: number): Promise<Response> {
  for (let attempt = 0; ; attempt++) {
    try {
      const res = await fetchOnce(url, init, timeoutMs);
      if (res.ok) {
        setBackendStatus("online");
        return res;
      }
      const err = await toApiError(res);
      if (err.kind !== "waking") setBackendStatus("online"); // the API itself answered
      throw err;
    } catch (e) {
      const err = e instanceof ApiError ? e : new ApiError("Network error.", "network");
      if (!retry || !err.transient || attempt >= RETRY_DELAYS_MS.length) {
        if (err.transient) setBackendStatus("unreachable");
        throw err;
      }
      setBackendStatus("waking");
      await sleep(RETRY_DELAYS_MS[attempt]);
    }
  }
}

function newIdempotencyKey(): string {
  try {
    return crypto.randomUUID();
  } catch (_) {
    return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }
}

/**
 * Send with the current access token. On 401 the token is refreshed once and the request repeated;
 * only if that fails is the user asked to sign in again.
 */
async function sendAuthed(
  url: string,
  init: RequestInit,
  retry: boolean,
  timeoutMs: number,
  silentAuth = false,
): Promise<Response> {
  const notifyUnauthorized = silentAuth ? () => undefined : notifyUnauthorizedListeners;
  const send = async () =>
    sendWithRetry(url, { ...init, headers: { ...(await authHeaders()), ...((init.headers as Record<string, string>) || {}) } }, retry, timeoutMs);
  try {
    return await send();
  } catch (e) {
    if (!(e instanceof ApiError) || e.kind !== "auth") throw e;
    if (accessToken && (await refreshAccess())) {
      try {
        return await send();
      } catch (again) {
        if (again instanceof ApiError && again.kind === "auth") notifyUnauthorized();
        throw again;
      }
    }
    notifyUnauthorized();
    throw e;
  }
}

export class ApiClient {
  private static async request<T>(endpoint: string, options: RequestOpts = {}): Promise<T> {
    const { retry, timeoutMs, silentAuth, ...init } = options;
    const method = (init.method || "GET").toUpperCase();
    const res = await sendAuthed(
      `${API_BASE}${endpoint}`,
      init,
      retry ?? (method === "GET" || method === "HEAD"),
      timeoutMs ?? DEFAULT_TIMEOUT_MS,
      silentAuth,
    );
    if (res.status === 204) return undefined as T;
    return res.json() as Promise<T>;
  }

  /** Resolves once the API answers /health (waits through a cold start); throws ApiError otherwise. */
  static async waitForBackend(): Promise<void> {
    await this.request<{ status: string }>("/health", { retry: true, timeoutMs: 20000 });
  }

  // Accounts: public email + password sign-up / sign-in (refresh cookie is set by the API)
  private static async startSession(path: string, email: string, password: string): Promise<AuthSession> {
    // From a guest session the token goes along, so the API keeps the guest's conversions (same account).
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
    // Free hosting sleeps when idle: wake the server with a safe GET (retried for ~50 s) before the
    // one-shot POST, so a cold start never turns into "took too long" on the sign-in button.
    await ApiClient.wakeServer();
    const res = await sendWithRetry(
      `${API_BASE}${path}`,
      { method: "POST", headers, body: JSON.stringify({ email, password }) },
      false,
      AUTH_TIMEOUT_MS,
    );
    const session = (await res.json()) as AuthSession;
    setAccess(session);
    return session;
  }

  static async signUp(email: string, password: string): Promise<AuthSession> {
    return this.startSession("/api/v1/auth/signup", email, password);
  }

  static async signIn(email: string, password: string): Promise<AuthSession> {
    return this.startSession("/api/v1/auth/login", email, password);
  }

  static async signOut(): Promise<void> {
    try {
      const headers: Record<string, string> = { "X-CSRF-Token": readCookie(CSRF_COOKIE) || "" };
      if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
      if (accessToken || hasSessionCookie()) {
        await sendWithRetry(`${API_BASE}/api/v1/auth/logout`, { method: "POST", headers }, false, DEFAULT_TIMEOUT_MS);
      }
    } catch (_) {
      // Signing out locally must work even if the server is asleep or unreachable.
    } finally {
      clearAccess();
    }
  }

  /** Sign out on every device. */
  static async signOutEverywhere(): Promise<void> {
    try {
      await this.request<void>("/api/v1/auth/logout-all", { method: "POST" });
    } finally {
      clearAccess();
    }
  }

  static isSignedIn(): boolean {
    return !!accessToken || hasSessionCookie();
  }

  /** Try the site without an account: a private guest session with a few free conversions. */
  static async startGuest(): Promise<AuthSession> {
    const res = await sendWithRetry(
      `${API_BASE}/api/v1/auth/guest`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ visitor_id: visitorId() }),
      },
      true,
      DEFAULT_TIMEOUT_MS,
    );
    const session = (await res.json()) as AuthSession;
    setAccess(session);
    if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("mtk:signed-in"));
    return session;
  }

  /** Make sure requests carry a session: the existing one, or a new guest session. */
  static async ensureSession(): Promise<void> {
    if (accessToken || (hasSessionCookie() && (await refreshAccess()))) return;
    await this.startGuest();
  }

  /** Count this browser's visit (once per browser session; anonymous id, bots are ignored by the API). */
  static async recordVisit(): Promise<void> {
    if (typeof window === "undefined") return;
    try {
      if (window.sessionStorage.getItem(VISIT_SENT_KEY)) return;
      window.sessionStorage.setItem(VISIT_SENT_KEY, "1");
    } catch (_) {}
    const id = visitorId();
    if (!id) return;
    try {
      await sendWithRetry(
        `${API_BASE}/api/v1/visits`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json", ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}) },
          body: JSON.stringify({ visitor_id: id }),
        },
        true,
        DEFAULT_TIMEOUT_MS,
      );
    } catch (_) {
      // counting must never disturb the visitor
    }
  }

  static async forgotPassword(email: string): Promise<{ detail: string }> {
    const res = await sendWithRetry(
      `${API_BASE}/api/v1/auth/password/forgot`,
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email }) },
      false,
      DEFAULT_TIMEOUT_MS,
    );
    return res.json();
  }

  static async resetPassword(token: string, password: string): Promise<void> {
    await sendWithRetry(
      `${API_BASE}/api/v1/auth/password/reset`,
      { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token, password }) },
      false,
      DEFAULT_TIMEOUT_MS,
    );
    clearAccess();
  }

  static async changePassword(currentPassword: string, newPassword: string): Promise<void> {
    await this.request<void>("/api/v1/auth/password/change", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    });
  }

  // Admin (role "admin" only)
  static async adminListUsers(): Promise<AdminUser[]> {
    return this.request<AdminUser[]>("/api/v1/admin/users?limit=200");
  }

  static async adminSetRole(userId: string, role: "user" | "admin"): Promise<AdminUser> {
    return this.request<AdminUser>(`/api/v1/admin/users/${userId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role }),
    });
  }

  static async adminSignOutUser(userId: string): Promise<void> {
    await this.request<void>(`/api/v1/admin/users/${userId}/sign-out`, { method: "POST" });
  }

  static async adminStats(): Promise<AdminStats> {
    return this.request<AdminStats>("/api/v1/admin/stats");
  }

  static async getMe(silentAuth = false): Promise<Me> {
    return this.request<Me>("/api/v1/me", { silentAuth });
  }

  // Health
  /** Wake a sleeping server; resolves once /health answers (or after the retries run out). */
  static async wakeServer(): Promise<void> {
    if (!wakePromise) {
      wakePromise = sendWithRetry(`${API_BASE}/health`, { method: "GET" }, true, 20000)
        .then(() => undefined)
        .catch(() => undefined)
        .finally(() => setTimeout(() => (wakePromise = null), 60000));
    }
    return wakePromise;
  }

  static async getHealth(retry = false): Promise<{ status: string }> {
    return this.request<{ status: string }>("/health", { retry, timeoutMs: 20000 });
  }

  // Projects
  static async listProjects(): Promise<Project[]> {
    return this.request<Project[]>("/api/v1/projects");
  }

  static async createProject(title: string, description?: string): Promise<Project> {
    return this.request<Project>("/api/v1/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, description }),
    });
  }

  static async getProject(id: string): Promise<Project> {
    return this.request<Project>(`/api/v1/projects/${id}`);
  }

  static async getProjectAssets(projectId: string): Promise<Asset[]> {
    return this.request<Asset[]>(`/api/v1/projects/${projectId}/assets`);
  }

  // Assets
  static async listAssets(): Promise<Asset[]> {
    return this.request<Asset[]>("/api/v1/assets");
  }

  static async uploadMedia(file: File, projectId?: string): Promise<Asset> {
    const formData = new FormData();
    formData.append("file", file);
    if (projectId) {
      formData.append("project_id", projectId);
    }

    // Make sure a sleeping server is awake first; the upload itself is not retried blindly
    // (a retry after a lost response would store the file twice).
    await this.waitForBackend();
    const res = await sendAuthed(`${DIRECT_API_BASE}/api/v1/media`, { method: "POST", body: formData }, false, 300000);
    return res.json() as Promise<Asset>;
  }

  /**
   * Download links use the short-lived signed `download_url` returned by the API,
   * because <a href> and <audio src> cannot send the Authorization header.
   */
  static getDownloadUrl(asset?: Pick<Asset, "download_url"> | null): string {
    if (!asset || !asset.download_url) return "#";
    return `${DIRECT_API_BASE}${asset.download_url}`;
  }

  static async deleteAsset(assetId: string): Promise<void> {
    await this.request<void>(`/api/v1/assets/${assetId}`, { method: "DELETE" });
  }

  // Conversions catalogue (20 directed conversions with live engine availability)
  /** Live catalogue from the API; also remembered in this browser so the next visit renders at once. */
  static async listConversions(): Promise<Conversion[]> {
    const list = await this.request<Conversion[]>("/api/v1/conversions");
    try {
      window.localStorage.setItem(CATALOG_KEY, JSON.stringify(list));
    } catch {
      // storage full or disabled: the build-time snapshot still covers the next visit
    }
    return list;
  }

  // Jobs
  static async listJobs(): Promise<Job[]> {
    return this.request<Job[]>("/api/v1/jobs");
  }

  static async getJob(jobId: string): Promise<Job> {
    return this.request<Job>(`/api/v1/jobs/${jobId}`);
  }

  static async createJob(
    tool: string,
    inputAssetIds: string[] = [],
    paramsJson: Record<string, any> = {},
    projectId?: string,
    opts: { fresh?: boolean } = {},
  ): Promise<Job> {
    await this.waitForBackend();
    // The same Idempotency-Key on every retry: the server returns the first job, never a duplicate.
    const headers: Record<string, string> = { "Content-Type": "application/json", "Idempotency-Key": newIdempotencyKey() };
    // fresh: skip the server's result cache and convert again (e.g. a new AI variation).
    if (opts.fresh) headers["Cache-Control"] = "no-cache";
    return this.request<Job>("/api/v1/jobs", {
      method: "POST",
      retry: true,
      headers,
      body: JSON.stringify({
        tool,
        input_asset_ids: inputAssetIds,
        params_json: paramsJson,
        project_id: projectId,
      }),
    });
  }

  // ---------------- Lecture to Notes (/study, D61) ----------------
  static async studyStatus(): Promise<StudyStatus> {
    return this.request<StudyStatus>("/api/v1/study/status", { silentAuth: true });
  }

  static async studySample(): Promise<LectureData> {
    return this.request<LectureData>("/api/v1/study/sample", { silentAuth: true });
  }

  static async studyUsage(): Promise<StudyUsage> {
    return this.request<StudyUsage>("/api/v1/study/usage");
  }

  static async createLecture(body: { url?: string; asset_id?: string; language: string; subject?: string }): Promise<LectureData> {
    await this.waitForBackend();
    return this.request<LectureData>("/api/v1/study/lectures", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }

  static async listLectures(): Promise<LectureData[]> {
    return this.request<LectureData[]>("/api/v1/study/lectures");
  }

  static async getLecture(id: string): Promise<LectureData> {
    return this.request<LectureData>(`/api/v1/study/lectures/${encodeURIComponent(id)}`);
  }

  static async retryLecture(id: string): Promise<LectureData> {
    return this.request<LectureData>(`/api/v1/study/lectures/${encodeURIComponent(id)}/retry`, { method: "POST" });
  }

  static async deleteLecture(id: string): Promise<void> {
    await this.request<void>(`/api/v1/study/lectures/${encodeURIComponent(id)}`, { method: "DELETE" });
  }

  static async listDoubts(id: string): Promise<Doubt[]> {
    return this.request<Doubt[]>(`/api/v1/study/lectures/${encodeURIComponent(id)}/doubts`);
  }

  static async askDoubt(id: string, question: string): Promise<Doubt> {
    return this.request<Doubt>(`/api/v1/study/lectures/${encodeURIComponent(id)}/doubts`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
  }
}

// ---------------- Lecture to Notes (/study, D61) ----------------
export interface Formula {
  latex: string;
  meaning: string;
  symbols: { symbol: string; meaning: string }[];
}
export interface LectureTopic {
  title: string;
  t: number | null;
  explanation: string;
  points: string[];
  definitions: { term: string; meaning: string }[];
  examples: string[];
  formulas: Formula[];
}
export interface ExamQuestion {
  q: string;
  a: string;
  t: number | null;
}
export interface LectureDiagram {
  title: string;
  t: number | null;
  mermaid: string | null;
  points: string[];
}
export interface MindMap {
  center: string;
  branches: { label: string; t: number | null; children: string[] }[];
}
export interface LectureNotes {
  title: string;
  duration_seconds: number;
  short: {
    summary: string;
    key_points: { text: string; t: number | null }[];
    must_remember: { term: string; meaning: string }[];
    formulas: Formula[];
  };
  long: LectureTopic[];
  diagrams: LectureDiagram[];
  mind_map?: MindMap | null;
  memory_tricks?: { trick: string; helps_with: string }[];
  questions: { two_marks: ExamQuestion[]; five_marks: ExamQuestion[]; ten_marks: ExamQuestion[] };
  coverage_note: string | null;
}
export interface LectureData {
  id: string;
  source: "youtube" | "upload";
  video_id: string | null;
  asset_id: string | null;
  title: string | null;
  duration_seconds: number | null;
  language: string;
  subject: string | null;
  status: "queued" | "running" | "succeeded" | "failed";
  step: string | null;
  progress: number;
  parts_done: number;
  error: { reason: string; message: string } | null;
  created_at: string;
  notes?: LectureNotes | null;
  sample?: boolean;
}
export interface Doubt {
  id: string;
  question: string;
  in_lecture: boolean;
  answer: string;
  timestamps: number[];
  outside_answer: string;
  created_at: string;
}
export interface StudyStatus {
  enabled: boolean;
  max_minutes: number;
  languages: string[];
  sample_id: string | null;
}
export interface StudyUsage {
  video_minutes_used: number;
  video_minutes_limit: number;
  site_minutes_left: number;
  doubts_used: number;
  doubts_limit: number;
  resets_at_ist: string;
}
