import clsx from "clsx";
import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Clock, Search } from "lucide-react";
import { api } from "../lib/api";
import { useAuth, useSelectedRun } from "../lib/app";
import { Drawer, Empty, Input, PageHead, Segmented, Sheet, Spinner } from "../components/ui";

type Status = "free" | "busy" | "unavailable";
type Teach = { course: string; kind: string; group: string; room: string | null; from: number; until: number };
type Row = {
  name: string; designation: string; hod: boolean; status: Status; now: Teach | null; next: (Teach & { hour: number }) | null;
  free_today: number; busy_today: number; week_hours: number; grid: Status[][];
};
type Resp = { run_id: number; published: boolean; days: string[]; start_hour: number; end_hour: number; day: string; hour: number;
  counts: Record<Status, number>; faculty: Row[] };

const KIND: Record<string, string> = { TH: "Lecture", LAB: "Lab", TUT: "Tutorial" };
const LABEL: Record<Status, string> = { free: "Free", busy: "In class", unavailable: "Unavailable" };
const CELL: Record<Status, string> = { free: "bg-ok/15 border-ok/30", busy: "bg-signal/80 border-signal", unavailable: "bg-ink-3/25 border-ink-3/30" };
const DOT: Record<Status, string> = { free: "bg-ok", busy: "bg-signal", unavailable: "bg-ink-3" };

/** the current teaching day and hour, when the college is open right now */
function nowSlot(days: string[], start: number, end: number) {
  const d = new Date(), name = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][d.getDay()], h = d.getHours();
  return days.includes(name) && h >= start && h < end ? { day: name, hour: h } : null;
}

function StatusPill({ s }: { s: Status }) {
  return (
    <span className={clsx("inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[12px] font-semibold",
      s === "free" && "bg-ok/12 text-ok", s === "busy" && "bg-signal/12 text-signal", s === "unavailable" && "bg-ink-3/15 text-ink-2")}>
      <span className={clsx("size-1.5 rounded-full", DOT[s])} />{LABEL[s]}
    </span>
  );
}

