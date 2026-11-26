import clsx from "clsx";
import { ReactNode, useEffect, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { ArrowUp, ArrowUpRight, CalendarRange, Database, History, LayoutGrid, LogOut, Map, Moon, Play, SlidersHorizontal, Sun, User, UserCheck, Users } from "lucide-react";
import { theme } from "../lib/theme";
import { useAuth, useRun, useSelectedRun } from "../lib/app";
import { Dot } from "./ui";

const NAV: { to: string; label: string; icon: typeof User; admin?: boolean; roles?: string[] }[] = [
  { to: "/", label: "Overview", icon: LayoutGrid, admin: true },
  { to: "/me", label: "My week", icon: User },
  { to: "/data", label: "Data", icon: Database, admin: true },
  { to: "/generate", label: "Generate", icon: Play, admin: true },
  { to: "/staff", label: "Faculty status", icon: UserCheck, roles: ["admin", "dean"] },
  { to: "/timetables", label: "Timetables", icon: CalendarRange },
  { to: "/map", label: "Floor map", icon: Map },
  { to: "/runs", label: "Runs", icon: History, admin: true },
  { to: "/users", label: "Users", icon: Users, admin: true },
  { to: "/settings", label: "Settings", icon: SlidersHorizontal },
];

export function Mark({ size = 28 }: { size?: number }) {
  // a 3x3 week of dots, one booked in the accent colour
  const d = [0, 1, 2];
  return (
    <svg width={size} height={size} viewBox="0 0 30 30" aria-hidden className="shrink-0 text-ink">
      {d.flatMap((r) => d.map((c) => (
        <circle key={`${r}${c}`} cx={6 + c * 9} cy={6 + r * 9} r={r === 1 && c === 2 ? 3.6 : 2.6}
          fill={r === 1 && c === 2 ? "var(--acc)" : "currentColor"} style={r === 1 && c === 2 ? { fill: "var(--acc)" } : undefined} />
      )))}
    </svg>
  );
}

function ModeToggle() {
  const [dark, setDark] = useState(theme.resolved() === "dark");
  useEffect(() => { const f = () => setDark(theme.resolved() === "dark"); window.addEventListener("themechange", f); return () => window.removeEventListener("themechange", f); }, []);
  return (
    <button onClick={() => theme.setMode(dark ? "light" : "dark")} aria-label={dark ? "Light mode" : "Dark mode"} title="Light / dark (more in Settings)"
      className="grid size-9 place-items-center rounded-full text-ink-2 hover:bg-sheet-2 hover:text-ink">
      {dark ? <Sun size={16} /> : <Moon size={16} />}
    </button>
  );
}

/** circular back-to-top button; its ring fills as you scroll down the page */
function ToTop() {
  const [p, setP] = useState(0);
  useEffect(() => {
    const f = () => { const m = document.documentElement.scrollHeight - innerHeight; setP(m > 0 ? scrollY / m : 0); };
    f(); addEventListener("scroll", f, { passive: true }); addEventListener("resize", f);
    return () => { removeEventListener("scroll", f); removeEventListener("resize", f); };
  }, []);
  const C = 2 * Math.PI * 19;
  return (
    <button onClick={() => scrollTo({ top: 0, behavior: "smooth" })} aria-label="Back to top"
      className={clsx("fixed bottom-5 right-5 z-30 grid size-12 place-items-center rounded-full border border-grid bg-sheet text-ink shadow-lg transition-all hover:text-signal",
        p > 0.04 ? "opacity-100" : "pointer-events-none translate-y-3 opacity-0")}>
      <svg className="absolute inset-0 -rotate-90" viewBox="0 0 48 48" aria-hidden>
        <circle cx="24" cy="24" r="19" fill="none" stroke="var(--grid)" strokeWidth="2" />
        <circle cx="24" cy="24" r="19" fill="none" stroke="var(--acc)" strokeWidth="2" strokeDasharray={C} strokeDashoffset={C * (1 - p)} strokeLinecap="round" />
      </svg>
      <ArrowUp size={16} />
    </button>
  );
}

function RunPicker() {
  const { id, done, select, runs } = useSelectedRun();
  const run = useRun(id);
  const live = (runs.data || []).find((r) => r.status === "running" || r.status === "queued");
  const fails = run.data?.rules?.reduce((a, r) => a + r.violations, 0) ?? 0;
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-3">
      {done.length > 0 && (
        <label className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <span className="sr-only">Timetable shown</span>
          <select value={id ?? ""} onChange={(e) => select(Number(e.target.value))}
            className="h-9 max-w-[min(260px,80vw)] truncate rounded-full border border-grid-strong bg-sheet pl-4 pr-8 text-sm font-medium">
            {done.map((r) => (
              <option key={r.id} value={r.id}>Run {r.id}{r.published_at ? " (published)" : ""} — {r.term.toLowerCase()} term, {new Date(r.created_at).toLocaleDateString()}{r.note ? `, ${r.note}` : ""}</option>
            ))}
          </select>
          {run.data && (
            <span className={clsx("flex items-center gap-1.5 whitespace-nowrap", fails ? "text-bad" : "text-ok")}>
              <Dot tone={fails ? "bad" : "ok"} />{fails ? `${fails} rule ${fails === 1 ? "break" : "breaks"}` : "every rule met"}
            </span>
          )}
        </label>
      )}
      {live && (
        <Link to="/generate" className="flex items-center gap-2 rounded-full border border-signal/40 bg-sheet px-3 py-1 text-[13px] text-signal">
          <Dot tone="live" />Run {live.id} {live.status === "queued" ? "waiting" : "solving"}
        </Link>
      )}
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const { me, authOn, logout, version } = useAuth();
  const loc = useLocation();
  const keep = loc.search; // keep ?run= across pages
  const nav = NAV.filter((n) => !authOn || (n.roles ? n.roles.includes(me?.role || "") : !n.admin || me?.role === "admin"));
  return (
    <div className="min-h-full">
      {/* floating pill navigation */}
      <header className="sticky top-0 z-20 px-3 pt-3 md:px-6">
        <div className="mx-auto flex max-w-[1500px] items-center gap-2 rounded-full border border-grid bg-[var(--nav)] p-1.5 pl-4 shadow-[0_10px_30px_-20px_rgba(0,0,0,.35)] backdrop-blur-xl">
          <Link to={"/" + keep} className="flex shrink-0 items-center gap-2 pr-2" aria-label="Overview">
            <Mark size={22} />
            <span className="display text-[17px] max-sm:hidden">Timetable<span className="text-signal">.</span></span>
          </Link>
          <nav className="flex min-w-0 flex-1 items-center gap-0.5 overflow-x-auto [scrollbar-width:none] lg:justify-center" aria-label="Main">
            {nav.map((n, i) => (
              <NavLink key={n.to} to={n.to + keep} end={n.to === "/"}
                className={({ isActive }) => clsx("flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1.5 text-[14px] font-medium transition-colors xl:px-3",
                  isActive ? "bg-sheet-2 text-ink shadow-[inset_0_0_0_1px_var(--grid)]" : "text-ink-2 hover:text-ink")}>
                {({ isActive }) => (<><span className={clsx("mono text-[9px]", isActive ? "text-signal" : "text-ink-3")}>{String(i + 1).padStart(2, "0")}</span>{n.label}</>)}
              </NavLink>
            ))}
          </nav>
          <ModeToggle />
          {authOn ? (
            <button onClick={logout} title={`Signed in as ${me?.username} (${me?.role})`}
              className="shine flex h-9 shrink-0 items-center gap-2 pl-4 pr-1 text-[13px] font-medium">
              <span className="max-sm:hidden">{me?.username}</span>
              <span className="grid size-7 place-items-center rounded-full bg-signal text-white"><LogOut size={13} /></span>
            </button>
          ) : (
            <Link to={"/generate" + keep} className="shine flex h-9 shrink-0 items-center gap-2 pl-4 pr-1 text-[13px] font-medium">
              <span className="max-sm:hidden">Generate</span>
              <span className="grid size-7 place-items-center rounded-full bg-signal text-white"><ArrowUpRight size={14} /></span>
            </Link>
          )}
        </div>
      </header>
      <div className="mx-auto mt-3 flex max-w-[1500px] flex-wrap items-center justify-between gap-2 px-4 md:px-8">
        <RunPicker />
        <span className="label max-md:hidden">Studio {version && `v${version}`} · {authOn ? `${me?.role}` : "offline"}</span>
      </div>
      <main key={loc.pathname} className="page-in mx-auto w-full max-w-[1500px] px-4 pb-16 pt-4 md:px-8 md:pt-6">{children}</main>
      <ToTop />
    </div>
  );
}
