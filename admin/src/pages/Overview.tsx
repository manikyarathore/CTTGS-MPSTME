import clsx from "clsx";
import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Check, Minus } from "lucide-react";
import { DotField, Highlight } from "../components/Dots";
import { Cta, Faq, Features, Marquee } from "../components/Showcase";
import { api, FileRec, Session, Stats } from "../lib/api";
import { useEntities, useRun, useRuns, useSelectedRun } from "../lib/app";
import { Button, Empty, Segmented, Sheet, Spinner } from "../components/ui";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function Steps({ files, run, edits }: { files: FileRec[]; run?: { id: number; stats: Stats; published_at?: string | null } | null; edits: number }) {
  const kinds = new Set(files.map((f) => f.kind).filter((k) => k !== "availability"));
  const steps = [
    { done: kinds.size === 3, title: "Upload", text: kinds.size === 3 ? "Classrooms, labs and load allocation are in." : kinds.size === 0 ? "Drop the college's workbooks in." : `${3 - kinds.size} of the 3 files still to upload.`, to: "/data", cta: "Upload files" },
    { done: kinds.size === 3, title: "Check", text: "Class sizes, faculty load (never above max + 2) and rooms.", to: "/data?tab=check", cta: "Check data" },
    { done: !!run, title: "Generate", text: run ? `Run ${run.id}: ${run.stats.sessions} sessions placed, every rule checked.` : "A clash-free week for every class, in minutes.", to: "/generate", cta: "Generate" },
    { done: !!run?.published_at, title: "Publish", text: run?.published_at ? "Faculty and students can see it." : run ? (edits ? `${edits} hand edit${edits > 1 ? "s" : ""}. Publish when ready.` : "Review, adjust, then publish and email everyone.") : "After the first run.", to: "/timetables", cta: "Review" },
  ];
  return (
    <ol className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {steps.map((s, i) => (
        <li key={s.title}>
          <Link to={s.to} className="lit group flex h-full flex-col justify-between gap-8 border border-grid bg-sheet p-5 transition-colors hover:border-ink">
            <div className="flex items-start justify-between">
              <span className="label">{String(i + 1).padStart(2, "0")} / 04</span>
              <span className={clsx("grid size-7 place-items-center rounded-full", s.done ? "bg-ink text-paper" : "border border-grid-strong text-ink-3")}>
                {s.done ? <Check size={14} strokeWidth={3} /> : <span className="size-1.5 rounded-full bg-current" />}
              </span>
            </div>
            <div>
              <h3 className="display text-[26px] leading-none">{s.title}</h3>
              <p className="mt-2 text-sm text-ink-2">{s.text}</p>
              <span className="mt-4 inline-flex items-center gap-1 text-sm font-medium group-hover:text-signal">{s.cta}<ArrowUpRight size={15} className="transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" /></span>
            </div>
          </Link>
        </li>
      ))}
    </ol>
  );
}

function Hero({ title, lead, children, busy }: { title: string; lead: string; children?: React.ReactNode; busy?: number[] }) {
  return (
    <section className="relative mb-8 grid min-h-[380px] overflow-hidden rounded-[24px] border border-grid bg-sheet lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <div className="relative z-10 flex flex-col justify-between gap-10 p-6 md:p-10">
        <div className="label flex items-center gap-2"><span className="size-2 rounded-full bg-signal" />MPSTME · timetable studio</div>
        <div>
          <h1 className="display text-[clamp(38px,5.4vw,76px)] leading-[0.95]">{title}</h1>
          <Highlight text={lead} className="mt-5 max-w-[46ch] text-[17px] leading-relaxed" />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {children}
          {["0 clashes", "20 rules checked", "Max load + 2, never more"].map((b) => (
            <span key={b} className="rounded-full border border-grid-strong px-3 py-1 text-[12px] text-ink-2">{b}</span>
          ))}
        </div>
      </div>
      <div className="relative h-[340px] lg:h-auto"><DotField caption busy={busy} /></div>
    </section>
  );
}

