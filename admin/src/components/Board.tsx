import clsx from "clsx";
import { useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { DndContext, DragEndEvent, DragOverlay, DragStartEvent, PointerSensor, KeyboardSensor, useDraggable, useDroppable, useSensor, useSensors } from "@dnd-kit/core";
import { AlertTriangle, Lock } from "lucide-react";
import { Item, View } from "../lib/api";

const ROW = 72; // px per hour

const TONE: Record<Item["kind"], string> = {
  TH: "bg-lec-bg before:bg-lec",
  LAB: "bg-lab-bg before:bg-lab",
  TUT: "bg-tut-bg before:bg-tut",
  EL: "bg-ele-bg before:bg-ele",
};
export const KIND_LABEL: Record<Item["type"], string> = { TH: "Lecture", LAB: "Lab", TUT: "Tutorial" };

type Placed = Item & { lane: number; lanes: number };

/** in a class timetable, options of one elective running at the same time form one block */
function mergeElectives(items: Item[]): Item[] {
  const groups = new Map<string, Item[]>();
  const rest: Item[] = [];
  for (const it of items) {
    if (it.kind !== "EL") { rest.push(it); continue; }
    const k = `${it.day}-${it.start}-${it.dur}-${it.elective}`;
    groups.set(k, [...(groups.get(k) || []), it]);
  }
  for (const g of groups.values()) {
    if (g.length === 1) { rest.push(g[0]); continue; }
    rest.push({ ...g[0], course: `${g[0].elective} electives`, members: g, locked: g.every((x) => x.locked) });
  }
  return rest;
}

/** parallel sessions (batches, elective options) share the column in lanes */
function lay(items: Item[], days: number): Placed[][] {
  const out: Placed[][] = Array.from({ length: days }, () => []);
  for (let d = 0; d < days; d++) {
    const list = items.filter((i) => i.day === d).sort((a, b) => a.start - b.start || b.dur - a.dur);
    let cluster: Placed[] = [];
    let end = -1;
    const flush = () => {
      const n = Math.max(1, ...cluster.map((c) => c.lane + 1));
      cluster.forEach((c) => (c.lanes = n));
      out[d].push(...cluster);
      cluster = [];
    };
    for (const it of list) {
      if (it.start >= end && cluster.length) flush();
      const busy = new Set(cluster.filter((c) => c.start + c.dur > it.start).map((c) => c.lane));
      let lane = 0;
      while (busy.has(lane)) lane++;
      cluster.push({ ...it, lane, lanes: 1 });
      end = Math.max(end, it.start + it.dur);
    }
    if (cluster.length) flush();
  }
  return out;
}

function meta(it: Item, mode: string) {
  const who = it.tba ? "Faculty TBA" : it.faculty;
  const grp = it.group.replace(/\s*\[.*\]$/, "");
  const batch = it.text.match(/^(B\d(?:,B\d)*):/)?.[1];
  if (mode === "class") {
    if (it.kind === "EL") return { top: `${it.elective} option`, a: who, b: it.room || "" };
    return { top: batch ? `Batch ${batch.replace(/B/g, "")}` : "", a: who, b: it.room || "" };
  }
  if (mode === "faculty") return { top: it.elective ? `${it.elective} option` : "", a: grp, b: it.room || "" };
  return { top: it.elective ? `${it.elective} option` : "", a: grp, b: who };
}

function Tile({ it, mode, bad, editable, onSelect, overlay }:
  { it: Placed | Item; mode: string; bad: boolean; editable: boolean; onSelect?: (i: Item) => void; overlay?: boolean }) {
  const canDrag = editable && !overlay && !it.members;
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: `s-${it.sid}`, data: it, disabled: !canDrag });
  const a11y = canDrag ? { ...attributes, ...listeners, "aria-roledescription": "movable session" }
    : overlay ? {} : { role: "button", tabIndex: 0 };
  const m = meta(it, mode);
  const lanes = "lanes" in it ? it.lanes : 1;
  const group = it.members;
  const compact = lanes >= 3;
  const style = overlay ? { width: 200, height: it.dur * ROW - 6 } : {
    top: it.start * ROW + 3, height: it.dur * ROW - 6,
    left: `calc(${("lane" in it ? it.lane : 0) * (100 / lanes)}% + 3px)`, width: `calc(${100 / lanes}% - 6px)`,
  };
  return (
    <div ref={overlay ? undefined : setNodeRef} {...a11y}
      aria-label={`${it.course}, ${KIND_LABEL[it.type].toLowerCase()}, ${it.dur} hour${it.dur > 1 ? "s" : ""}${it.locked ? ", locked" : ""}`}
      onClick={() => onSelect?.(it)}
      onKeyDown={(e) => { if (e.key === "Enter") onSelect?.(it); }}
      title={`${it.course}\n${KIND_LABEL[it.type]}, ${it.dur} h\n${it.group}\n${it.tba ? "Faculty TBA" : it.faculty}\n${it.room ?? ""}`}
      style={style}
      className={clsx(
        "group overflow-hidden rounded-[6px] pl-3 pr-2 py-1.5 text-left text-ink",
        "before:absolute before:inset-y-0 before:left-0 before:w-[4px] before:content-['']",
        overlay ? "relative rotate-[-1.5deg] cursor-grabbing shadow-[0_18px_40px_-12px_rgba(10,25,60,.55)]" : "absolute",
        TONE[it.kind],
        canDrag ? "cursor-grab hover:ring-1 hover:ring-ink-3/60" : !overlay && "cursor-pointer hover:ring-1 hover:ring-ink-3/60",
        isDragging && !overlay && "opacity-30",
        bad && "ring-2 ring-bad",
      )}>
      <div className="flex items-start gap-1">
        <div className={clsx("min-w-0 flex-1 font-semibold leading-[1.15]", compact ? "text-[11px] line-clamp-3" : "text-[12.5px] line-clamp-2")}>
          {it.course}
        </div>
        {it.locked && <Lock size={11} className="mt-0.5 shrink-0 text-ink-2" aria-label="locked" />}
        {bad && <AlertTriangle size={12} className="mt-0.5 shrink-0 text-bad" aria-label="breaks a rule" />}
      </div>
      {group ? (
        <ul className="mt-1 space-y-0.5 text-[11px] leading-tight text-ink-2">
          {group.slice(0, it.dur * 3).map((g) => (
            <li key={g.sid} className="flex justify-between gap-2">
              <span className="truncate">{g.course}</span><span className="shrink-0 text-ink-3">{g.room}</span>
            </li>
          ))}
          {group.length > it.dur * 3 && <li className="text-ink-3">and {group.length - it.dur * 3} more</li>}
        </ul>
      ) : !compact && (
        <div className="mt-0.5 space-y-px text-[11px] leading-tight text-ink-2">
          {m.top && <div className="truncate font-medium">{m.top}</div>}
          <div className={clsx("truncate", it.tba && mode !== "lab" && mode !== "room" && "italic")}>{m.a}</div>
          {it.dur > 1 || !m.top ? <div className="truncate">{m.b}</div> : null}
        </div>
      )}
    </div>
  );
}

