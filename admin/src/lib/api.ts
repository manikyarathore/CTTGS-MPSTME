// Thin typed client for the FastAPI backend.
const TOKEN_KEY = "tt_token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}
export const token = {
  get: () => { try { return localStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; } },
  set: (t: string) => { try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch { /* private mode */ } },
};

export async function api<T = any>(path: string, opt: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opt.headers as Record<string, string>) };
  const t = token.get();
  if (t) headers.Authorization = "Bearer " + t;
  let body = opt.body;
  if (opt.json !== undefined) {
    body = JSON.stringify(opt.json);
    headers["Content-Type"] = "application/json";
  }
  const r = await fetch(path, { ...opt, headers, body });
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (r.status === 401 && !path.endsWith("/auth/login")) onUnauthorized();
  if (!r.ok) {
    const d = (data as any)?.detail;
    const msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((x: any) => x.msg).join("; ") : r.statusText;
    throw new ApiError(r.status, msg || `Request failed (${r.status})`);
  }
  return data as T;
}

/** opens a download link with a short-lived download token (never the login token) */
export async function download(path: string, auth: boolean) {
  let t = "";
  if (auth) t = (await api<{ token: string }>("/api/download-token", { method: "POST" })).token;
  const url = path + (t ? (path.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(t) : "");
  const a = document.createElement("a");
  a.href = url;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

export async function downloadText(path: string, filename: string, type = "text/plain") {
  const txt = await api<string>(path);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([txt], { type }));
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

// ---------------------------------------------------------------- types
export type Rule = { rule: string; check: string; violations: number; result: "PASS" | "FAIL" };
export type Stats = Partial<{
  sessions: number; hours: number; tba_hours: number; saturday_hours: number; division_idle_hours: number;
  classroom_use_pct: number; violations: number; status: string; seconds: number; objective: number; bound: number;
  faculty_idle_hours: number; faculty_single_class_days: number; faculty_max_hours_in_a_day: number;
  moved_from_previous: number; stopped_early: boolean; edited: boolean; room_failures: number;
}>;
export type Note = { level: "warn" | "info" | "error"; area: string; message: string };
export type Run = {
  id: number; status: "queued" | "running" | "done" | "failed" | "cancelled"; stage: string; message: string;
  note: string; parent_id: number | null; created_at: string; finished_at: string | null; time_limit: number;
  term: string; stats: Stats; files: { kind: string; filename: string }[]; rules?: Rule[];
  problems?: string[]; report?: Note[]; trace?: [number, number][];
  scope?: string[]; published_at?: string | null; published_by?: string | null;
};
export type Item = {
  sid: number; course: string; kind: "TH" | "LAB" | "TUT" | "EL"; type: "TH" | "LAB" | "TUT"; start: number;
  dur: number; day: number; faculty: string; tba: boolean; room: string | null; group: string; elective: string;
  locked: boolean; text: string; members?: Item[];
};
export type View = {
  title: string; subtitle: string; days: string[]; start_hour: number; slots: number; items: Item[];
  blocked: [number, number][]; hours: number;
};
export type Entities = {
  class: { id: string; name: string; programme: string; sem: number; home_room: string | null; batches: number; size: number }[];
  lab: { id: string; name: string; capacity: number; type: string; floor: string; pool: string; hours: number }[];
  room: { id: string; name: string; capacity: number; type: string; floor: string; pool: string; hours: number }[];
  faculty: { id: string; name: string; hours: number; max_load: number | null; designation: string }[];
};
export type Session = {
  sid: number; course: string; prog: string; sem: number; kind: "TH" | "LAB" | "TUT"; dur: number; faculty: string;
  size: number; pool: string; group: string; elective: string; tba: boolean; source: string; divisions: string[];
  skey: string; day?: string; hour?: number; room?: string; locked?: boolean;
};
export type Violation = { rule: string; sid?: number | null; sids?: number[]; msg: string };
export type FileRec = { id: number; kind: "rooms" | "labs" | "load" | "availability"; filename: string; size: number; active: boolean; uploaded_at: string };
export type Settings = Record<string, any> & {
  term: string; days: string[]; start_hour: number; end_hour: number; lab_starts: number[]; lunch_hours: number[];
  faculty_max_hours_per_day: number; default_division_size: number; solver_time_limit: number; term_start: string;
};

export type UserRec = { id: number; username: string; role: string; email: string | null; faculty_name: string | null; division: string | null; notify: boolean };
export type Backup = { name: string; size: number; created: string | null; reason: string; version: string | null; runs: number | null; files: number };
export type Mail = { host: string; port: number; user: string; sender: string; security: string; also_notify: string[];
  password_set: boolean; configured: boolean; from_environment: string[]; public_url: string };
export type Notice = { id: number; run_id: number | null; to: string; subject: string; status: string; error: string; at: string | null };