function WeekGrid({ r, days, start, day, hour }: { r: Row; days: string[]; start: number; day: string; hour: number }) {
  const hours = r.grid[0]?.map((_, k) => start + k) || [];
  return (
    <div className="overflow-x-auto">
      <table className="border-separate border-spacing-1 text-[11px]">
        <thead><tr><th />{hours.map((h) => <th key={h} className="mono px-0.5 font-normal text-ink-3">{h}</th>)}</tr></thead>
        <tbody>
          {r.grid.map((row, d) => (
            <tr key={d}>
              <th className={clsx("pr-1 text-left font-semibold", days[d] === day ? "text-signal" : "text-ink-2")}>{days[d]}</th>
              {row.map((s, k) => (
                <td key={k} title={`${days[d]} ${start + k}:00 — ${LABEL[s]}`}
                  className={clsx("size-6 rounded-md border", CELL[s], days[d] === day && start + k === hour && "ring-2 ring-ink ring-offset-1 ring-offset-sheet")} />
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Staff() {
  const { me, authOn } = useAuth();
  const { id: runId } = useSelectedRun();
  const [slot, setSlot] = useState<{ day: string; hour: number } | null>(null);
  const [show, setShow] = useState<"all" | Status>("all");
  const [group, setGroup] = useState<"all" | "hod">("all");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Row | null>(null);
  const params = new URLSearchParams();
  if (runId != null && (!authOn || me?.role === "admin")) params.set("run_id", String(runId));
  if (slot) { params.set("day", slot.day); params.set("hour", String(slot.hour)); }
  const res = useQuery({
    queryKey: ["faculty-status", runId, slot?.day, slot?.hour],
    queryFn: () => api<Resp>(`/api/faculty-status?${params}`),
    placeholderData: (p) => p, retry: false,
  });
  const data = res.data;
  // start on the current day and hour when the college is open
  useEffect(() => {
    if (data && !slot) setSlot(nowSlot(data.days, data.start_hour, data.end_hour) || { day: data.days[0], hour: data.start_hour });
  }, [data]); // eslint-disable-line
  const pool = useMemo(() => (data?.faculty || []).filter((f) => group === "all" || f.hod), [data, group]);
  const counts = useMemo(() => ({ free: 0, busy: 0, unavailable: 0, ...pool.reduce((a, f) => ({ ...a, [f.status]: (a[f.status] || 0) + 1 }), {} as Record<string, number>) }), [pool]);
  const list = useMemo(() => pool
    .filter((f) => show === "all" || f.status === show)
    .filter((f) => !q || f.name.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => ({ free: 0, busy: 1, unavailable: 2 }[a.status] - { free: 0, busy: 1, unavailable: 2 }[b.status]) || a.name.localeCompare(b.name)),
  [pool, show, q]);

  if (res.isError) return <Empty title="No timetable to show">{String((res.error as Error).message)}. You'll see every teacher's status here once a timetable is published.</Empty>;
  if (!data) return <Spinner />;
  const hours = Array.from({ length: data.end_hour - data.start_hour }, (_, k) => data.start_hour + k);
  const live = nowSlot(data.days, data.start_hour, data.end_hour);
  const isNow = live && slot && live.day === slot.day && live.hour === slot.hour;
  const total = pool.length;
  const nHod = data.faculty.filter((f) => f.hod).length;

  return (
    <div>
      <PageHead title="Faculty status"
        lead={<>Who is free and who is in class, for any hour of the week. {data.published ? "From the published timetable" : `From run ${data.run_id} (not published)`}.</>} />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmented label="Whose status" value={group} onChange={setGroup}
          options={[{ value: "all", label: `All teachers (${data.faculty.length})` }, { value: "hod", label: `HODs only (${nHod})` }]} />
        {group === "hod" && !nHod && <span className="text-sm text-ink-3">No one is marked as HOD yet. The admin can mark HODs under Data → Faculty.</span>}
      </div>

      <Sheet className="mb-5" title="When" aside={live && (
        <button onClick={() => setSlot(live)} className={clsx("flex items-center gap-1.5 rounded-full border px-3 py-1 text-[13px] font-medium",
          isNow ? "border-signal bg-signal/10 text-signal" : "border-grid-strong text-ink-2 hover:text-ink")}>
          <Clock size={13} />Right now
        </button>
      )}>
        <div className="flex flex-col gap-3">
          <Segmented label="Day" value={data.day} onChange={(d) => setSlot({ day: d, hour: data.hour })}
            options={data.days.map((d) => ({ value: d, label: d }))} />
          <div className="flex flex-wrap gap-1" role="radiogroup" aria-label="Hour">
            {hours.map((h) => (
              <button key={h} role="radio" aria-checked={h === data.hour} onClick={() => setSlot({ day: data.day, hour: h })}
                className={clsx("mono h-8 min-w-[56px] rounded-full border px-2 text-[12px] transition-colors",
                  h === data.hour ? "shine border-transparent font-semibold" : "border-grid-strong bg-sheet text-ink-2 hover:text-ink")}>
                {h}:00
              </button>
            ))}
          </div>
        </div>
      </Sheet>

      {/* counts: click one to filter the list */}
      <div className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {([["all", group === "hod" ? "HODs" : "Teachers", total], ["free", "Free", counts.free], ["busy", "In class", counts.busy],
          ["unavailable", "Unavailable", counts.unavailable]] as const).map(([k, label, n]) => (
          <button key={k} onClick={() => setShow(k)} aria-pressed={show === k}
            className={clsx("lit flex flex-col items-start gap-1 border bg-sheet px-5 py-4 text-left transition-colors",
              show === k ? "border-signal" : "border-grid hover:border-grid-strong")}>
            <span className="label flex items-center gap-1.5">{k !== "all" && <span className={clsx("size-2 rounded-full", DOT[k])} />}{label}</span>
            <span className="display text-[40px] leading-none">{n}</span>
            {k !== "all" && <span className="text-[12px] text-ink-3">{total ? Math.round((n / total) * 100) : 0}% of {group === "hod" ? "HODs" : "staff"}</span>}
          </button>
        ))}
      </div>

      <Sheet pad={false} title={`${data.day} ${data.hour}:00–${data.hour + 1}:00`} aside={
        <label className="relative w-[min(280px,100%)]">
          <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-3" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search a teacher" className="h-9 w-full pl-8" aria-label="Search a teacher" />
        </label>
      }>
        {!list.length ? <p className="px-5 py-8 text-sm text-ink-3">No one matches.</p> : (
          <ul className="grid gap-px bg-grid sm:grid-cols-2 xl:grid-cols-3">
            {list.map((f) => (
              <li key={f.name}>
                <button onClick={() => setOpen(f)} className="flex h-full w-full flex-col gap-2 bg-sheet px-5 py-4 text-left hover:bg-sheet-2">
                  <div className="flex w-full items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5"><span className="truncate font-semibold">{f.name}</span>
                        {f.hod && <span className="mono shrink-0 rounded-full bg-ink px-1.5 py-px text-[10px] font-semibold text-sheet">HOD</span>}</div>
                      {f.designation && <div className="truncate text-[12px] text-ink-3">{f.designation}</div>}
                    </div>
                    <StatusPill s={f.status} />
                  </div>
                  <div className="text-[13px] text-ink-2">
                    {f.now ? <><b className="text-ink">{f.now.course}</b> · {KIND[f.now.kind] || f.now.kind} · {f.now.group}<br />
                      {f.now.room || "no room"} · until {f.now.until}:00</>
                      : f.next ? <>Next: {f.next.course} at {f.next.hour}:00{f.next.room ? ` in ${f.next.room}` : ""}</>
                      : <>No more classes on {data.day}</>}
                  </div>
                  {/* the day at a glance */}
                  <div className="flex w-full gap-0.5" aria-hidden>
                    {f.grid[data.days.indexOf(data.day)].map((s, k) => (
                      <span key={k} className={clsx("h-1.5 flex-1 rounded-full", s === "busy" ? "bg-signal" : s === "unavailable" ? "bg-ink-3/40" : "bg-ok/30",
                        data.start_hour + k === data.hour && "outline outline-1 outline-offset-1 outline-ink")} />
                    ))}
                  </div>
                  <div className="mono text-[11px] text-ink-3">{f.free_today} h free · {f.busy_today} h teaching today · {f.week_hours} h a week</div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Sheet>

      <Drawer open={!!open} onClose={() => setOpen(null)} width={560} title={open?.name}>
        {open && (
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-2 text-sm text-ink-2">
              <StatusPill s={open.status} />{open.hod && <span className="mono rounded-full bg-ink px-2 py-0.5 text-[11px] font-semibold text-sheet">HOD</span>}<span>{data.day} {data.hour}:00</span>{open.designation && <span>· {open.designation}</span>}
            </div>
            <WeekGrid r={open} days={data.days} start={data.start_hour} day={data.day} hour={data.hour} />
            <div className="flex flex-wrap gap-4 text-[12px] text-ink-2">
              {(["free", "busy", "unavailable"] as Status[]).map((s) => (
                <span key={s} className="flex items-center gap-1.5"><span className={clsx("size-3 rounded border", CELL[s])} />{LABEL[s]}</span>
              ))}
            </div>
            <p className="text-sm text-ink-2">{open.week_hours} teaching hours a week. Unavailable hours come from the availability sheet or fixes made by the admin.</p>
          </div>
        )}
      </Drawer>
    </div>
  );
}
