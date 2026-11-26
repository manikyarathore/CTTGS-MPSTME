import clsx from "clsx";
import { useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet, Plus, RotateCcw, Trash2, UploadCloud } from "lucide-react";
import { api, FileRec, Note } from "../lib/api";
import { useIsAdmin, useSettings, useToast } from "../lib/app";
import { Bar, Button, Drawer, Empty, Field, Input, PageHead, Segmented, Sheet, Spinner, Table } from "../components/ui";

type Tab = "upload" | "check" | "faculty" | "courses" | "divisions" | "rooms";
const KIND_TEXT: Record<FileRec["kind"], [string, string]> = {
  rooms: ["Classrooms", "Room number, capacity, step or flat, floor"],
  labs: ["Labs", "Lab list with capacity and school; weekly colour grids (green = free)"],
  load: ["Load allocation", "Courses, divisions, batches, faculty assigned, and students per division"],
  availability: ["Faculty availability (optional)", "Hours each faculty member can't teach: Faculty, Day, From, To"],
};

export default function Data() {
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab) || "upload";
  const setTab = (t: Tab) => { const p = new URLSearchParams(params); p.set("tab", t); setParams(p, { replace: true }); };
  return (
    <>
      <PageHead title="Data" lead="What the generator works from. Fixes made here are kept separately, so uploading a new file never loses them." />
      <div className="mb-5 overflow-x-auto">
        <Segmented label="Data section" value={tab} onChange={setTab} options={[
          { value: "upload", label: "Files" }, { value: "check", label: "Check" }, { value: "faculty", label: "Faculty" },
          { value: "courses", label: "Courses" }, { value: "divisions", label: "Divisions" }, { value: "rooms", label: "Rooms" }]} />
      </div>
      {tab === "upload" && <Upload />}
      {tab === "check" && <Check />}
      {tab === "faculty" && <Faculty />}
      {tab === "courses" && <Courses />}
      {tab === "divisions" && <Divisions />}
      {tab === "rooms" && <Rooms />}
    </>
  );
}

