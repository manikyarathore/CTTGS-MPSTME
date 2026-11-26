import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarPlus, Download, History, Lock, RotateCcw, Send, Unlock, Wand2 } from "lucide-react";
import { api, download, downloadText, Item, Violation } from "../lib/api";
import { useAuth, useEntities, useIsAdmin, useRun, useSelectedRun, useToast, useView } from "../lib/app";
import { Board, KIND_LABEL, Legend } from "../components/Board";
import { DayView } from "../components/DayView";
import { Picker } from "../components/Picker";
import { Button, Drawer, Empty, Field, Input, PageHead, Segmented, Select, Spinner } from "../components/ui";

type Kind = "class" | "faculty" | "lab" | "room";
const EXPORTS: [string, string][] = [["all", "Everything (.zip)"], ["class", "Class timetables"], ["faculty", "Faculty timetables"],
  ["lab", "Lab timetables"], ["room", "Classroom timetables"], ["report", "Report and checks"]];

export default function Timetables() {
  const { id: runId } = useSelectedRun();
  const run = useRun(runId);
  const ents = useEntities(runId);
  const admin = useIsAdmin();
  const { authOn } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const kind = (params.get("view") as Kind) || "class";
  const key = params.get("key") || "";
  const [sel, setSel] = useState<Item | null>(null);
  const [histOpen, setHistOpen] = useState(false);
  const [expOpen, setExpOpen] = useState(false);
  const [resolveOpen, setResolveOpen] = useState(false);
  const [pubOpen, setPubOpen] = useState(false);

  const setView = (k: Kind, ky = "") => {
    const p = new URLSearchParams(params);
    p.set("view", k);
    ky ? p.set("key", ky) : p.delete("key");
    setParams(p, { replace: true });
  };

  const options = useMemo(() => {
    const e = ents.data;
    if (!e) return [];
    if (kind === "class") return e.class.map((c) => ({ id: c.id, label: c.name, hint: c.home_room ? `room ${c.home_room}` : "" }));
    if (kind === "faculty") return e.faculty.map((f) => ({ id: f.id, label: f.name, hint: `${f.hours} h` }));
    return (kind === "lab" ? e.lab : e.room).map((r) => ({ id: r.id, label: r.name, hint: `${r.capacity} seats, ${r.hours} h` }));
  }, [ents.data, kind]);

  useEffect(() => {
    if (options.length && !options.some((o) => o.id === key)) setView(kind, options[0].id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [options, key, kind]);

  const view = useView(runId, kind, key);
  const conflicts = useQuery({
    queryKey: ["conflicts", runId],
    queryFn: () => api<{ violations: Violation[] }>(`/api/conflicts?run_id=${runId}`),
    enabled: runId != null,
  });
  const bad = useMemo(() => {
    const s = new Set<number>();
    for (const v of conflicts.data?.violations || []) {
      if (v.sid != null) s.add(v.sid);
      v.sids?.forEach((x) => s.add(x));
    }
    return s;
  }, [conflicts.data]);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["view", runId] });
    qc.invalidateQueries({ queryKey: ["conflicts", runId] });
    qc.invalidateQueries({ queryKey: ["run", runId] });
    qc.invalidateQueries({ queryKey: ["history", runId] });
  };

  const move = useMutation({
    mutationFn: (b: { sid: number; day?: string; hour?: number; room?: string; locked?: boolean }) =>
      api<{ ok: boolean; conflicts: Record<string, Violation[]> }>(`/api/placement/${runId}/${b.sid}`, {
        method: "PATCH", json: { day: b.day, hour: b.hour, room: b.room, locked: b.locked } }),
    onSuccess: (r) => {
      const c = Object.entries(r.conflicts);
      if (!c.length) toast("ok", "Saved. Every rule is still met.");
      else toast("bad", `Saved, but it breaks ${c.length === 1 ? "a rule" : c.length + " rules"}: ${c.map(([, v]) => v[0].msg).join("; ")}. Undo, move it again, or re-solve.`);
      refresh();
    },
    onError: (e: Error) => toast("bad", e.message),
  });
  const lockAll = useMutation({
    mutationFn: (b: { sids: number[]; locked: boolean }) => api<{ changed: number }>(`/api/runs/${runId}/lock`, { method: "POST", json: b }),
    onSuccess: (r, b) => { toast("ok", b.locked ? `Locked ${r.changed} session${r.changed === 1 ? "" : "s"}. A re-solve keeps them where they are.` : `Unlocked ${r.changed} session${r.changed === 1 ? "" : "s"}.`); refresh(); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const undo = useMutation({
    mutationFn: () => api(`/api/runs/${runId}/undo`, { method: "POST" }),
    onSuccess: () => { toast("info", "Last edit undone."); refresh(); },
    onError: (e: Error) => toast("bad", e.message),
  });

  if (runId == null)
    return (
      <>
        <PageHead title="Timetables" />
        <Empty title="No timetable yet" action={<Link to="/generate"><Button variant="primary">Generate one</Button></Link>}>
          Upload the three workbooks and generate. Every class, faculty member, lab and classroom gets its own timetable here.
        </Empty>
      </>
    );

  const v = view.data;
  const locked = v?.items.filter((i) => i.locked).length ?? 0;
  const calendar = async () => {
    try {
      await downloadText(`/api/ical?run_id=${runId}&kind=${kind}&key=${encodeURIComponent(key)}`,
        (options.find((o) => o.id === key)?.label || "timetable").replace(/[^A-Za-z0-9]+/g, "_") + ".ics", "text/calendar");
    } catch (e: any) {
      toast("bad", e.message.includes("term_start") ? "Set the term start date on the Generate page first." : e.message);
    }
  };

  return (
    <>
      <PageHead title="Timetables" lead={admin ? "Drag a session to move it. Every rule is checked as soon as you drop it." : undefined}>
        {admin && <Button onClick={() => undo.mutate()} disabled={undo.isPending}><RotateCcw size={15} />Undo</Button>}
        <Button onClick={() => setHistOpen(true)}><History size={15} />History</Button>
        <Button onClick={calendar}><CalendarPlus size={15} />Calendar</Button>
        <div className="relative">
          <Button onClick={() => setExpOpen((o) => !o)} aria-expanded={expOpen}><Download size={15} />Export</Button>
          {expOpen && (
            <div className="absolute right-0 top-11 z-30 w-56 overflow-hidden rounded-lg border border-grid-strong bg-sheet py-1 shadow-[0_16px_40px_-16px_rgba(10,25,60,.5)]"
              onMouseLeave={() => setExpOpen(false)}>
              {EXPORTS.map(([k, l]) => (
                <button key={k} onClick={() => { setExpOpen(false); download(`/api/export?run_id=${runId}&kind=${k}`, authOn).catch((e) => toast("bad", e.message)); }}
                  className="block w-full px-4 py-2 text-left text-sm hover:bg-paper">{l}</button>
              ))}
              {admin && (
                <button onClick={async () => {
                  setExpOpen(false);
                  try {
                    const data = await api("/api/m/export");
                    const el = document.createElement("a");
                    el.href = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: "application/json" }));
                    el.download = "raiden.json"; el.click();
                    toast("ok", "raiden.json saved. Put it in the docs folder of your raiden repo and push — phones update in a few minutes.");
                  } catch (e: any) { toast("bad", e.message); }
                }} className="block w-full border-t border-grid px-4 py-2 text-left text-sm hover:bg-paper">RAIDEN app data (raiden.json)</button>
              )}
            </div>
          )}
        </div>
        {admin && (
          <Button onClick={() => setResolveOpen(true)}
            title="Generate again: locked sessions stay where they are, everything else changes as little as possible">
            <Wand2 size={15} />Re-solve
          </Button>
        )}
        {admin && (
          <Button variant="primary" onClick={() => setPubOpen(true)} title="Make this the timetable faculty and students see">
            <Send size={15} />{run.data?.published_at ? "Published" : "Publish"}
          </Button>
        )}
      </PageHead>
      {admin && runId != null && <ResolveDrawer open={resolveOpen} onClose={() => setResolveOpen(false)} runId={runId} />}
      {admin && runId != null && <PublishDrawer open={pubOpen} onClose={() => setPubOpen(false)} runId={runId} />}

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmented label="Timetable type" value={kind} onChange={(k) => setView(k)}
          options={[{ value: "class", label: "Class" }, { value: "faculty", label: "Faculty" }, { value: "lab", label: "Lab" }, { value: "room", label: "Classroom" }]} />
        <Picker label="Choose which timetable" value={key} options={options} onChange={(k) => setView(kind, k)}
          placeholder={kind === "class" ? "Find a division" : kind === "faculty" ? "Find a faculty member" : "Find a room"} />
      </div>

      {v && (
        <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
          <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm text-ink-2">
            {v.subtitle.split(" · ").map((s) => <span key={s}>{s}</span>)}
            <span>{v.hours} hours a week</span>
            {locked > 0 && <span className="flex items-center gap-1"><Lock size={13} />{locked} locked</span>}
            {admin && kind === "class" && v.items.length > 0 && (
              <Button size="sm" disabled={lockAll.isPending}
                title={locked === v.items.length ? "Let a re-solve move this class again" : "Keep this whole class exactly as it is when you re-solve"}
                onClick={() => lockAll.mutate({ sids: v.items.map((i) => i.sid), locked: locked !== v.items.length })}>
                {locked === v.items.length ? <><Unlock size={14} />Unlock this class</> : <><Lock size={14} />Lock this class</>}
              </Button>
            )}
          </div>
          <Legend />
        </div>
      )}
      {view.isLoading || !v ? <Spinner label="Drawing the timetable" /> : (
        <>
        <div className="md:hidden"><DayView view={v} mode={kind} /></div>
        <div className="max-md:hidden">
        <Board view={v} mode={kind} editable={admin && !move.isPending} conflicts={bad} onSelect={setSel}
          hintsFor={admin ? (sid) => api<{ slots: [number, number][] }>(`/api/runs/${runId}/free-slots/${sid}`).then((r) => r.slots.map(([d, t]) => [d, v.start_hour + t] as [number, number])) : undefined}
          onMove={(sid, d, hour) => move.mutate({ sid, day: v.days[d], hour })} />
        </div>
        </>
      )}
      {run.data?.stats?.stopped_early && (
        <p className="mt-3 text-sm text-warn">This run was stopped early, so its timetable is valid but not as polished as a full run.</p>
      )}

      <SessionDrawer item={sel} view={v} admin={admin} onClose={() => setSel(null)} rooms={ents.data} onPick={setSel}
        onSave={(b) => move.mutate(b, { onSuccess: () => setSel(null) })} saving={move.isPending} />
      <HistoryDrawer open={histOpen} onClose={() => setHistOpen(false)} runId={runId} />
    </>
  );
}