/** how busy the college is, hour by hour */
function WeekHeat({ sessions, rooms, labs }: { sessions: Session[]; rooms: number; labs: number }) {
  const [what, setWhat] = useState<"rooms" | "labs" | "faculty">("rooms");
  const { grid, max, hours, days } = useMemo(() => {
    const placed = sessions.filter((s) => s.day && s.hour != null);
    const days = DAYS.filter((d) => placed.some((s) => s.day === d) || d !== "Sat");
    const hrs = placed.map((s) => s.hour!);
    const h0 = Math.min(8, ...hrs), h1 = Math.max(17, ...placed.map((s) => s.hour! + s.dur - 1));
    const hours = Array.from({ length: h1 - h0 + 1 }, (_, i) => h0 + i);
    const g = new Map<string, Set<string>>();
    for (const s of placed) {
      const isLab = s.kind === "LAB";
      if ((what === "rooms" && isLab) || (what === "labs" && !isLab) || (what === "faculty" && s.tba)) continue;
      for (let k = 0; k < s.dur; k++) {
        const key = `${s.day}-${s.hour! + k}`;
        if (!g.has(key)) g.set(key, new Set());
        g.get(key)!.add(what === "faculty" ? s.faculty : s.room || String(s.sid));
      }
    }
    const max = what === "rooms" ? rooms : what === "labs" ? labs : Math.max(1, ...[...g.values()].map((x) => x.size));
    return { grid: g, max, hours, days };
  }, [sessions, what, rooms, labs]);
  const noun = what === "faculty" ? "faculty teaching" : what === "labs" ? "labs in use" : "classrooms in use";
  return (
    <Sheet title="The week at a glance" aside={
      <Segmented label="Show" value={what} onChange={setWhat}
        options={[{ value: "rooms", label: "Classrooms" }, { value: "labs", label: "Labs" }, { value: "faculty", label: "Faculty" }]} />}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] border-separate border-spacing-1 text-[12px]">
          <thead>
            <tr><th className="w-16" />{hours.map((h) => <th key={h} className="pb-1 text-left font-normal text-ink-3">{h}:00</th>)}</tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d}>
                <th className="wide pr-2 text-left text-[13px] font-semibold">{d}</th>
                {hours.map((h) => {
                  const n = grid.get(`${d}-${h}`)?.size ?? 0;
                  const p = Math.min(1, n / Math.max(max, 1));
                  return (
                    <td key={h} title={`${d} ${h}:00 — ${n} ${noun}${what !== "faculty" ? ` of ${max}` : ""}`}
                      className="h-9 rounded-[4px] border border-grid text-center align-middle"
                      style={{ background: n ? `color-mix(in srgb, var(--signal) ${Math.round(12 + p * 78)}%, var(--sheet))` : undefined,
                               color: p > 0.55 ? "var(--signal-ink)" : undefined }}>
                      {n || ""}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-sm text-ink-3">Each square counts the {noun} in that hour{what !== "faculty" ? ` out of ${max}` : ""}. Darker means busier.</p>
    </Sheet>
  );
}

function Ledger({ s, prev }: { s: Stats; prev?: Stats }) {
  const rows: [string, keyof Stats, string][] = [
    ["Rule breaks", "violations", "Must be zero for a usable timetable."],
    ["Faculty idle hours", "faculty_idle_hours", "Gaps in faculty days beyond one free hour."],
    ["Faculty days with one class", "faculty_single_class_days", "Coming in for a single hour."],
    ["Most hours in a faculty day", "faculty_max_hours_in_a_day", "Capped in settings."],
    ["Idle hours in class days", "division_idle_hours", "Gaps in student days beyond lunch."],
    ["Saturday hours", "saturday_hours", "Saturday is used only when needed."],
    ["Hours with faculty to be assigned", "tba_hours", "Courses the load sheet has no faculty for."],
  ];
  return (
    <ul className="divide-y divide-grid">
      {rows.map(([label, k, hint]) => {
        const v = s[k] as number | undefined;
        const p = prev?.[k] as number | undefined;
        const d = v != null && p != null ? v - p : null;
        return (
          <li key={k} className="flex items-baseline justify-between gap-4 py-2.5">
            <span><span className="text-[14px]">{label}</span><span className="block text-xs text-ink-3">{hint}</span></span>
            <span className="flex items-baseline gap-2">
              {d != null && d !== 0 && (
                <span className={clsx("text-xs", d < 0 ? "text-ok" : "text-bad")}>{d > 0 ? "+" : ""}{d}</span>
              )}
              {d === 0 && <Minus size={12} className="text-ink-3" aria-label="unchanged" />}
              <span className={clsx("wide text-[18px] font-semibold", k === "violations" && (v ? "text-bad" : "text-ok"))}>{v ?? "—"}</span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export default function Overview() {
  const { id } = useSelectedRun();
  const runs = useRuns();
  const run = useRun(id);
  const ents = useEntities(id);
  const files = useQuery({ queryKey: ["files"], queryFn: () => api<{ files: FileRec[] }>("/api/files") });
  const sessions = useQuery({ queryKey: ["sessions", id], queryFn: () => api<Session[]>(`/api/sessions?run_id=${id}`), enabled: id != null });
  const hist = useQuery({ queryKey: ["history", id], queryFn: () => api<unknown[]>(`/api/runs/${id}/history`), enabled: id != null });
  const prevRun = useMemo(() => {
    const done = (runs.data || []).filter((r) => r.status === "done");
    const cur = done.find((r) => r.id === id);
    return cur?.parent_id ? done.find((r) => r.id === cur.parent_id) : done.find((r) => id != null && r.id < id);
  }, [runs.data, id]);
  const over = (ents.data?.faculty || []).filter((f) => f.max_load != null && f.hours > f.max_load).sort((a, b) => b.hours - b.max_load! - (a.hours - a.max_load!));
  const warns = (run.data?.report || []).filter((n) => n.level !== "info");
  const r = run.data;
  // sessions per (day, hour) for the hero: 6 days x 10 hours, 8:00 to 17:00
  const busy = useMemo(() => {
    if (!sessions.data) return undefined;
    const g = new Array(60).fill(0);
    for (const s of sessions.data) {
      const d = DAYS.indexOf(s.day || "");
      if (d < 0 || s.hour == null) continue;
      for (let k = 0; k < s.dur; k++) { const h = s.hour + k - 8; if (h >= 0 && h < 10) g[d + h * 6]++; }
    }
    return g;
  }, [sessions.data]);

  return (
    <>
      <Hero busy={busy} title={r ? `${r.term === "EVEN" ? "Even" : "Odd"} term, one clean week.` : "Every class, every room, one clean week."}
        lead={r ? (r.rules?.every((x) => x.result === "PASS")
          ? `Run ${r.id} meets *every* *rule* across ${r.stats.sessions} sessions and ${r.stats.hours} teaching hours a week${r.published_at ? ", and it is *published*." : "."}`
          : `Run ${r.id} breaks ${r.stats.violations} rule${r.stats.violations === 1 ? "" : "s"}. Open the timetables to see where.`)
          : "Upload the college's workbooks and get a *clash-free* week for every class, faculty member, lab and classroom."}>
        {r ? <Cta to="/timetables">Open timetables</Cta> : <Cta to="/data">Let's start</Cta>}
      </Hero>

      <div className="mb-8"><Steps files={files.data?.files || []} run={r} edits={hist.data?.length || 0} /></div>

      {!id ? (
        <Empty title="Nothing generated yet" action={<Link to="/data"><Button variant="primary">Upload files</Button></Link>}>
          Start with the classroom list, the lab list and the load allocation workbook. The type of each file is detected for you.
        </Empty>
      ) : (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1.6fr)_minmax(320px,1fr)]">
          <div className="min-w-0 space-y-6">
            {sessions.data && ents.data ? (
              <WeekHeat sessions={sessions.data} rooms={ents.data.room.length} labs={ents.data.lab.length} />
            ) : <Sheet title="The week at a glance"><Spinner label="Counting rooms and hours" /></Sheet>}
            <Sheet title="Faculty using extra hours" aside={ents.data && <span className="text-sm text-ink-3">{over.length} people</span>}>
              {!ents.data ? <Spinner /> : over.length ? (
                <ul className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
                  {over.slice(0, 10).map((f) => {
                    const top = Math.max(...over.map((o) => o.hours));
                    return (
                      <li key={f.id}>
                        <div className="flex justify-between text-sm"><span className="truncate">{f.name}</span><span className={f.hours - f.max_load! > 2 ? "text-bad" : "text-warn"}>+{f.hours - f.max_load!} h</span></div>
                        <div className="relative mt-1.5 h-2 rounded-full bg-grid" title={`${f.hours} h scheduled, maximum ${f.max_load} h`}>
                          <div className="absolute inset-y-0 left-0 rounded-l-full bg-ink-3/70" style={{ width: `${(f.max_load! / top) * 100}%` }} />
                          <div className={clsx("absolute inset-y-0 rounded-r-full", f.hours - f.max_load! > 2 ? "bg-bad" : "bg-warn")} style={{ left: `${(f.max_load! / top) * 100}%`, width: `${((f.hours - f.max_load!) / top) * 100}%` }} />
                        </div>
                        <div className="mt-1 text-xs text-ink-3">{f.hours} h against a maximum of {f.max_load}</div>
                      </li>
                    );
                  })}
                </ul>
              ) : <p className="text-sm text-ink-2">Everyone is within their maximum load.</p>}
              {over.length > 10 && <Link to="/data?tab=faculty" className="mt-4 inline-block text-sm text-signal">See all {over.length} on the Data page</Link>}
            </Sheet>
          </div>
          <div className="min-w-0 space-y-6">
            <Sheet title="Quality" aside={prevRun && <span className="text-xs text-ink-3">change vs run {prevRun.id}</span>}>
              {r ? <Ledger s={r.stats} prev={prevRun?.stats} /> : <Spinner />}
            </Sheet>
            <Sheet title="Data notes" aside={<Link to="/data?tab=check" className="text-sm text-signal">All notes</Link>}>
              {warns.length ? (
                <ul className="space-y-2.5 text-sm">
                  {warns.slice(0, 6).map((n, i) => (
                    <li key={i} className="border-l-2 border-warn pl-3"><span className="text-ink-3">{n.area}.</span> {n.message}</li>
                  ))}
                </ul>
              ) : <p className="text-sm text-ink-2">No warnings for this run.</p>}
            </Sheet>
          </div>
        </div>
      )}

      <section className="mt-16">
        <span className="label">04 · What it does</span>
        <h2 className="display mb-6 mt-3 text-[clamp(34px,4.5vw,60px)] leading-[0.95]">Four things, done properly<span className="text-signal">.</span></h2>
        <Features />
      </section>
      <Marquee words={["Clash-free", "Rule-checked", "Max load + 2", "Published in minutes", "Offline or online"]} />
      <section className="mt-6"><Faq /></section>
    </>
  );
}
