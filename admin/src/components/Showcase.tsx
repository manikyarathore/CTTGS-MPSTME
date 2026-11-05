import clsx from "clsx";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, Check, Plus } from "lucide-react";

/** dark pill with an accent circle arrow — the main call to action */
export function Cta({ to, children, light = false }: { to: string; children: React.ReactNode; light?: boolean }) {
  return (
    <Link to={to} className={clsx("group inline-flex h-11 self-start items-center gap-3 rounded-full pl-5 pr-1.5 text-sm font-medium transition-colors",
      light ? "bg-white text-[#0d0e12]" : "shine")}>
      {children}
      <span className="grid size-8 place-items-center rounded-full bg-signal text-white transition-transform group-hover:rotate-45"><ArrowUpRight size={15} /></span>
    </Link>
  );
}

const FEATURES = [
  { n: "01", title: "Generate", lead: "A clash-free week for the whole college.", to: "/generate",
    points: ["Every hard rule kept: 3 theory in a row, 5 hours in a row, 2-hour labs", "Never above max load + 2 hours", "Valid week in seconds, polished in minutes"] },
  { n: "02", title: "Review", lead: "Drag, drop, lock and re-solve.", to: "/timetables",
    points: ["Every rule re-checked the moment you drop", "Undo and full edit history", "Re-solve just one programme, the rest stays put"] },
  { n: "03", title: "Publish", lead: "One click, everyone has their week.", to: "/timetables",
    points: ["Faculty and students see only the published timetable", "Emails with their own week and a calendar file", "Excel exports for every class, lab, room and faculty"] },
  { n: "04", title: "Keep safe", lead: "Backups of everything, automatically.", to: "/settings",
    points: ["A backup every day and before every restore", "Move to another computer with one file", "Works offline on one laptop or as a website"] },
];

function Mock({ i }: { i: number }) {
  if (i === 0) return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-[11px] text-white/60"><span>Run 12 · solving</span><span className="mono text-white">score 12</span></div>
      <div className="flex h-24 items-end gap-1">{[90, 70, 55, 38, 30, 22, 18, 16, 14, 12].map((h, k) => <i key={k} className="flex-1 rounded-t bg-signal/80" style={{ height: `${h}%` }} />)}</div>
      <div className="flex gap-2 text-[11px]"><span className="rounded-full bg-white/10 px-2 py-0.5 text-white">0 clashes</span><span className="rounded-full bg-white/10 px-2 py-0.5 text-white">20/20 rules</span></div>
    </div>
  );
  if (i === 1) return (
    <div className="grid grid-cols-5 gap-1">
      {Array.from({ length: 25 }, (_, k) => <i key={k} className={clsx("h-6 rounded", [1, 4, 7, 8, 12, 16, 18, 21].includes(k) ? "bg-signal/80" : [3, 10, 14, 23].includes(k) ? "bg-white/40" : "bg-white/8")} />)}
    </div>
  );
  if (i === 2) return (
    <div className="space-y-2">
      {["stud1@college.edu", "hod@college.edu", "faculty7@college.edu"].map((e) => (
        <div key={e} className="flex items-center justify-between rounded-lg bg-white/8 px-3 py-2 text-[12px] text-white/80">{e}<span className="flex items-center gap-1 text-signal"><Check size={12} />Sent</span></div>
      ))}
    </div>
  );
  return (
    <div className="space-y-2">
      {["auto · 26 Oct 08:00", "before restore · 25 Oct", "manual · 24 Oct"].map((e, k) => (
        <div key={e} className="flex items-center justify-between rounded-lg bg-white/8 px-3 py-2 text-[12px] text-white/80">{e}<span className={k ? "text-white/40" : "text-signal"}>{k ? "kept" : "Live"}</span></div>
      ))}
    </div>
  );
}