function SessionDrawer({ item, view, admin, onClose, onSave, saving, rooms, onPick }: {
  item: Item | null; onPick: (i: Item) => void; view?: { days: string[]; start_hour: number; slots: number }; admin: boolean; onClose: () => void;
  onSave: (b: { sid: number; day?: string; hour?: number; room?: string; locked?: boolean }) => void; saving: boolean;
  rooms?: { lab: { id: string; capacity: number }[]; room: { id: string; capacity: number }[] };
}) {
  const [day, setDay] = useState("");
  const [hour, setHour] = useState(0);
  const [room, setRoom] = useState("");
  useEffect(() => {
    if (item && view) { setDay(view.days[item.day]); setHour(view.start_hour + item.start); setRoom(item.room || ""); }
  }, [item, view]);
  if (!item || !view) return <Drawer open={false} onClose={onClose} title="">{null}</Drawer>;
  if (item.members) return (
    <Drawer open onClose={onClose} title={item.course}>
      <p className="mb-4 text-sm text-ink-2">
        {view.days[item.day]}, {view.start_hour + item.start}:00 to {view.start_hour + item.start + item.dur}:00. Each student attends the one option they chose; the options run side by side.
      </p>
      <ul className="divide-y divide-grid">
        {item.members.map((m) => (
          <li key={m.sid}>
            <button onClick={() => onPick(m)} className="flex w-full items-baseline justify-between gap-3 py-3 text-left hover:text-signal">
              <span><span className="font-medium">{m.course}</span>
                {m.group.replace(/\s*\[.*\]$/, "") !== m.course && <span className="block text-xs text-ink-3">{m.group.replace(/\s*\[.*\]$/, "").replace(m.course, "").trim()}</span>}</span>
              <span className="shrink-0 text-sm text-ink-2">{m.tba ? "Faculty TBA" : m.faculty}, {m.room}</span>
            </button>
          </li>
        ))}
      </ul>
      {admin && <p className="mt-3 text-xs text-ink-3">Choose an option to move or lock it on its own.</p>}
    </Drawer>
  );
  const hours = Array.from({ length: view.slots - item.dur + 1 }, (_, i) => view.start_hour + i);
  const roomList = item.type === "LAB" ? rooms?.lab : rooms?.room;
  const changed = day !== view.days[item.day] || hour !== view.start_hour + item.start || room !== (item.room || "");
  const row = (k: string, v: string) => (
    <div className="flex justify-between gap-4 border-b border-grid py-2 text-sm"><span className="text-ink-3">{k}</span><span className="text-right">{v}</span></div>
  );
  return (
    <Drawer open={!!item} onClose={onClose} title={item.course}>
      <div className="mb-5">
        {row("Type", `${KIND_LABEL[item.type]}, ${item.dur} hour${item.dur > 1 ? "s" : ""}`)}
        {row("Who attends", item.group.replace(/\s*\[(.*)\]$/, " ($1)"))}
        {row("Faculty", item.tba ? "To be assigned" : item.faculty)}
        {row("When", `${view.days[item.day]}, ${view.start_hour + item.start}:00 to ${view.start_hour + item.start + item.dur}:00`)}
        {row("Room", item.room || "none")}
        {item.elective && row("Elective", `${item.elective} (runs alongside the other options)`)}
      </div>
      {admin ? (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onSave({ sid: item.sid, day, hour, room: room !== (item.room || "") ? room : undefined }); }}>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Day"><Select value={day} onChange={(e) => setDay(e.target.value)}>{view.days.map((d) => <option key={d}>{d}</option>)}</Select></Field>
            <Field label="Starts at"><Select value={hour} onChange={(e) => setHour(+e.target.value)}>{hours.map((h) => <option key={h} value={h}>{h}:00</option>)}</Select></Field>
          </div>
          <Field label="Room" hint={item.type === "LAB" ? "Any lab of the right kind and size" : "Leave as is to keep it, or pick another classroom"}>
            <Input list="room-list" value={room} onChange={(e) => setRoom(e.target.value)} />
            <datalist id="room-list">{roomList?.map((r) => <option key={r.id} value={r.id}>{r.capacity} seats</option>)}</datalist>
          </Field>
          <div className="flex flex-wrap gap-2 pt-2">
            <Button type="submit" variant="primary" disabled={!changed || saving}>Move session</Button>
            <Button type="button" onClick={() => onSave({ sid: item.sid, locked: !item.locked })} disabled={saving}>
              {item.locked ? <><Unlock size={15} />Unlock</> : <><Lock size={15} />Lock in place</>}
            </Button>
          </div>
          <p className="text-xs text-ink-3">Moved sessions are locked automatically, so a re-solve keeps them where you put them.</p>
        </form>
      ) : <p className="text-sm text-ink-3">Only admins can move sessions.</p>}
    </Drawer>
  );
}

