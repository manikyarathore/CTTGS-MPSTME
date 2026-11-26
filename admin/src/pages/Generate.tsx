import clsx from "clsx";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleStop, Play } from "lucide-react";
import { api, FileRec, Run } from "../lib/api";
import { useIsAdmin, useRun, useRuns, useSettings, useToast } from "../lib/app";
import { Button, Dot, Empty, Field, Input, PageHead, Segmented, Select, Sheet, Spinner } from "../components/ui";

const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** score per solution while the solver works (lower is better), as recorded by the server */
function useScoreTrace(run?: Run) {
  return useMemo(() => (run?.trace || []).map(([t, s]) => ({ t, s })), [run?.trace]);
}

function Trace({ pts, limit }: { pts: { t: number; s: number }[]; limit: number }) {
  if (pts.length < 2) return (
    <div className="graph-fine grid h-40 place-items-center rounded-md border border-grid text-sm text-ink-3">
      {pts.length ? `Started from score ${pts[0].s} (the last timetable). Looking for anything better…` : "Waiting for the first timetable…"}
    </div>
  );
  const W = 600, H = 160;
  const maxS = Math.max(...pts.map((p) => p.s)), minS = Math.min(...pts.map((p) => p.s));
  const lg = (v: number) => Math.log10(v + 1);
  const x = (t: number) => (t / Math.max(limit, 1)) * W;
  const y = (s: number) => H - 8 - ((lg(s) - lg(minS)) / Math.max(lg(maxS) - lg(minS), 0.001)) * (H - 24);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.s).toFixed(1)}`).join(" ");
  const last = pts[pts.length - 1];
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="graph-fine h-40 w-full rounded-md border border-grid" preserveAspectRatio="none" role="img"
      aria-label={`Score fell from ${pts[0].s} to ${last.s}`}>
      <path d={d} fill="none" stroke="var(--signal)" strokeWidth="2.2" vectorEffect="non-scaling-stroke" />
      <circle cx={x(last.t)} cy={y(last.s)} r="4" fill="var(--signal)" />
    </svg>
  );
}

function Live({ runId, onDone }: { runId: number; onDone: () => void }) {
  const run = useRun(runId);
  const qc = useQueryClient();
  const toast = useToast();
  const pts = useScoreTrace(run.data);
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const r = run.data;
  const live = r && (r.status === "running" || r.status === "queued");
  useEffect(() => { if (r && !live) { qc.invalidateQueries({ queryKey: ["runs"] }); onDone(); } }, [live]); // eslint-disable-line
  const stop = useMutation({
    mutationFn: () => api<{ message: string }>(`/api/runs/${runId}/cancel`, { method: "POST" }),
    onSuccess: (m) => toast("info", m.message), onError: (e: Error) => toast("bad", e.message),
  });
  if (!r) return <Spinner />;
  const elapsed = Math.round((now - new Date(r.created_at).getTime()) / 1000);
  return (
    <Sheet title={<span className="flex items-center gap-2"><Dot tone={live ? "live" : r.status === "done" ? "ok" : "bad"} />Run {r.id}</span>}
      aside={live && <Button variant="danger" size="sm" onClick={() => stop.mutate()} disabled={stop.isPending}><CircleStop size={15} />Stop and keep best</Button>}>
      {live ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <div className="label">searched</div>
              <div className="mono text-[clamp(52px,7vw,96px)] font-semibold leading-none tracking-tighter">{String(Math.min(99, Math.floor((elapsed / Math.max(r.time_limit, 1)) * 100))).padStart(3, "0")}%</div>
            </div>
            <div className="text-right">
              <div className="label">best score</div>
              <div className="mono text-[clamp(32px,4vw,52px)] font-semibold leading-none text-signal">{pts.length ? pts[pts.length - 1].s : "—"}</div>
            </div>
          </div>
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="text-[15px]">{r.stage.replace(/^solution \d+: /, "Improving: ")}</p>
            <p className="text-sm text-ink-3">{Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, "0")} of {Math.round(r.time_limit / 60)} min limit · stops by itself once it stops improving</p>
          </div>
          <Trace pts={pts} limit={r.time_limit} />
          <p className="text-sm text-ink-3">Every point is a better timetable than the last. Lower scores mean fewer faculty gaps, fewer one-class days and less Saturday teaching. Once a valid week is found you can stop at any time and keep the best one so far; otherwise it stops by itself when it stops improving.</p>
        </div>
      ) : r.status === "done" ? (
        <div className="space-y-3">
          <p className="text-[15px]">{r.stage}. {r.rules?.every((x) => x.result === "PASS") ? "Every rule is met." : `${r.stats.violations} rule breaks.`}</p>
          {(r.stats as any).draft_seconds != null && (
            <p className="text-sm text-ink-2">A valid week was ready after {Math.round((r.stats as any).draft_seconds)} s; the rest of the time went into polishing faculty and class days{(r.stats as any).stop_reason ? ` (stopped: ${(r.stats as any).stop_reason})` : ""}.</p>
          )}
          <Link to={`/timetables?run=${r.id}`}><Button variant="primary">Open the timetables</Button></Link>
        </div>
      ) : (
        <div className="space-y-3">
          <p className="text-[15px] text-bad">{r.status === "cancelled" ? "Stopped before any timetable was found." : r.message}</p>
          {!!r.problems?.length && (<>
            <p className="text-sm text-ink-2">Why:</p>
            <ul className="space-y-2">{r.problems.map((p, i) => <li key={i} className="border-l-2 border-bad pl-3 text-sm">{p}</li>)}</ul>
          </>)}
        </div>
      )}
    </Sheet>
  );
}

export default function Generate() {
  const admin = useIsAdmin();
  const settings = useSettings();
  const runs = useRuns();
  const toast = useToast();
  const qc = useQueryClient();
  const files = useQuery({ queryKey: ["files"], queryFn: () => api<{ files: FileRec[]; missing: string[] }>("/api/files") });
  const check = useQuery({ queryKey: ["validation"], queryFn: () => api<{ can_generate: boolean; max_extra_load: number; faculty_over_max: { faculty: string }[] }>("/api/validation-report"),
    retry: false, enabled: !!files.data && !files.data.missing.length });
  const blocked = check.data && !check.data.can_generate;
  const [f, setF] = useState<Record<string, any> | null>(null);
  useEffect(() => { if (settings.data && !f) setF(settings.data); }, [settings.data, f]);
  const liveRun = useMemo(() => (runs.data || []).find((r) => r.status === "running" || r.status === "queued"), [runs.data]);
  const [watch, setWatch] = useState<number | null>(null);
  useEffect(() => { if (liveRun) setWatch(liveRun.id); }, [liveRun?.id]); // eslint-disable-line

  const gen = useMutation({
    mutationFn: () => api<Run>("/api/generate", { method: "POST", json: { time_limit: f!.solver_time_limit, settings: {
      term: f!.term, days: f!.days, default_division_size: f!.default_division_size, solver_time_limit: f!.solver_time_limit,
      lunch_hours: f!.lunch_hours, faculty_max_hours_per_day: f!.faculty_max_hours_per_day, term_start: f!.term_start,
      start_hour: f!.start_hour, end_hour: f!.end_hour } } }),
    onSuccess: (r) => { setWatch(r.id); qc.invalidateQueries({ queryKey: ["runs"] }); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: (e: Error) => toast("bad", e.message),
  });

  if (!f) return <Spinner />;
  const missing = files.data?.missing || [];
  const set = (k: string, v: any) => setF((x) => ({ ...x!, [k]: v }));
  const lunch: number[] = [...(f.lunch_hours || [])].sort((x: number, y: number) => x - y);
  const range = (a: number, b: number) => Array.from({ length: Math.max(b - a, 1) }, (_, i) => a + i);
  const hours = Array.from({ length: 24 }, (_, i) => i);

  return (
    <>
      <PageHead title="Generate" lead="Builds a clash-free week for every class, faculty member, lab and classroom from the uploaded files and your fixes." />
      {missing.length > 0 && (
        <div className="mb-6"><Empty title="Some files are missing" action={<Link to="/data"><Button variant="primary">Upload files</Button></Link>}>
          Still needed: {missing.map((m) => ({ rooms: "classrooms", labs: "labs", load: "load allocation" } as any)[m]).join(", ")}.
        </Empty></div>
      )}
      {blocked && (
        <div className="mb-6"><Empty title="Generation is blocked" action={<Link to="/data?tab=check"><Button variant="primary">See who and fix it</Button></Link>}>
          {check.data!.faculty_over_max.length} faculty would teach more than their maximum load + {check.data!.max_extra_load} hours, which is never allowed.
        </Empty></div>
      )}
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <Sheet title="This run" className="min-w-0">
          <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); gen.mutate(); }}>
            <div className="flex flex-wrap gap-5">
              <Field label="Term"><Segmented label="Term" value={f.term} onChange={(v) => set("term", v)} options={[{ value: "ODD", label: "Odd" }, { value: "EVEN", label: "Even" }]} /></Field>
              <Field label="Teaching days">
                <div className="flex flex-wrap gap-1.5">
                  {WEEK.map((d) => {
                    const on = f.days.includes(d);
                    return (
                      <button key={d} type="button" aria-pressed={on} onClick={() => set("days", on ? f.days.filter((x: string) => x !== d) : WEEK.filter((x) => x === d || f.days.includes(x)))}
                        className={clsx("h-9 rounded-md border px-3 text-sm font-medium", on ? "shine border-transparent font-semibold" : "border-grid-strong text-ink-2")}>{d}</button>
                    );
                  })}
                </div>
              </Field>
            </div>
            {f.days.includes("Sat") && <p className="-mt-2 text-xs text-ink-3">Saturday is used only when the week can't fit otherwise.</p>}
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Day starts"><Select value={f.start_hour} onChange={(e) => set("start_hour", +e.target.value)}>{hours.slice(6, 12).map((h) => <option key={h} value={h}>{h}:00</option>)}</Select></Field>
              <Field label="Day ends"><Select value={f.end_hour} onChange={(e) => set("end_hour", +e.target.value)}>{hours.slice(14, 22).map((h) => <option key={h} value={h}>{h}:00</option>)}</Select></Field>
              <Field label="Break: one free hour between" hint={lunch.length ? `Every class gets at least one free hour from ${lunch[0]}:00 to ${lunch[lunch.length - 1] + 1}:00, every day.` : "No break hour is kept free."}>
                <div className="flex items-center gap-2">
                  <Select aria-label="Break from" value={lunch.length ? lunch[0] : ""} className="min-w-0 flex-1"
                    onChange={(e) => { const a = e.target.value === "" ? null : +e.target.value; const b = lunch.length ? lunch[lunch.length - 1] + 1 : (a ?? 0) + 2;
                      set("lunch_hours", a === null ? [] : range(a, Math.max(b, a + 1))); }}>
                    <option value="">None</option>
                    {hours.filter((h) => h >= f.start_hour && h < f.end_hour).map((h) => <option key={h} value={h}>{h}:00</option>)}
                  </Select>
                  <span className="text-sm text-ink-3">to</span>
                  <Select aria-label="Break to" value={lunch.length ? lunch[lunch.length - 1] + 1 : ""} disabled={!lunch.length} className="min-w-0 flex-1"
                    onChange={(e) => set("lunch_hours", range(lunch[0], +e.target.value))}>
                    {!lunch.length && <option value="">—</option>}
                    {hours.filter((h) => lunch.length && h > lunch[0] && h <= f.end_hour).map((h) => <option key={h} value={h}>{h}:00</option>)}
                  </Select>
                </div>
              </Field>
              <Field label="Students per division" hint="Until real strengths are set per class"><Input type="number" min={5} value={f.default_division_size} onChange={(e) => set("default_division_size", +e.target.value)} /></Field>
              <Field label="Max faculty hours a day" hint="0 means no limit"><Input type="number" min={0} value={f.faculty_max_hours_per_day} onChange={(e) => set("faculty_max_hours_per_day", +e.target.value)} /></Field>
              <Field label="Term starts" hint="Monday of week 1, for calendar files"><Input type="date" value={f.term_start} onChange={(e) => set("term_start", e.target.value)} /></Field>
            </div>
            <Field label={`Time to search: ${Math.round(f.solver_time_limit / 60 * 10) / 10} min`} hint="Recommended: 10 min. A valid week appears in seconds; the rest polishes faculty and class days. It stops by itself a minute after the last improvement, so new data usually finishes in 6 to 8 min and a re-run of the same data in under 2.">
              <input type="range" min={60} max={1800} step={30} value={f.solver_time_limit} onChange={(e) => set("solver_time_limit", +e.target.value)} className="w-full accent-[var(--signal)]" />
            </Field>
            {admin ? (
              <Button type="submit" variant="primary" disabled={gen.isPending || !!liveRun || missing.length > 0 || !!blocked} className="h-11 px-6">
                <Play size={16} />{liveRun ? `Run ${liveRun.id} is solving` : "Generate timetable"}
              </Button>
            ) : <p className="text-sm text-ink-3">Only admins can generate.</p>}
          </form>
        </Sheet>
        <div>
          {watch ? <Live runId={watch} onDone={() => {}} /> : (
            <Empty title="Nothing running">When you generate, progress shows here: each better timetable the solver finds, and how long is left.</Empty>
          )}
        </div>
      </div>
    </>
  );
}
