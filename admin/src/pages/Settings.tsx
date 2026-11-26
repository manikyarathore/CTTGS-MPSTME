import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { useAuth, useIsAdmin, useSettings, useToast } from "../lib/app";
import { Button, Field, Input, PageHead, Select, Sheet, Spinner } from "../components/ui";
import { Appearance, Backups, Curricula, Email } from "../components/SettingsExtras";

type Def = { k: string; label: string; hint: string };
const GROUPS: { title: string; lead: string; fields: Def[] }[] = [
  { title: "Rules", lead: "Hard limits. A timetable that breaks one is never produced.", fields: [
    { k: "max_consec_theory_faculty", label: "Theory lectures in a row a faculty member may take", hint: "A lab breaks the run." },
    { k: "max_consec_hours_class", label: "Hours in a row a class may have", hint: "Then at least one hour off." },
    { k: "max_extra_load", label: "Extra hours a faculty member may get above max load", hint: "Never more. Generation stops and fixes are refused if anyone would go above it." },
    { k: "lab_hours", label: "Length of a lab, in hours", hint: "" },
    { k: "max_theory_per_day_per_course", label: "Lecture hours of one course per day", hint: "Per division." },
    { k: "lab_extra_seats", label: "Extra students a lab may take above its seats", hint: "0 = never more students than seats. Batches are counted exactly (61 students = 31 + 30)." },
    { k: "faculty_max_day_span", label: "Hours a faculty member may be in college", hint: "From the start of their first class to the end of their last. 0 turns this off." },
    { k: "max_labs_per_day_per_course", label: "Labs of one course per day", hint: "Per batch." },
  ] },
  { title: "Preferences", lead: "Weights the solver trades against each other. Higher means it tries harder to avoid that thing.", fields: [
    { k: "faculty_idle_penalty", label: "Faculty idle hour", hint: "Beyond one free hour a day." },
    { k: "faculty_single_class_penalty", label: "Faculty coming in for one class", hint: "" },
    { k: "idle_penalty", label: "Class idle hour", hint: "Beyond one free hour a day." },
    { k: "saturday_penalty", label: "Teaching on Saturday", hint: "Per hour." },
    { k: "late_penalty", label: "Session in the last hour of the day", hint: "" },
    { k: "preferred_hours_penalty", label: "Class outside a faculty member's preferred hours", hint: "Per hour. Preferred hours come from the availability sheet (Type = Prefers)." },
    { k: "stability_penalty", label: "Moving a session when re-solving", hint: "Keeps re-solves close to the previous run." },
  ] },
  { title: "Speed", lead: "How long generation searches. A valid week usually appears within seconds; the rest is polishing.", fields: [
    { k: "stop_when_no_improvement_s", label: "Stop after this many seconds without improvement", hint: "0 searches until the time limit." },
    { k: "stop_at_gap_pct", label: "Stop when within this % of the best possible", hint: "0 turns this off." },
    { k: "first_solution_timeout", label: "Seconds to try Monday to Friday before allowing Saturday", hint: "" },
  ] },
  { title: "Calendar", lead: "Used for the calendar files faculty and students can import.", fields: [
    { k: "term_weeks", label: "Teaching weeks in the term", hint: "" },
  ] },
];