function HistoryDrawer({ open, onClose, runId }: { open: boolean; onClose: () => void; runId: number }) {
  const h = useQuery({
    queryKey: ["history", runId], enabled: open,
    queryFn: () => api<{ id: number; session: string; from: string; to: string; user: string; at: string; undone: boolean }[]>(`/api/runs/${runId}/history`),
  });
  return (
    <Drawer open={open} onClose={onClose} title={`Edits to run ${runId}`} width={520}>
      {h.isLoading ? <Spinner /> : !h.data?.length ? <p className="text-sm text-ink-3">No hand edits yet. Drag a session on the board to make one.</p> : (
        <ol className="space-y-3">
          {h.data.map((e) => (
            <li key={e.id} className={`rounded-lg border border-grid p-3 text-sm ${e.undone ? "opacity-50" : ""}`}>
              <div className="font-medium">{e.session}</div>
              <div className="mt-1 text-ink-2">{e.from} <span className="text-ink-3">to</span> {e.to}</div>
              <div className="mt-1 text-xs text-ink-3">{e.user || "local"}, {new Date(e.at).toLocaleString()}{e.undone ? ", undone" : ""}</div>
            </li>
          ))}
        </ol>
      )}
    </Drawer>
  );
}

function ResolveDrawer({ open, onClose, runId }: { open: boolean; onClose: () => void; runId: number }) {
  const toast = useToast();
  const qc = useQueryClient();
  const scopes = useQuery({ queryKey: ["scopes", runId], queryFn: () => api<{ programme: string; classes: string[] }[]>(`/api/runs/${runId}/scopes`), enabled: open });
  const [mode, setMode] = useState<"all" | "some">("all");
  const [pick, setPick] = useState<Set<string>>(new Set());
  const [limit, setLimit] = useState(180);
  const toggle = (k: string) => setPick((p) => { const n = new Set(p); n.has(k) ? n.delete(k) : n.add(k); return n; });
  const go = useMutation({
    mutationFn: () => api<{ id: number }>(`/api/runs/${runId}/resolve`, { method: "POST", json: { only: mode === "some" ? [...pick] : [], time_limit: limit } }),
    onSuccess: (r) => {
      toast("info", mode === "some" ? `Regenerating ${[...pick].join(", ")} as run ${r.id}. Everything else stays exactly where it is.`
        : `Re-solving as run ${r.id}. Locked sessions stay put; the rest changes as little as possible.`);
      qc.invalidateQueries({ queryKey: ["runs"] }); onClose();
    },
    onError: (e: Error) => toast("bad", e.message),
  });
  return (
    <Drawer open={open} onClose={onClose} title="Re-solve" width={520}>
      <div className="space-y-5">
        <Segmented label="What to regenerate" value={mode} onChange={setMode}
          options={[{ value: "all", label: "Everything not locked" }, { value: "some", label: "Only some programmes" }]} />
        <p className="text-sm text-ink-2">{mode === "all"
          ? "Locked sessions stay where they are. Everything else may move, but as little as possible."
          : "Only the programmes or classes you tick are rebuilt. Every other class keeps its exact slots and rooms, so their timetables don't change at all."}</p>
        {mode === "some" && (
          scopes.isLoading ? <Spinner /> : (
            <div className="max-h-[52vh] space-y-3 overflow-y-auto pr-1">
              {(scopes.data || []).map((g) => (
                <div key={g.programme} className="rounded-md border border-grid p-3">
                  <label className="flex items-center gap-2 text-sm font-semibold">
                    <input type="checkbox" checked={pick.has(g.programme)} onChange={() => toggle(g.programme)} className="size-4 accent-[var(--acc)]" />{g.programme}
                    <span className="font-normal text-ink-3">(whole programme)</span>
                  </label>
                  <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 pl-6">
                    {g.classes.map((c) => (
                      <label key={c} className="flex items-center gap-1.5 text-sm text-ink-2">
                        <input type="checkbox" disabled={pick.has(g.programme)} checked={pick.has(g.programme) || pick.has(c)} onChange={() => toggle(c)} className="size-4 accent-[var(--acc)]" />
                        {c.replace(g.programme + " ", "")}
                      </label>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )
        )}
        <Field label={`Time to search: ${limit < 120 ? limit + " s" : Math.round(limit / 6) / 10 + " min"}`}
          hint={mode === "some" ? "A few programmes usually settle within a minute." : "It stops earlier by itself once it stops improving."}>
          <input type="range" min={30} max={900} step={30} value={limit} onChange={(e) => setLimit(+e.target.value)} className="w-full accent-[var(--signal)]" />
        </Field>
        <Button variant="primary" onClick={() => go.mutate()} disabled={go.isPending || (mode === "some" && !pick.size)}>
          <Wand2 size={15} />{mode === "some" ? `Regenerate ${pick.size || ""} selected` : "Re-solve"}
        </Button>
      </div>
    </Drawer>
  );
}

function PublishDrawer({ open, onClose, runId }: { open: boolean; onClose: () => void; runId: number }) {
  const toast = useToast();
  const qc = useQueryClient();
  const run = useRun(runId);
  const mail = useQuery({ queryKey: ["mail"], queryFn: () => api<{ configured: boolean }>("/api/mail"), enabled: open });
  const users = useQuery({ queryKey: ["users"], queryFn: () => api<{ email: string | null; notify: boolean }[]>("/api/users"), enabled: open, retry: false });
  const [notifyAll, setNotify] = useState(true);
  const [msg, setMsg] = useState("");
  const r = run.data;
  const broken = r?.rules?.reduce((a, x) => a + x.violations, 0) ?? 0;
  const reach = (users.data || []).filter((u) => u.email && u.notify).length;
  const pub = useMutation({
    mutationFn: (force: boolean) => api<{ message: string }>(`/api/runs/${runId}/publish`, { method: "POST", json: { notify: notifyAll, message: msg, force } }),
    onSuccess: (x) => { toast("ok", x.message); qc.invalidateQueries({ queryKey: ["runs"] }); qc.invalidateQueries({ queryKey: ["run", runId] }); onClose(); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const unpub = useMutation({
    mutationFn: () => api(`/api/runs/${runId}/unpublish`, { method: "POST" }),
    onSuccess: () => { toast("info", "No longer published. Faculty and students see nothing until you publish again."); qc.invalidateQueries({ queryKey: ["runs"] }); qc.invalidateQueries({ queryKey: ["run", runId] }); onClose(); },
  });
  return (
    <Drawer open={open} onClose={onClose} title={`Publish run ${runId}`} width={480}>
      <div className="space-y-5">
        {r?.published_at && <p className="rounded-md border border-ok/40 bg-ok/10 px-3 py-2 text-sm">Published {new Date(r.published_at).toLocaleString()}{r.published_by ? ` by ${r.published_by}` : ""}. Publishing again re-sends the emails.</p>}
        <p className="text-sm text-ink-2">Faculty and students only ever see the published timetable. Publishing this run replaces whatever was published before.</p>
        {broken > 0 && <p className="text-sm text-bad">This run breaks {broken} rule{broken === 1 ? "" : "s"}. Fix them first, or publish anyway.</p>}
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={notifyAll} onChange={(e) => setNotify(e.target.checked)} className="size-4 accent-[var(--acc)]" />
          Email everyone ({reach} with an address)
        </label>
        {notifyAll && mail.data && !mail.data.configured && <p className="text-sm text-warn">Email isn't set up yet (Settings → Email), so nobody will be emailed.</p>}
        {notifyAll && (
          <Field label="Message (optional)" hint="Added to every email.">
            <textarea value={msg} onChange={(e) => setMsg(e.target.value)} rows={3} maxLength={2000}
              className="w-full rounded-md border border-grid-strong bg-sheet px-3 py-2 text-sm focus:border-signal focus:outline-none" placeholder="Timetable for the odd term. Classes start Monday 20 July." />
          </Field>
        )}
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => pub.mutate(broken > 0)} disabled={pub.isPending}><Send size={15} />{broken > 0 ? "Publish anyway" : "Publish"}</Button>
          {r?.published_at && <Button variant="danger" onClick={() => unpub.mutate()}>Unpublish</Button>}
        </div>
      </div>
    </Drawer>
  );
}
