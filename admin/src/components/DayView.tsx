import clsx from "clsx";
import { useState } from "react";
import { Lock } from "lucide-react";
import { View } from "../lib/api";

const KIND: Record<string, string> = { TH: "Lecture", LAB: "Lab", TUT: "Tutorial" };
const BAR: Record<string, string> = { TH: "bg-lec", LAB: "bg-lab", TUT: "bg-tut", EL: "bg-ele" };

export function todayIndex(days: string[]) {
  const t = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][new Date().getDay()];
  const i = days.indexOf(t);
  return i >= 0 ? i : 0;
}

/** one day at a time: made for phones, also used as "today" on the My week page */
export function DayView({ view, mode, initial }: { view: View; mode: string; initial?: number }) {
  const [d, setD] = useState(initial ?? todayIndex(view.days));
  const items = view.items.filter((i) => i.day === d).sort((a, b) => a.start - b.start);
  const counts = view.days.map((_, k) => view.items.filter((i) => i.day === k).length);
  // merge parallel elective options into one row
  const rows: typeof items[] = [];
  for (const it of items) {
    const last = rows[rows.length - 1];
    if (last && last[0].start === it.start && it.elective && last[0].elective === it.elective && mode === "class") last.push(it);
    else rows.push([it]);
  }
  return (
    <div>
      <div className="mb-3 flex gap-1 overflow-x-auto [scrollbar-width:none]" role="tablist">
        {view.days.map((day, k) => (
          <button key={day} role="tab" aria-selected={d === k} onClick={() => setD(k)}
            className={clsx("flex min-w-[52px] flex-1 flex-col items-center rounded-2xl border px-2 py-2 transition-colors",
              d === k ? "shine border-transparent" : "border-grid bg-sheet text-ink-2")}>
            <span className="text-[13px] font-semibold">{day}</span>
            <span className={clsx("mono text-[10px]", d === k ? "opacity-70" : "text-ink-3")}>{counts[k] || "–"}</span>
          </button>
        ))}
      </div>
      {!rows.length ? (
        <div className="graph-fine rounded-2xl border border-dashed border-grid-strong px-5 py-10 text-center text-sm text-ink-3">No classes on {view.days[d]}.</div>
      ) : (
        <ol className="space-y-2">
          {rows.map((group) => {
            const it = group[0];
            const h = view.start_hour + it.start;
            return (
              <li key={it.sid} className="flex gap-3">
                <div className="mono w-12 shrink-0 pt-3 text-right text-[12px] text-ink-3">{h}:00<br /><span className="opacity-60">{h + it.dur}:00</span></div>
                <div className="relative min-w-0 flex-1 overflow-hidden rounded-2xl border border-grid bg-sheet p-3.5 pl-5">
                  <span className={clsx("absolute inset-y-0 left-0 w-1.5", BAR[it.kind] || "bg-lec")} />
                  {group.length > 1 ? (<>
                    <div className="label mb-1">{it.elective} · {group.length} options at once</div>
                    {group.map((g) => <div key={g.sid} className="truncate text-[14px]"><b>{g.course}</b> <span className="text-ink-3">· {g.room}</span></div>)}
                  </>) : (<>
                    <div className="flex items-start justify-between gap-2">
                      <span className="wide text-[16px] leading-snug">{it.course}</span>
                      {it.locked && <Lock size={13} className="mt-1 shrink-0 text-ink-3" />}
                    </div>
                    <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[13px] text-ink-2">
                      <span>{KIND[it.type]}</span><span>{it.room || "no room"}</span>
                      <span className="truncate">{mode === "faculty" ? it.group : it.tba ? "Faculty TBA" : it.faculty}</span>
                    </div>
                  </>)}
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