export default function Settings() {
  const s = useSettings();
  const admin = useIsAdmin();
  const { me, authOn } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [f, setF] = useState<Record<string, any> | null>(null);
  const [labStarts, setLabStarts] = useState("");
  const [pw, setPw] = useState("");
  useEffect(() => { if (s.data) { setF(s.data); setLabStarts(s.data.lab_starts.join(", ")); } }, [s.data]);
  const save = useMutation({
    mutationFn: () => api("/api/settings", { method: "PUT", json: { ...f, lab_starts: labStarts.split(/[ ,]+/).filter(Boolean).map(Number) } }),
    onSuccess: () => { toast("ok", "Settings saved. They apply from the next generation."); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const reset = useMutation({
    mutationFn: () => api("/api/settings/reset", { method: "POST" }),
    onSuccess: () => { toast("info", "Back to the defaults."); qc.invalidateQueries({ queryKey: ["settings"] }); },
  });
  const pwm = useMutation({
    mutationFn: () => api(`/api/users/${encodeURIComponent(me!.username)}/password`, { method: "PUT", json: { password: pw } }),
    onSuccess: () => { toast("ok", "Password changed."); setPw(""); }, onError: (e: Error) => toast("bad", e.message),
  });
  if (!f) return <Spinner />;
  return (
    <>
      <PageHead title="Settings" lead="The everyday options are on the Generate page. These are the rules and weights behind them.">
        {admin && <><Button onClick={() => reset.mutate()}>Restore defaults</Button><Button variant="primary" onClick={() => save.mutate()} disabled={save.isPending}>Save settings</Button></>}
      </PageHead>
      <div className="grid gap-6 xl:grid-cols-2">
        <Appearance />
        {GROUPS.map((g) => (
          <Sheet key={g.title} title={g.title}>
            <p className="mb-4 text-sm text-ink-2">{g.lead}</p>
            <div className="divide-y divide-grid">
              {g.fields.map((d) => (
                <label key={d.k} className="flex items-center justify-between gap-6 py-3">
                  <span className="min-w-0"><span className="text-[14px]">{d.label}</span>{d.hint && <span className="block text-xs text-ink-3">{d.hint}</span>}</span>
                  <Input type="number" min={0} disabled={!admin} value={f[d.k]} onChange={(e) => setF({ ...f, [d.k]: Number(e.target.value) })} className="w-24 shrink-0" />
                </label>
              ))}
              {g.title === "Speed" && ([
                ["draft_first", "Find any valid week first, then polish it", "You can stop early and keep the draft."],
                ["saturday_last", "Leave Saturday out unless the week can't fit", "Fewer choices, faster search."],
                ["warm_start", "Start from the last timetable", "Generating again after small changes takes about a minute."],
              ] as const).map(([k, l, h]) => (
                <label key={k} className="flex items-center justify-between gap-6 py-3">
                  <span className="min-w-0"><span className="text-[14px]">{l}</span><span className="block text-xs text-ink-3">{h}</span></span>
                  <input type="checkbox" disabled={!admin} checked={!!f[k]} onChange={(e) => setF({ ...f, [k]: e.target.checked })}
                    className="size-5 shrink-0 accent-[var(--acc)]" />
                </label>
              ))}
              {g.title === "Rules" && (
                <label className="flex items-center justify-between gap-6 py-3">
                  <span className="min-w-0"><span className="text-[14px]">Hours a lab may start at</span><span className="block text-xs text-ink-3">Clock hours, separated by commas.</span></span>
                  <Input disabled={!admin} value={labStarts} onChange={(e) => setLabStarts(e.target.value)} className="w-32 shrink-0" />
                </label>
              )}
              {g.title === "Rules" && (
                <label className="flex items-center justify-between gap-6 py-3">
                  <span className="min-w-0"><span className="text-[14px]">Elective lectures may use a lab</span><span className="block text-xs text-ink-3">When no classroom is free and the lab has enough seats. Classrooms are always tried first.</span></span>
                  <input type="checkbox" disabled={!admin} checked={!!f.elective_theory_in_labs} onChange={(e) => setF({ ...f, elective_theory_in_labs: e.target.checked })}
                    className="size-5 shrink-0 accent-[var(--acc)]" />
                </label>
              )}
              {g.title === "Rules" && (
                <label className="flex items-center justify-between gap-6 py-3">
                  <span className="min-w-0"><span className="text-[14px]">Day heads of department have no classes</span><span className="block text-xs text-ink-3">HODs come from the load sheet or Data → Faculty. "None" turns this off.</span></span>
                  <Select disabled={!admin} value={f.hod_free_day ?? ""} onChange={(e) => setF({ ...f, hod_free_day: e.target.value })} className="w-32 shrink-0">
                    <option value="">None</option>
                    {(f.days as string[]).map((d) => <option key={d} value={d}>{d}</option>)}
                  </Select>
                </label>
              )}
            </div>
          </Sheet>
        ))}
        <Curricula value={f.curricula} admin={admin} />
        {admin && authOn && <Email />}
        {admin && <Backups />}
        {authOn && me && (
          <Sheet title="Your password">
            <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); pwm.mutate(); }}>
              <Field label="New password" hint="At least 6 characters."><Input type="password" minLength={6} required value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" /></Field>
              <Button type="submit" disabled={pwm.isPending}>Change password</Button>
            </form>
          </Sheet>
        )}
      </div>
    </>
  );
}