function Cell({ d, t, blocked, hot, hint }: { d: number; t: number; blocked: boolean; hot: boolean; hint: "ok" | "no" | null }) {
  const { setNodeRef } = useDroppable({ id: `c-${d}-${t}`, data: { d, t } });
  return (
    <div ref={setNodeRef} data-cell={`${d}-${t}`} style={{ top: t * ROW, height: ROW }}
      className={clsx("absolute inset-x-0 border-t border-grid transition-colors",
        blocked && "bg-[repeating-linear-gradient(135deg,transparent_0_6px,var(--grid)_6px_7px)]",
        hint === "ok" && "bg-ok/12", hint === "no" && "bg-ink/[0.04]",
        hot && (hint === "no" ? "bg-bad/15 outline outline-2 -outline-offset-2 outline-bad" : "bg-signal/15 outline outline-2 -outline-offset-2 outline-signal"))}>
      {hint === "ok" && <span className="absolute left-1.5 top-1.5 size-1.5 rounded-full bg-ok" />}
    </div>
  );
}

export function Board({ view, mode, editable, conflicts, onMove, onSelect, hintsFor }: {
  view: View; mode: string; editable: boolean; conflicts: Set<number>;
  onMove: (sid: number, day: number, hour: number) => void; onSelect: (i: Item) => void;
  hintsFor?: (sid: number) => Promise<[number, number][]>;
}) {
  const [hints, setHints] = useState<Set<string> | null>(null);
  const days = view.days.length;
  const laid = useMemo(() => lay(mode === "class" ? mergeElectives(view.items) : view.items, days), [view.items, days, mode]);
  const blocked = useMemo(() => new Set(view.blocked.map(([d, t]) => `${d}-${t}`)), [view.blocked]);
  const [drag, setDrag] = useState<Item | null>(null);
  const [over, setOver] = useState<{ d: number; t: number } | null>(null);
  // pointer drags follow the real cursor: the page zoom (html { zoom }) throws dnd-kit's own positions off,
  // so the slot under the cursor comes from elementsFromPoint and the card is drawn at the cursor
  const [ghost, setGhost] = useState<{ x: number; y: number } | null>(null);
  const pointerDrag = useRef(false);
  const overRef = useRef<{ d: number; t: number } | null>(null);
  const stopTrack = useRef<() => void>(() => {});
  const track = () => {
    const zoom = () => parseFloat(getComputedStyle(document.documentElement).zoom || "1") || 1;
    const move = (e: PointerEvent) => {
      const z = zoom();
      setGhost({ x: e.clientX / z, y: e.clientY / z });
      const cell = document.elementsFromPoint(e.clientX, e.clientY)
        .find((el) => (el as HTMLElement).dataset?.cell) as HTMLElement | undefined;
      const hit = cell ? cell.dataset.cell!.split("-").map(Number) : null;
      const next = hit ? { d: hit[0], t: hit[1] } : null;
      if (next?.d !== overRef.current?.d || next?.t !== overRef.current?.t) {
        overRef.current = next;
        setOver(next);
      }
    };
    window.addEventListener("pointermove", move);
    stopTrack.current = () => window.removeEventListener("pointermove", move);
  };
  const reset = () => {
    stopTrack.current();
    pointerDrag.current = false;
    setDrag(null);
    setOver(null);
    setGhost(null);
    setHints(null);
  };
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }), useSensor(KeyboardSensor));
  const usedDays = useMemo(() => view.days.map((_, d) => view.items.some((i) => i.day === d)), [view]);

  const onStart = (e: DragStartEvent) => {
    const it = e.active.data.current as Item;
    setDrag(it);
    setHints(null);
    overRef.current = null;
    const ev = e.activatorEvent as PointerEvent;
    pointerDrag.current = typeof PointerEvent !== "undefined" && ev instanceof PointerEvent;
    if (pointerDrag.current) {
      const z = parseFloat(getComputedStyle(document.documentElement).zoom || "1") || 1;
      setGhost({ x: ev.clientX / z, y: ev.clientY / z });
      track();
    }
    hintsFor?.(it.sid).then((sl) => {
      // a start is good when the whole session fits there; colour every hour it would cover
      const cover = new Set<string>();
      for (const [d, h] of sl) for (let k = 0; k < it.dur; k++) cover.add(`${d}-${h - view.start_hour + k}`);
      setHints(cover);
    }).catch(() => setHints(null));
  };
  const onEnd = (e: DragEndEvent) => {
    const it = e.active.data.current as Item;
    const target = pointerDrag.current ? overRef.current : (e.over?.data.current as { d: number; t: number } | undefined);
    reset();
    if (!target || (target.d === it.day && target.t === it.start)) return;
    onMove(it.sid, target.d, view.start_hour + target.t);
  };

  return (
    <DndContext sensors={sensors} onDragStart={onStart}
      accessibility={{
        screenReaderInstructions: { draggable: "Press space or enter to pick up the session, arrow keys to move it, space again to drop it, escape to cancel." },
        announcements: {
          onDragStart: ({ active }) => `Picked up ${(active.data.current as Item)?.course}.`,
          onDragOver: ({ over }) => { const o = pointerDrag.current ? overRef.current : (over?.data.current as any); return o ? `Over ${view.days[o.d]} ${view.start_hour + o.t}:00.` : "Not over a time slot."; },
          onDragEnd: ({ active, over }) => { const o = pointerDrag.current ? overRef.current : (over?.data.current as any); return o ? `Dropped ${(active.data.current as Item)?.course} on ${view.days[o.d]} ${view.start_hour + o.t}:00.` : "Not moved."; },
          onDragCancel: () => "Move cancelled.",
        },
      }} onDragEnd={onEnd} onDragCancel={reset}
      onDragOver={(e) => { if (!pointerDrag.current) setOver((e.over?.data.current as any) ?? null); }}>
      <div className="overflow-x-auto rounded-[10px] border border-grid-strong bg-sheet">
        <div className="grid min-w-[880px]" style={{ gridTemplateColumns: `64px repeat(${days}, minmax(140px, 1fr))` }}>
          <div className="sticky top-0 z-[2] border-b border-grid-strong bg-sheet" />
          {view.days.map((d, i) => (
            <div key={d} className={clsx("sticky top-0 z-[2] border-b border-l border-grid-strong bg-sheet px-3 py-2.5",
              !usedDays[i] && "text-ink-3")}>
              <span className="wide text-[14px] font-semibold">{d}</span>
              {!usedDays[i] && <span className="ml-2 text-xs">free</span>}
            </div>
          ))}
          <div className="relative" style={{ height: view.slots * ROW }}>
            {Array.from({ length: view.slots }, (_, t) => (
              <div key={t} className="absolute right-2 -translate-y-1/2 text-[12px] text-ink-3" style={{ top: t * ROW + (t ? 0 : 10) }}>
                {view.start_hour + t}:00
              </div>
            ))}
          </div>
          {laid.map((items, d) => (
            <div key={d} className="graph-fine relative border-l border-grid" style={{ height: view.slots * ROW }}>
              {Array.from({ length: view.slots }, (_, t) => (
                <Cell key={t} d={d} t={t} blocked={blocked.has(`${d}-${t}`)}
                  hot={!!drag && !!over && over.d === d && t >= over.t && t < over.t + drag.dur}
                  hint={drag && hints ? (hints.has(`${d}-${t}`) ? "ok" : "no") : null} />
              ))}
              {items.map((it) => (
                <Tile key={it.sid} it={it} mode={mode} bad={conflicts.has(it.sid)} editable={editable} onSelect={onSelect} />
              ))}
            </div>
          ))}
        </div>
      </div>
      <DragOverlay dropAnimation={null}>
        {drag && !ghost ? <Tile it={drag} mode={mode} bad={false} editable={false} overlay /> : null}
      </DragOverlay>
      {drag && ghost && createPortal(
        <div className="pointer-events-none fixed z-50 -translate-x-4 -translate-y-4 opacity-95"
          style={{ left: ghost.x, top: ghost.y }} aria-hidden>
          <Tile it={drag} mode={mode} bad={false} editable={false} overlay />
        </div>, document.body)}
    </DndContext>
  );
}

export function Legend() {
  const items: [string, string][] = [["Lecture", "bg-lec"], ["Lab", "bg-lab"], ["Tutorial", "bg-tut"], ["Elective option", "bg-ele"]];
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-ink-2">
      {items.map(([l, c]) => (
        <span key={l} className="flex items-center gap-1.5"><span className={clsx("h-3 w-1 rounded-full", c)} />{l}</span>
      ))}
      <span className="flex items-center gap-1.5"><Lock size={12} />Locked</span>
      <span className="flex items-center gap-1.5"><AlertTriangle size={12} className="text-bad" />Breaks a rule</span>
    </div>
  );
}