function useInvalidateData() {
  const qc = useQueryClient();
  return () => ["files", "validation", "faculty", "courses", "divisions", "rooms", "overrides"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
}

// ---------------------------------------------------------------- files
function Upload() {
  const admin = useIsAdmin();
  const toast = useToast();
  const inval = useInvalidateData();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const files = useQuery({ queryKey: ["files"], queryFn: () => api<{ files: FileRec[]; missing: string[] }>("/api/files") });
  const up = useMutation({
    mutationFn: async (list: FileList | File[]) => {
      const fd = new FormData();
      Array.from(list).forEach((f) => fd.append("files", f));
      return api<{ saved: FileRec[]; errors: string[] }>("/api/upload", { method: "POST", body: fd });
    },
    onSuccess: (r) => {
      r.saved.forEach((f) => toast("ok", `${f.filename} read as ${KIND_TEXT[f.kind][0].toLowerCase()}.`));
      r.errors.forEach((e) => toast("bad", e));
      inval();
    },
    onError: (e: Error) => toast("bad", e.message),
  });
  const removeFile = useMutation({
    mutationFn: (id: number) => api(`/api/files/${id}`, { method: "DELETE" }),
    onSuccess: () => { toast("info", "Availability sheet no longer used."); inval(); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const byKind = (k: FileRec["kind"]) => (files.data?.files || []).filter((f) => f.kind === k);
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
      {admin && (
        <button type="button" onClick={() => input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); up.mutate(e.dataTransfer.files); }}
          className={clsx("graph-fine flex min-h-[260px] flex-col items-start justify-end gap-3 rounded-[10px] border-2 border-dashed p-6 text-left transition-colors",
            over ? "border-signal bg-signal/5" : "border-grid-strong hover:border-ink-3")}>
          <UploadCloud size={30} className="text-signal" />
          <span className="display text-[22px] leading-tight">Drop the workbooks here</span>
          <span className="max-w-[46ch] text-sm text-ink-2">
            Any order, all at once or one by one. Each file is recognised from its contents. A new file of the same kind replaces the old one.
          </span>
          <span className="text-sm font-medium text-signal">{up.isPending ? "Reading files…" : "or choose files"}</span>
          <input ref={input} type="file" multiple accept=".xlsx,.xlsm" className="hidden" onChange={(e) => e.target.files && up.mutate(e.target.files)} />
        </button>
      )}
      <Sheet title="In use now" pad={false}>
        <ul className="divide-y divide-grid">
          {(["rooms", "labs", "load", "availability"] as const).map((k) => {
            const fs = byKind(k);
            const optional = k === "availability";
            return (
              <li key={k} className="flex gap-4 px-5 py-4">
                <FileSpreadsheet size={20} className={fs.length ? "mt-0.5 text-ok" : "mt-0.5 text-ink-3"} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="wide font-semibold">{KIND_TEXT[k][0]}</span>
                    {!fs.length && <span className={clsx("text-sm", optional ? "text-ink-3" : "text-bad")}>{optional ? "None" : "Not uploaded"}</span>}
                    {optional && admin && fs.map((f) => (
                      <Button key={f.id} size="sm" variant="ghost" onClick={() => removeFile.mutate(f.id)}>Stop using</Button>
                    ))}
                  </div>
                  <p className="text-sm text-ink-3">{KIND_TEXT[k][1]}</p>
                  {fs.map((f) => (
                    <p key={f.id} className="mt-1 truncate text-sm">{f.filename} <span className="text-ink-3">({Math.round(f.size / 1024)} KB, {new Date(f.uploaded_at).toLocaleDateString()})</span></p>
                  ))}
                </div>
              </li>
            );
          })}
        </ul>
      </Sheet>
    </div>
  );
}

// ---------------------------------------------------------------- validation
function Check() {
  const v = useQuery({ queryKey: ["validation"], queryFn: () => api<{ summary: Record<string, number>; problems: Note[]; can_generate: boolean; max_extra_load: number;
    faculty_over_max: { faculty: string; assigned: number; max_load: number; allowed: number; over_by: number }[];
    faculty_extra_load: { faculty: string; assigned: number; max_load: number; extra: number }[] }>("/api/validation-report"), retry: false });
  const [level, setLevel] = useState<"warn" | "all">("warn");
  const [q, setQ] = useState("");
  if (v.isLoading) return <Spinner label="Reading the files" />;
  if (v.error) return <Empty title="Can't check yet">{(v.error as Error).message}</Empty>;
  const s = v.data!.summary;
  const list = v.data!.problems.filter((p) => (level === "all" || p.level !== "info") && (p.message + p.area).toLowerCase().includes(q.toLowerCase()));
  const d = v.data!;
  const facts: [string, number][] = [["Classes (cohorts)", s.cohorts], ["Divisions", s.divisions], ["Sessions to place", s.sessions], ["Teaching hours a week", s.hours],
    ["Hours with no faculty yet", s.tba_hours], ["Classrooms", s.classrooms], ["Labs usable", s.labs],
    [`Faculty above max + ${d.max_extra_load}`, s.faculty_over_max], ["Faculty using extra hours", d.faculty_extra_load.length]];
  return (
    <div className="grid gap-6 xl:grid-cols-[300px_minmax(0,1fr)]">
      {!d.can_generate && (
        <div className="rounded-[10px] border border-bad/50 bg-bad/10 p-5 xl:col-span-2" role="alert">
          <p className="wide font-semibold text-bad">Generation is blocked: {d.faculty_over_max.length} faculty would teach more than their maximum load + {d.max_extra_load} hours.</p>
          <ul className="mt-2 grid gap-x-8 gap-y-1 text-sm sm:grid-cols-2">
            {d.faculty_over_max.map((o) => <li key={o.faculty}><b>{o.faculty}</b>: {o.assigned} h, allowed {o.allowed} (move {o.over_by} h)</li>)}
          </ul>
          <p className="mt-2 text-sm text-ink-2">Give those hours to someone else on the Courses tab, or fix the load sheet and upload it again.</p>
        </div>
      )}
      <Sheet title="What was read">
        <dl className="divide-y divide-grid">
          {facts.map(([k, n]) => (
            <div key={k} className="flex items-baseline justify-between py-2"><dt className="text-sm text-ink-2">{k}</dt><dd className="wide text-[17px] font-semibold">{n}</dd></div>
          ))}
        </dl>
      </Sheet>
      <Sheet title="Notes about the data" aside={
        <div className="flex flex-wrap gap-2">
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter notes" className="h-9 w-48" />
          <Segmented label="Which notes" value={level} onChange={setLevel} options={[{ value: "warn", label: "Needs attention" }, { value: "all", label: "Everything" }]} />
        </div>} pad={false}>
        <ul className="max-h-[640px] divide-y divide-grid overflow-y-auto">
          {list.map((p, i) => (
            <li key={i} className="flex gap-3 px-5 py-3 text-sm">
              <span className={clsx("mt-1.5 size-2 shrink-0 rounded-full", p.level === "info" ? "bg-ink-3" : p.level === "error" ? "bg-bad" : "bg-warn")} />
              <span><span className="font-medium">{p.area}.</span> <span className="text-ink-2">{p.message}</span></span>
            </li>
          ))}
          {!list.length && <li className="px-5 py-6 text-sm text-ink-3">Nothing here.</li>}
        </ul>
      </Sheet>
    </div>
  );
}

// ---------------------------------------------------------------- faculty
type Fac = { name: string; designation: string; hod: boolean; hod_set_by_admin: boolean; max_load: number | null; extra_offered: number; assigned_hours: number; courses: string[]; override: any;
  allowed: number | null; unavailable: [string, number][]; unavailable_from_sheet: boolean };
function Faculty() {
  const f = useQuery({ queryKey: ["faculty"], queryFn: () => api<Fac[]>("/api/faculty"), retry: false });
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<Fac | null>(null);
  const [onlyOver, setOnlyOver] = useState(false);
  if (f.isLoading) return <Spinner />;
  if (f.error) return <Empty title="No faculty data yet">{(f.error as Error).message}</Empty>;
  const list = f.data!.filter((x) => x.name.toLowerCase().includes(q.toLowerCase()) && (!onlyOver || (x.max_load != null && x.assigned_hours > x.max_load)))
    .sort((a, b) => (b.assigned_hours - (b.max_load ?? 99)) - (a.assigned_hours - (a.max_load ?? 99)));
  return (
    <Sheet title={`${f.data!.length} faculty`} pad={false} aside={
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={onlyOver} onChange={(e) => setOnlyOver(e.target.checked)} />Only above maximum</label>
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a name" className="h-9 w-56" />
      </div>}>
      <Table>
        <thead><tr><th>Name</th><th>Role</th><th className="w-[30%]">Load</th><th>Courses</th><th /></tr></thead>
        <tbody>
          {list.map((x) => {
            const cap = x.allowed ?? 0;
            const over = x.allowed != null && x.assigned_hours > x.allowed;
            const extra = x.max_load != null && x.assigned_hours > x.max_load && !over;
            return (
              <tr key={x.name} className="cursor-pointer hover:bg-paper" onClick={() => setSel(x)}>
                <td className="font-medium">{x.name}{x.hod && <span className="mono ml-1.5 rounded-full bg-ink px-1.5 py-px text-[10px] font-semibold text-sheet">HOD</span>}</td>
                <td className="text-ink-2">{x.designation || "—"}</td>
                <td>
                  <div className="flex items-baseline justify-between text-[13px]">
                    <span className={over ? "text-bad" : extra ? "text-warn" : ""}>{x.assigned_hours} h{extra ? ` (+${x.assigned_hours - x.max_load!} extra)` : ""}{over ? " — above the limit" : ""}</span>
                    <span className="text-ink-3">{x.max_load != null ? `max ${x.max_load}, never above ${x.allowed}` : "no maximum"}</span></div>
                  <div className="mt-1"><Bar value={x.assigned_hours} max={Math.max(cap || x.assigned_hours, x.assigned_hours)} over={over} /></div>
                </td>
                <td className="max-w-[320px] truncate text-ink-2" title={x.courses.join("\n")}>{x.courses.length} course{x.courses.length === 1 ? "" : "s"}</td>
                <td className="text-right text-xs text-signal">{x.override ? "has fixes" : x.unavailable.length ? `${x.unavailable.length} h blocked` : ""}</td>
              </tr>
            );
          })}
        </tbody>
      </Table>
      <FacultyDrawer fac={sel} onClose={() => setSel(null)} />
    </Sheet>
  );
}

function FacultyDrawer({ fac, onClose }: { fac: Fac | null; onClose: () => void }) {
  const admin = useIsAdmin();
  const settings = useSettings();
  const toast = useToast();
  const inval = useInvalidateData();
  const [max, setMax] = useState("");
  const [off, setOff] = useState<Set<string>>(new Set());
  const [loaded, setLoaded] = useState<string | null>(null);
  if (fac && loaded !== fac.name) {
    setLoaded(fac.name);
    setMax(fac.override?.max_load != null ? String(fac.override.max_load) : "");
    setOff(new Set((fac.unavailable || []).map(([d, h]) => `${d}-${h}`)));
  }
  const save = useMutation({
    mutationFn: () => api(`/api/faculty/${encodeURIComponent(fac!.name)}`, { method: "PUT", json: {
      max_load: max === "" ? null : Number(max), unavailable: [...off].map((k) => { const [d, h] = k.split("-"); return [d, Number(h)]; }) } }),
    onSuccess: () => { toast("ok", `Saved for ${fac!.name}. It applies from the next generation.`); inval(); onClose(); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const hod = useMutation({
    mutationFn: (v: boolean | null) => api(`/api/faculty/${encodeURIComponent(fac!.name)}/hod`, { method: "PUT", json: { hod: v } }),
    onSuccess: (r: { hod: boolean }) => { toast("ok", `${fac!.name} is ${r.hod ? "now marked as HOD" : "not an HOD"}.`); inval(); onClose(); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const s = settings.data;
  const hours = s ? Array.from({ length: s.end_hour - s.start_hour }, (_, i) => s.start_hour + i) : [];
  const toggle = (k: string) => setOff((o) => { const n = new Set(o); n.has(k) ? n.delete(k) : n.add(k); return n; });
  return (
    <Drawer open={!!fac} onClose={() => { setLoaded(null); onClose(); }} title={fac?.name} width={560}>
      {fac && (
        <div className="space-y-6">
          <p className="text-sm text-ink-2">{fac.assigned_hours} hours a week across {fac.courses.length} courses. Load sheet maximum: {fac.max_load ?? "none"}{fac.allowed != null ? `, so never more than ${fac.allowed} (at most ${fac.allowed - fac.max_load!} extra)` : ""}.</p>
          <ul className="space-y-1 text-sm">{fac.courses.map((c) => <li key={c} className="text-ink-2">{c}</li>)}</ul>
          {admin && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-grid px-4 py-3">
              <div>
                <div className="text-[13px] font-medium">Head of department (HOD)</div>
                <div className="text-xs text-ink-3">{fac.hod_set_by_admin ? "Set here." : `From the load sheet${fac.designation ? ` ("${fac.designation}")` : ""}.`} The dean can filter by HODs. This never changes the timetable.</div>
              </div>
              <div className="flex gap-2">
                <Button size="sm" variant={fac.hod ? "primary" : "quiet"} disabled={hod.isPending} onClick={() => hod.mutate(!fac.hod)}>{fac.hod ? "HOD ✓" : "Mark as HOD"}</Button>
                {fac.hod_set_by_admin && <Button size="sm" variant="ghost" disabled={hod.isPending} onClick={() => hod.mutate(null)}>Use load sheet</Button>}
              </div>
            </div>
          )}
          {admin && s && (<>
            <Field label="Maximum load (hours a week)" hint="Leave empty to use the load sheet's value.">
              <Input type="number" min={0} value={max} onChange={(e) => setMax(e.target.value)} className="w-32" />
            </Field>
            <div>
              <div className="mb-2 text-[13px] font-medium text-ink-2">Hours this person can't teach</div>
              <p className="mb-3 text-xs text-ink-3">Click hours to block them. Visiting faculty often have fixed windows.
                {fac.unavailable_from_sheet && " Red hours come from the availability sheet; saving here replaces the sheet's hours for this person."}</p>
              <div className="overflow-x-auto">
                <table className="border-separate border-spacing-1 text-[11px]">
                  <thead><tr><th />{hours.map((h) => <th key={h} className="font-normal text-ink-3">{h}</th>)}</tr></thead>
                  <tbody>
                    {s.days.map((d: string) => (
                      <tr key={d}>
                        <th className="pr-1 text-left text-[12px] font-medium">{d}</th>
                        {hours.map((h) => {
                          const k = `${d}-${h}`;
                          return (
                            <td key={k}>
                              <button type="button" aria-pressed={off.has(k)} aria-label={`${d} ${h}:00 ${off.has(k) ? "blocked" : "available"}`} onClick={() => toggle(k)}
                                className={clsx("size-7 rounded-[4px] border", off.has(k) ? "border-bad bg-bad/80" : "border-grid-strong bg-sheet hover:border-ink-3")} />
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            <div className="flex gap-2">
              <Button variant="primary" onClick={() => save.mutate()} disabled={save.isPending}>Save</Button>
              {fac.override && <ResetOverride section="faculty" k={fac.name} after={onClose} />}
            </div>
          </>)}
        </div>
      )}
    </Drawer>
  );
}

function ResetOverride({ section, k, after }: { section: string; k: string; after?: () => void }) {
  const inval = useInvalidateData();
  const toast = useToast();
  const m = useMutation({
    mutationFn: () => api(`/api/overrides/${section}/${encodeURIComponent(k)}`, { method: "DELETE" }),
    onSuccess: () => { toast("info", "Back to the uploaded value."); inval(); after?.(); },
  });
  return <Button onClick={() => m.mutate()} disabled={m.isPending}><RotateCcw size={15} />Use uploaded value</Button>;
}

// ---------------------------------------------------------------- courses
type Course = { key: string; programme: string; sem: number; course: string; elective: string; lecture_hrs: number; lab_hrs: number;
  tutorial_hrs: number; tba_hrs: number; faculty: string[]; source: string; override: any };
function Courses() {
  const c = useQuery({ queryKey: ["courses"], queryFn: () => api<Course[]>("/api/courses"), retry: false });
  const fac = useQuery({ queryKey: ["faculty"], queryFn: () => api<Fac[]>("/api/faculty"), retry: false });
  const [q, setQ] = useState("");
  const [need, setNeed] = useState(true);
  const [sel, setSel] = useState<Course | null>(null);
  const list = useMemo(() => (c.data || []).filter((x) => (!need || x.tba_hrs > 0) &&
    `${x.programme} ${x.sem} ${x.course}`.toLowerCase().includes(q.toLowerCase())), [c.data, q, need]);
  if (c.isLoading) return <Spinner />;
  if (c.error) return <Empty title="No course data yet">{(c.error as Error).message}</Empty>;
  const tba = (c.data || []).filter((x) => x.tba_hrs > 0).length;
  return (
    <Sheet title={`${c.data!.length} courses, ${tba} need faculty`} pad={false} aside={
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={need} onChange={(e) => setNeed(e.target.checked)} />Only those needing faculty</label>
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a course" className="h-9 w-56" />
      </div>}>
      <Table>
        <thead><tr><th>Class</th><th>Course</th><th>Hours a week</th><th>Faculty</th><th>Unassigned</th></tr></thead>
        <tbody>
          {list.map((x) => (
            <tr key={x.key} className="cursor-pointer hover:bg-paper" onClick={() => setSel(x)}>
              <td className="whitespace-nowrap text-ink-2">{x.programme} sem {x.sem}</td>
              <td className="font-medium">{x.course}{x.elective && <span className="ml-2 text-xs text-ele">{x.elective}</span>}</td>
              <td className="whitespace-nowrap text-ink-2">{[x.lecture_hrs && `${x.lecture_hrs} lecture`, x.lab_hrs && `${x.lab_hrs} lab`, x.tutorial_hrs && `${x.tutorial_hrs} tutorial`].filter(Boolean).join(", ")}</td>
              <td className="max-w-[260px] truncate">{x.faculty.join(", ") || <span className="text-ink-3">none</span>}</td>
              <td className={x.tba_hrs ? "text-warn" : "text-ink-3"}>{x.tba_hrs ? `${x.tba_hrs} h` : "—"}</td>
            </tr>
          ))}
        </tbody>
      </Table>
      <CourseDrawer course={sel} onClose={() => setSel(null)} names={(fac.data || []).map((f) => f.name)} />
    </Sheet>
  );
}

function CourseDrawer({ course, onClose, names }: { course: Course | null; onClose: () => void; names: string[] }) {
  const admin = useIsAdmin();
  const toast = useToast();
  const inval = useInvalidateData();
  const [rows, setRows] = useState<[string, number, number][]>([]);
  const [loaded, setLoaded] = useState<string | null>(null);
  if (course && loaded !== course.key) {
    setLoaded(course.key);
    setRows(course.override?.faculty || [["", course.lecture_hrs, course.lab_hrs + course.tutorial_hrs]]);
  }
  const save = useMutation({
    mutationFn: () => api("/api/courses", { method: "PUT", json: { key: course!.key, faculty: rows.filter((r) => r[0].trim()) } }),
    onSuccess: () => { toast("ok", `Faculty saved for ${course!.course}. It applies from the next generation.`); inval(); setLoaded(null); onClose(); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const set = (i: number, j: number, v: string) => setRows((r) => r.map((row, k) => (k === i ? (row.map((c, x) => (x === j ? (j ? Number(v) : v) : c)) as [string, number, number]) : row)));
  return (
    <Drawer open={!!course} onClose={() => { setLoaded(null); onClose(); }} title={course?.course} width={560}>
      {course && (
        <div className="space-y-5">
          <p className="text-sm text-ink-2">{course.programme} semester {course.sem}. Weekly need: {course.lecture_hrs} lecture, {course.lab_hrs} lab and {course.tutorial_hrs} tutorial hours, counted across all divisions and batches. From {course.source}.</p>
          {admin ? (<>
            <div className="space-y-2">
              <div className="grid grid-cols-[1fr_88px_88px_36px] gap-2 text-[13px] font-medium text-ink-2"><span>Faculty</span><span>Lecture h</span><span>Lab/tut h</span><span /></div>
              {rows.map((r, i) => (
                <div key={i} className="grid grid-cols-[1fr_88px_88px_36px] gap-2">
                  <Input list="fac-names" value={r[0]} onChange={(e) => set(i, 0, e.target.value)} placeholder="Name" />
                  <Input type="number" min={0} value={r[1]} onChange={(e) => set(i, 1, e.target.value)} />
                  <Input type="number" min={0} value={r[2]} onChange={(e) => set(i, 2, e.target.value)} />
                  <Button variant="ghost" size="sm" className="h-10" aria-label="Remove" onClick={() => setRows((x) => x.filter((_, k) => k !== i))}><Trash2 size={15} /></Button>
                </div>
              ))}
              <datalist id="fac-names">{names.map((n) => <option key={n} value={n} />)}</datalist>
              <Button size="sm" onClick={() => setRows((x) => [...x, ["", 0, 0]])}><Plus size={14} />Add faculty</Button>
            </div>
            <p className="text-xs text-ink-3">Hours are handed out in order: the first person takes the first division's lectures and the first batches' labs, and so on. Hours nobody covers stay “to be assigned”.</p>
            <div className="flex gap-2">
              <Button variant="primary" onClick={() => save.mutate()} disabled={save.isPending}>Save faculty</Button>
              {course.override && <ResetOverride section="courses" k={course.key} after={onClose} />}
            </div>
          </>) : <p className="text-sm">{course.faculty.join(", ") || "No faculty assigned."}</p>}
        </div>
      )}
    </Drawer>
  );
}

// ---------------------------------------------------------------- divisions
type Div = { cohort: string; programme: string; sem: number; divisions: number; batches_per_division: number; size: number; override: any };
function Divisions() {
  const d = useQuery({ queryKey: ["divisions"], queryFn: () => api<Div[]>("/api/divisions"), retry: false });
  const admin = useIsAdmin();
  const toast = useToast();
  const inval = useInvalidateData();
  const [edit, setEdit] = useState<Record<string, Partial<Div>>>({});
  const save = useMutation({
    mutationFn: ({ c, v }: { c: string; v: Partial<Div> }) => api(`/api/divisions/${encodeURIComponent(c)}`, { method: "PUT",
      json: { n_div: v.divisions, nb: v.batches_per_division, size: v.size } }),
    onSuccess: (_, { c }) => { toast("ok", `${c} saved. It applies from the next generation.`); setEdit((e) => { const n = { ...e }; delete n[c]; return n; }); inval(); },
    onError: (e: Error) => toast("bad", e.message),
  });
  if (d.isLoading) return <Spinner />;
  if (d.error) return <Empty title="No class data yet">{(d.error as Error).message}</Empty>;
  return (
    <Sheet title="Classes and their sizes" pad={false} aside={<span className="text-sm text-ink-3">The load sheet has no strengths, so sizes start at the default in settings.</span>}>
      <Table>
        <thead><tr><th>Class</th><th>Divisions</th><th>Lab batches per division</th><th>Students per division</th><th /></tr></thead>
        <tbody>
          {d.data!.map((x) => {
            const e = edit[x.cohort] || {};
            const num = (k: keyof Div, min = 1) => admin ? (
              <Input type="number" min={min} className="h-9 w-24" value={(e[k] ?? x[k]) as number}
                onChange={(ev) => setEdit((s) => ({ ...s, [x.cohort]: { ...s[x.cohort], [k]: Number(ev.target.value) } }))} />
            ) : x[k] as number;
            return (
              <tr key={x.cohort}>
                <td className="font-medium">{x.cohort}{x.override && <span className="ml-2 text-xs text-signal">edited</span>}</td>
                <td>{num("divisions")}</td><td>{num("batches_per_division")}</td><td>{num("size", 5)}</td>
                <td className="text-right">
                  {admin && edit[x.cohort] && <Button size="sm" variant="primary" onClick={() => save.mutate({ c: x.cohort, v: { ...x, ...e } })}>Save</Button>}
                  {admin && !edit[x.cohort] && x.override && <ResetOverride section="divisions" k={x.cohort} />}
                </td>
              </tr>
            );
          })}
        </tbody>
      </Table>
    </Sheet>
  );
}

// ---------------------------------------------------------------- rooms
type RoomRec = { code: string; name: string; kind: string; pool: string; capacity: number; type: string; floor: string; restrict: string; free_hours: number; override: any };
function Rooms() {
  const r = useQuery({ queryKey: ["rooms"], queryFn: () => api<RoomRec[]>("/api/rooms"), retry: false });
  const ov = useQuery({ queryKey: ["overrides"], queryFn: () => api<{ rooms: Record<string, { cap?: number; enabled?: boolean }> }>("/api/overrides") });
  const admin = useIsAdmin();
  const toast = useToast();
  const inval = useInvalidateData();
  const [kind, setKind] = useState<"CR" | "LAB">("CR");
  const save = useMutation({
    mutationFn: ({ code, cap, enabled }: { code: string; cap?: number | null; enabled: boolean }) =>
      api(`/api/rooms/${encodeURIComponent(code)}?force=true`, { method: "PUT", json: { cap: cap ?? null, enabled } }),
    onSuccess: () => { toast("ok", "Room saved. It applies from the next generation."); inval(); },
    onError: (e: Error) => toast("bad", e.message),
  });
  if (r.isLoading) return <Spinner />;
  if (r.error) return <Empty title="No room data yet">{(r.error as Error).message}</Empty>;
  const off = Object.entries(ov.data?.rooms || {}).filter(([, v]) => v.enabled === false).map(([k]) => k);
  const list = r.data!.filter((x) => x.kind === kind);
  return (
    <div className="space-y-6">
    <Ownership allRooms={r.data!.map((x) => x.code)} />
    <Sheet title={kind === "CR" ? `${list.length} classrooms` : `${list.length} labs`} pad={false} aside={
      <Segmented label="Room kind" value={kind} onChange={setKind} options={[{ value: "CR", label: "Classrooms" }, { value: "LAB", label: "Labs" }]} />}>
      <Table>
        <thead><tr><th>Room</th><th>Kind</th><th>Floor</th><th>Capacity</th><th>Free hours a week</th><th>Belongs to</th><th>Use it</th></tr></thead>
        <tbody>
          {list.map((x) => (
            <tr key={x.code}>
              <td className="font-medium">{x.code}{x.restrict && <span className="ml-2 text-xs text-ink-3">first-year only</span>}</td>
              <td className="text-ink-2">{x.kind === "CR" ? x.type || "classroom" : `${x.pool} lab`}</td>
              <td className="text-ink-2">{x.floor || "—"}</td>
              <td>{admin ? (
                <Input type="number" min={1} defaultValue={x.capacity} className="h-9 w-24"
                  onBlur={(e) => Number(e.target.value) !== x.capacity && save.mutate({ code: x.code, cap: Number(e.target.value), enabled: true })} />
              ) : x.capacity}</td>
              <td className="text-ink-2">{x.free_hours}</td>
              <td className="text-ink-2">{(x as any).owners?.length ? (x as any).owners.join(", ") : <span className="text-ink-3">shared</span>}</td>
              <td>{admin && <Button size="sm" variant="danger" onClick={() => save.mutate({ code: x.code, cap: x.override?.cap ?? null, enabled: false })}>Take out of use</Button>}</td>
            </tr>
          ))}
        </tbody>
      </Table>
      {off.length > 0 && (
        <div className="border-t border-grid px-5 py-4 text-sm">
          <span className="text-ink-2">Out of use: </span>
          {off.map((c) => (
            <span key={c} className="mr-3 inline-flex items-center gap-2">{c}
              {admin && <button className="text-signal" onClick={() => save.mutate({ code: c, enabled: true })}>bring back</button>}
            </span>
          ))}
        </div>
      )}
    </Sheet>
    </div>
  );
}

/** which rooms each programme owns; everything nobody owns is shared */
function Ownership({ allRooms }: { allRooms: string[] }) {
  const admin = useIsAdmin();
  const toast = useToast();
  const inval = useInvalidateData();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["programme-rooms"], queryFn: () => api<{ programmes: { programme: string; rooms: string[]; from_fix: boolean }[]; shared: string[] }>("/api/programme-rooms"), retry: false });
  const [edit, setEdit] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: ({ p, rooms }: { p: string; rooms: string[] }) => api(`/api/programme-rooms/${encodeURIComponent(p)}`, { method: "PUT", json: { rooms } }),
    onSuccess: (_, v) => { toast("ok", `Rooms for ${v.p} saved. They apply from the next generation.`); setEdit((e) => { const n = { ...e }; delete n[v.p]; return n; }); qc.invalidateQueries({ queryKey: ["programme-rooms"] }); inval(); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const reset = useMutation({
    mutationFn: (p: string) => api(`/api/overrides/programme_rooms/${encodeURIComponent(p)}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["programme-rooms"] }); inval(); },
  });
  if (!q.data) return null;
  return (
    <Sheet title="Rooms each programme owns" aside={<span className="text-sm text-ink-3">{q.data.shared.length} shared rooms</span>}>
      <p className="mb-4 max-w-[90ch] text-sm text-ink-2">A programme with rooms of its own uses those first and the shared rooms (owned by nobody) when they are full. A programme
        without any uses only shared rooms. Fill this from a "Room allocation" sheet (Programme | Room) in the classrooms workbook, or here.</p>
      <datalist id="room-codes">{allRooms.map((c) => <option key={c} value={c} />)}</datalist>
      <ul className="divide-y divide-grid">
        {q.data.programmes.map((p) => {
          const val = edit[p.programme] ?? p.rooms.join(", ");
          const dirty = edit[p.programme] != null;
          return (
            <li key={p.programme} className="flex flex-wrap items-center gap-3 py-2.5">
              <span className="wide w-36 shrink-0">{p.programme}</span>
              {admin ? (
                <Input list="room-codes" value={val} placeholder="shared rooms only" className="min-w-[240px] flex-1"
                  onChange={(e) => setEdit({ ...edit, [p.programme]: e.target.value })} />
              ) : <span className="flex-1 text-sm text-ink-2">{p.rooms.join(", ") || "shared rooms only"}</span>}
              {admin && dirty && <Button size="sm" variant="primary" onClick={() => save.mutate({ p: p.programme, rooms: val.split(/[,\s]+/).filter(Boolean) })}>Save</Button>}
              {admin && p.from_fix && !dirty && <Button size="sm" variant="ghost" onClick={() => reset.mutate(p.programme)}>Use the sheet</Button>}
            </li>
          );
        })}
      </ul>
    </Sheet>
  );
}

