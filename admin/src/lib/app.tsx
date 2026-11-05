import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api, Entities, Run, setUnauthorizedHandler, token, View } from "./api";

// ---------------------------------------------------------------- auth
type Me = { username: string; role: string; must_change_password: boolean; faculty_name?: string | null; division?: string | null };
type AuthCtx = {
  ready: boolean; authOn: boolean; me: Me | null; version: string;
  login: (u: string, p: string) => Promise<void>; logout: () => void; refreshMe: () => Promise<void>;
};
const Auth = createContext<AuthCtx>(null!);
export const useAuth = () => useContext(Auth);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [authOn, setAuthOn] = useState(true);
  const [version, setVersion] = useState("");
  const [me, setMe] = useState<Me | null>(null);
  const qc = useQueryClient();

  const refreshMe = useCallback(async () => {
    try { setMe(await api<Me>("/api/auth/me")); } catch { setMe(null); }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => { token.set(""); setMe(null); });
    (async () => {
      const info = await api<{ auth: boolean; version: string }>("/api/info");
      setAuthOn(info.auth);
      setVersion(info.version);
      if (!info.auth || token.get()) await refreshMe();
      setReady(true);
    })().catch(() => setReady(true));
  }, [refreshMe]);

  const login = async (username: string, password: string) => {
    const r = await api<{ access_token: string }>("/api/auth/login", { method: "POST", json: { username, password } });
    token.set(r.access_token);
    await refreshMe();
  };
  const logout = () => { token.set(""); setMe(null); qc.clear(); };
  return <Auth.Provider value={{ ready, authOn, me, version, login, logout, refreshMe }}>{children}</Auth.Provider>;
}

export const useIsAdmin = () => useAuth().me?.role === "admin";

// ---------------------------------------------------------------- toasts
type Toast = { id: number; tone: "ok" | "bad" | "info"; text: string };
const ToastCtx = createContext<(tone: Toast["tone"], text: string) => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [list, setList] = useState<Toast[]>([]);
  const push = useCallback((tone: Toast["tone"], text: string) => {
    const id = Date.now() + Math.random();
    setList((l) => [...l.slice(-3), { id, tone, text }]);
    setTimeout(() => setList((l) => l.filter((t) => t.id !== id)), tone === "bad" ? 9000 : 4500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 right-4 z-50 flex w-[min(420px,calc(100vw-2rem))] flex-col gap-2" aria-live="polite">
        {list.map((t) => (
          <div key={t.id} role="status"
            className={`rounded-lg border bg-sheet px-4 py-3 text-sm shadow-[0_8px_24px_-12px_rgba(10,25,60,.45)] ${
              t.tone === "bad" ? "border-bad text-bad" : t.tone === "ok" ? "border-ok" : "border-grid-strong"}`}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

// ---------------------------------------------------------------- data hooks
export function useRuns() {
  return useQuery({
    queryKey: ["runs"],
    queryFn: () => api<Run[]>("/api/runs?limit=50"),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "queued" || r.status === "running") ? 2000 : false),
  });
}

/** the run everyone is looking at: ?run=ID, else the newest finished run */
export function useSelectedRun() {
  const [params, setParams] = useSearchParams();
  const runs = useRuns();
  const done = useMemo(() => (runs.data || []).filter((r) => r.status === "done"), [runs.data]);
  const wanted = Number(params.get("run")) || 0;
  const id = done.find((r) => r.id === wanted)?.id ?? done[0]?.id ?? null;
  const select = (rid: number) => {
    const p = new URLSearchParams(params);
    p.set("run", String(rid));
    setParams(p, { replace: true });
  };
  return { id, done, runs, select };
}

export function useRun(id: number | null) {
  return useQuery({
    queryKey: ["run", id],
    queryFn: () => api<Run>(`/api/runs/${id}`),
    enabled: id != null,
    refetchInterval: (q) => (q.state.data && ["queued", "running"].includes(q.state.data.status) ? 1500 : false),
  });
}

export function useEntities(id: number | null) {
  return useQuery({ queryKey: ["entities", id], queryFn: () => api<Entities>(`/api/runs/${id}/entities`), enabled: id != null });
}

export function useView(id: number | null, kind: string, key: string) {
  return useQuery({
    queryKey: ["view", id, kind, key],
    queryFn: () => api<View>(`/api/timetable/${kind}?run_id=${id}&key=${encodeURIComponent(key)}`),
    enabled: id != null && !!key,
    placeholderData: (prev) => prev,
  });
}

export function useSettings() {
  return useQuery({ queryKey: ["settings"], queryFn: () => api<Record<string, any>>("/api/settings") });
}
