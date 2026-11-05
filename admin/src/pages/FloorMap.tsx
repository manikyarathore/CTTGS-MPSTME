import clsx from "clsx";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Clock } from "lucide-react";
import { api, Session } from "../lib/api";
import { useSelectedRun, useSettings } from "../lib/app";
import { theme } from "../lib/theme";
import { Empty, PageHead, Segmented, Sheet, Spinner } from "../components/ui";

const FLOORS: [string, string][] = [["lg", "LG"], ["g", "G"], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4"], ["5", "5"], ["6", "6"], ["7", "7"], ["8", "8"]];
// labels in the floor plans that are lab names rather than room codes
const ALIAS: Record<string, string> = {
  "HARDWARE LAB 1": "HARDWARE LAB 1 (PHYSICS LAB 1)", "HARDWARE LAB 2": "HARDWARE LAB 2 (BEE LAB)",
  "HARDWARE LAB 3": "HARDWARE LAB 3 (ELE N ELECTR. W/S LAB)", "PHYSICS LAB": "PHYSICS LAB 2", "DE LAB": "DIGITAL ELECTRONICS LAB",
  "ES LAB": "EMBEDDED SYSTEMS LAB", "ADVANCE COMMUNICATION LAB": "ADVANCED COMMUNICATION LAB", "ADDITIVE MANUFACTURING LAB": "3D PRINTING LAB",
  "HYDRAULICS LAB": "HYDRAULIC LAB", "SENSOR IOT LAB": "SENSOR/IOT LAB",
};
const norm = (s: string) => s.replace(/[\s.]+/g, ".").replace(/^\.|\.$/g, "").toUpperCase();
const KIND: Record<string, string> = { TH: "Lecture", LAB: "Lab", TUT: "Tutorial" };

type Room = { code: string; kind: string; pool: string; capacity: number; type: string; floor: string; owners: string[] };

export default function FloorMap() {
  const { id: runId } = useSelectedRun();
  const settings = useSettings();
  const sessions = useQuery({ queryKey: ["sessions", runId], queryFn: () => api<Session[]>(`/api/sessions?run_id=${runId}`), enabled: runId != null });
  const rooms = useQuery({ queryKey: ["rooms"], queryFn: () => api<Room[]>("/api/rooms"), retry: false });
  const [floor, setFloor] = useState("4");
  const [dark, setDark] = useState(theme.resolved() === "dark");
  useEffect(() => { const f = () => setDark(theme.resolved() === "dark"); addEventListener("themechange", f); return () => removeEventListener("themechange", f); }, []);
  const days: string[] = settings.data?.days || ["Mon", "Tue", "Wed", "Thu", "Fri"];
  const h0 = settings.data?.start_hour ?? 8, h1 = settings.data?.end_hour ?? 18;
  const now = new Date();
  const today = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][now.getDay()];
  const [day, setDay] = useState(days.includes(today) ? today : "Mon");
  const [hour, setHour] = useState(now.getHours() >= h0 && now.getHours() < h1 ? now.getHours() : 10);
  const [sel, setSel] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const svg = useQuery({ queryKey: ["floor", floor, dark], queryFn: () => fetch(`/static/floors/floor_${floor}_${dark ? "dark" : "light"}.svg`).then((r) => r.text()), staleTime: Infinity });

  const roomBy = useMemo(() => new Map((rooms.data || []).map((r) => [r.code, r])), [rooms.data]);
  const resolve = (label: string) => {
    const up = label.trim().toUpperCase();
    const c = norm(label);
    if (roomBy.has(c)) return c;
    if (roomBy.has(up)) return up;
    return ALIAS[up] && roomBy.has(ALIAS[up]) ? ALIAS[up] : null;
  };
  // what is in each room at the chosen day and hour
  const at = useMemo(() => {
    const m = new Map<string, Session>();
    for (const s of sessions.data || []) {
      if (s.day === day && s.hour != null && s.room && hour >= s.hour && hour < s.hour + s.dur) m.set(s.room, s);
    }
    return m;
  }, [sessions.data, day, hour]);

  const [onFloor, setOnFloor] = useState<string[]>([]);
  useEffect(() => {
    const el = box.current;
    if (!el || !svg.data) return;
    el.innerHTML = svg.data;
    const root = el.querySelector("svg");
    if (root) { root.setAttribute("width", "100%"); root.removeAttribute("height"); root.style.height = "auto"; root.style.maxHeight = "72vh"; }
    const found: string[] = [];
    el.querySelectorAll("text").forEach((t) => {
      const code = resolve(t.id || t.textContent || "");
      const rect = t.parentElement?.querySelector("rect");
      if (!code || !rect) return;
      found.push(code);
      rect.dataset.room = code;
      t.dataset.room = code;
      (rect as SVGElement).style.cursor = "pointer";
      (t as SVGElement).style.cursor = "pointer";
      t.style.pointerEvents = "none";
    });
    // the plan's big "Floor N" block takes the theme's ink colour instead of its own blue
    el.querySelectorAll("rect").forEach((r) => {
      const f = (r.getAttribute("fill") || "").toUpperCase();
      if (!r.dataset.room && f === "#23A6F0") {
        r.style.fill = "var(--ink)";
        r.parentElement?.querySelectorAll("text").forEach((t) => (t.style.fill = "var(--paper)"));
      }
    });
    setOnFloor(found);
    const click = (e: Event) => { const c = (e.target as HTMLElement).closest("[data-room]") as HTMLElement | null; if (c) setSel(c.dataset.room!); };
    el.addEventListener("click", click);
    return () => el.removeEventListener("click", click);
  }, [svg.data, roomBy]); // eslint-disable-line

  // colour the rooms for the chosen slot
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const acc = getComputedStyle(document.documentElement).getPropertyValue("--acc").trim();
    const ok = getComputedStyle(document.documentElement).getPropertyValue("--ok").trim();
    el.querySelectorAll<SVGRectElement>("rect[data-room]").forEach((r) => {
      const code = r.dataset.room!, busy = at.get(code), mine = code === sel;
      r.style.transition = "fill .3s, stroke .3s";
      r.style.fill = busy ? acc : `color-mix(in srgb, ${ok} ${dark ? 22 : 14}%, transparent)`;
      r.style.stroke = mine ? (dark ? "#fff" : "#0d0e12") : busy ? acc : ok;
      r.style.strokeWidth = mine ? "2.5" : "1";
      const t = r.parentElement?.querySelector<SVGTextElement>(`text[data-room]`);
      if (t) t.style.fill = busy ? "#fff" : "";
    });
  }, [at, sel, onFloor, dark]);

  if (runId == null) return (<><PageHead title="Floor map" /><Empty title="No timetable yet">Generate a timetable to see which rooms are in use, floor by floor.</Empty></>);
  const here = onFloor.filter((c, i) => onFloor.indexOf(c) === i);
  const busyHere = here.filter((c) => at.has(c)).length;
  const room = sel ? roomBy.get(sel) : undefined;
  const nowS = sel ? at.get(sel) : undefined;
  const dayList = sel ? (sessions.data || []).filter((s) => s.room === sel && s.day === day).sort((a, b) => a.hour! - b.hour!) : [];
  const hours = Array.from({ length: h1 - h0 }, (_, i) => h0 + i);

  return (
    <>
      <PageHead title="Floor map" lead="Every room, floor by floor. Pick a day and an hour to see what is running where; click a room for its day." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap gap-1 rounded-full border border-grid-strong bg-sheet p-1" role="radiogroup" aria-label="Floor">
          {FLOORS.map(([k, l]) => (
            <button key={k} role="radio" aria-checked={floor === k} onClick={() => { setFloor(k); setSel(null); }}
              className={clsx("h-8 min-w-9 rounded-full px-2.5 text-[13px] font-semibold", floor === k ? "shine" : "text-ink-2 hover:text-ink")}>{l}</button>
          ))}
        </div>
        <Segmented label="Day" value={day} onChange={setDay} options={days.map((d) => ({ value: d, label: d }))} />
      </div>
      <div className="mb-5 flex flex-wrap items-center gap-4 rounded-2xl border border-grid bg-sheet px-4 py-3">
        <Clock size={16} className="text-ink-3" />
        <span className="mono w-14 text-[15px] font-semibold">{hour}:00</span>
        <input type="range" min={h0} max={h1 - 1} value={hour} onChange={(e) => setHour(+e.target.value)} className="min-w-[200px] flex-1 accent-[var(--signal)]" aria-label="Hour" />
        <div className="flex gap-3 text-[12px] text-ink-2">
          <span className="flex items-center gap-1.5"><i className="size-3 rounded-sm bg-signal" />In use</span>
          <span className="flex items-center gap-1.5"><i className="size-3 rounded-sm border border-ok bg-ok/15" />Free</span>
        </div>
      </div>
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(320px,1fr)]">
        <Sheet className="overflow-hidden" pad={false}>
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-grid px-5 py-3">
            <span className="display text-[24px]">Floor {FLOORS.find((f) => f[0] === floor)![1]}</span>
            <span className="text-sm text-ink-2">{here.length ? <><b className="text-ink">{busyHere}</b> of {here.length} rooms in use at {day} {hour}:00</> : "No teaching rooms on this floor"}</span>
          </div>
          <div className={clsx("grid place-items-center p-4 md:p-6", dark ? "bg-[#0b0c10]" : "bg-paper")}>
            {svg.isLoading ? <Spinner label="Drawing the floor" /> : <div ref={box} className="w-full max-w-[560px] [&_svg]:mx-auto" />}
          </div>
        </Sheet>
        <div className="space-y-6">
          {room ? (
            <Sheet title={room.code} aside={<Link to={`/timetables?view=${room.kind === "LAB" ? "lab" : "room"}&key=${encodeURIComponent(room.code)}`} className="flex items-center gap-1 text-sm text-signal">Timetable<ArrowUpRight size={14} /></Link>}>
              <div className="mb-4 flex flex-wrap gap-2 text-[12px]">
                <span className="rounded-full border border-grid-strong px-2.5 py-0.5">{room.kind === "LAB" ? `${room.pool} lab` : room.type || "classroom"}</span>
                <span className="rounded-full border border-grid-strong px-2.5 py-0.5">{room.capacity} seats</span>
                <span className="rounded-full border border-grid-strong px-2.5 py-0.5">{room.owners?.length ? `belongs to ${room.owners.join(", ")}` : "shared"}</span>
              </div>
              <div className={clsx("mb-4 rounded-xl p-4", nowS ? "bg-signal text-white" : "border border-ok/40 bg-ok/10")}>
                <div className="label !text-current opacity-80">{day} {hour}:00</div>
                {nowS ? (<>
                  <div className="wide mt-1 text-[18px]">{nowS.course}</div>
                  <div className="text-sm opacity-90">{KIND[nowS.kind]} · {nowS.group} · {nowS.tba ? "TBA" : nowS.faculty}</div>
                </>) : <div className="wide mt-1 text-[18px]">Free</div>}
              </div>
              <div className="label mb-2">{day}, all day</div>
              {dayList.length ? (
                <ul className="divide-y divide-grid">
                  {dayList.map((s) => (
                    <li key={s.sid} className={clsx("flex gap-3 py-2 text-sm", hour >= s.hour! && hour < s.hour! + s.dur && "font-semibold")}>
                      <span className="mono w-24 shrink-0 text-ink-3">{s.hour}:00–{s.hour! + s.dur}:00</span>
                      <span className="min-w-0"><span className="block truncate">{s.course}</span><span className="block truncate text-xs text-ink-3">{s.group}</span></span>
                    </li>
                  ))}
                </ul>
              ) : <p className="text-sm text-ink-3">Nothing booked on {day}.</p>}
            </Sheet>
          ) : (
            <Sheet title="Pick a room"><p className="text-sm text-ink-2">Click any classroom or lab on the plan to see what runs there through the day, who it belongs to and how big it is.</p></Sheet>
          )}
          <Sheet title={`Through ${day}`}>
            <div className="flex items-end gap-1">
              {hours.map((h) => {
                const n = here.filter((c) => (sessions.data || []).some((s) => s.room === c && s.day === day && h >= s.hour! && h < s.hour! + s.dur)).length;
                return (
                  <button key={h} onClick={() => setHour(h)} className="group flex flex-1 flex-col items-center gap-1" aria-label={`${h}:00, ${n} rooms in use`}>
                    <span className="w-full rounded-t-md bg-grid transition-colors group-hover:bg-grid-strong" style={{ height: 8 + (here.length ? (n / here.length) * 90 : 0) }}>
                      <span className={clsx("block h-full w-full rounded-t-md", h === hour ? "bg-signal" : "bg-ink/70")} style={{ opacity: here.length ? 0.25 + (n / here.length) * 0.75 : 0.2 }} />
                    </span>
                    <span className={clsx("mono text-[10px]", h === hour ? "text-signal" : "text-ink-3")}>{h}</span>
                  </button>
                );
              })}
            </div>
            <p className="mt-3 text-xs text-ink-3">Rooms in use on this floor, hour by hour. Click a bar to jump to that hour.</p>
          </Sheet>
        </div>
      </div>
    </>
  );
}