/** horizontal accordion: one dark feature card open, the rest as narrow numbered tabs */
export function Features() {
  const [open, setOpen] = useState(0);
  return (
    <div className="flex min-h-[380px] gap-2 max-md:flex-col">
      {FEATURES.map((f, i) => i === open ? (
        <div key={f.n} className="page-in flex flex-1 flex-col justify-between gap-6 overflow-hidden rounded-[22px] bg-gradient-to-br from-[#0b0c10] to-[var(--navy)] p-7 text-white md:flex-row md:p-9">
          <div className="flex max-w-[380px] flex-col justify-between gap-6">
            <div>
              <span className="mono text-[11px] text-white/50">{f.n} / 04</span>
              <h3 className="display mt-2 !text-white text-[38px] leading-none">{f.title}<span className="text-signal">.</span></h3>
              <p className="mt-2 text-white/70">{f.lead}</p>
            </div>
            <ul className="space-y-2 text-sm text-white/85">{f.points.map((p) => <li key={p} className="flex gap-2"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-signal" />{p}</li>)}</ul>
            <Cta to={f.to} light>Open {f.title.toLowerCase()}</Cta>
          </div>
          <div className="w-full max-w-[340px] self-center rounded-2xl border border-white/10 bg-white/5 p-4 backdrop-blur"><Mock i={i} /></div>
        </div>
      ) : (
        <button key={f.n} onClick={() => setOpen(i)} onMouseEnter={() => setOpen(i)} onFocus={() => setOpen(i)}
          className="group flex items-center gap-3 rounded-[22px] border border-grid bg-sheet px-4 py-4 text-left transition-colors hover:border-ink md:w-[74px] md:flex-col md:py-6">
          <span className="mono text-[11px] text-ink-3">{f.n}</span>
          <span className="wide text-[15px] md:[writing-mode:vertical-rl]">{f.title}</span>
        </button>
      ))}
    </div>
  );
}

export function Marquee({ words }: { words: string[] }) {
  const line = [...words, ...words];
  return (
    <div className="relative -mx-4 overflow-hidden py-6 md:-mx-8" aria-hidden>
      <div className="marquee">
        {line.map((w, i) => (
          <span key={i} className="display flex shrink-0 items-center gap-8 px-8 text-[clamp(48px,8vw,120px)] leading-none">
            {i % 2 ? <span className="text-transparent [-webkit-text-stroke:1.5px_var(--ink)]">{w}</span> : w}
            <span className="size-3 rounded-full bg-signal" />
          </span>
        ))}
      </div>
    </div>
  );
}

const FAQ = [
  ["How long does a run take?", "A valid week appears in seconds. Polishing faculty and class days takes a few minutes; set 10 minutes and it stops by itself about a minute after the last improvement. Generating again on the same data takes under two minutes."],
  ["What can never happen in a timetable?", "No clashes for students, faculty or rooms; no faculty with 3 theory lectures in a row; no class with more than 5 hours in a row; labs only as 2-hour blocks; nothing before 8am; School of Commerce labs never used; no faculty above max load + 2 hours."],
  ["What files do I need?", "Classrooms, labs (with the green/magenta grids) and the load allocation. A faculty availability sheet is optional. The sample files on the Data page show the exact format."],
  ["Can I change one programme without touching the rest?", "Yes. Re-solve → Only some programmes. Every other class keeps its exact slots and rooms."],
  ["Who sees the timetable?", "Admins see every run. Faculty and students see only the published one, and get an email with their own week when you publish."],
];

export function Faq() {
  const [open, setOpen] = useState<number | null>(0);
  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
      <div>
        <span className="label">05 · Questions people ask</span>
        <h2 className="display mt-3 text-[clamp(34px,4.5vw,60px)] leading-[0.95]">Straight answers before you start<span className="text-signal">.</span></h2>
        <p className="mt-4 max-w-[38ch] text-ink-2">Everything the generator promises, in plain words.</p>
      </div>
      <ul className="space-y-2">
        {FAQ.map(([q, a], i) => (
          <li key={q} className="lit border border-grid bg-sheet">
            <button onClick={() => setOpen(open === i ? null : i)} aria-expanded={open === i}
              className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left text-[15px] font-medium">
              {q}
              <span className={clsx("grid size-7 shrink-0 place-items-center rounded-full border border-grid-strong transition-transform", open === i && "rotate-45 border-signal bg-signal text-white")}><Plus size={14} /></span>
            </button>
            {open === i && <p className="page-in px-5 pb-5 text-sm leading-relaxed text-ink-2">{a}</p>}
          </li>
        ))}
      </ul>
    </div>
  );
}
