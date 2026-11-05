import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, CalendarPlus, MapPin } from "lucide-react";
import { downloadText, Item, View } from "../lib/api";
import { useAuth, useEntities, useRun, useSelectedRun, useToast, useView } from "../lib/app";
import { Board, Legend } from "../components/Board";
import { DayView, todayIndex } from "../components/DayView";
import { Picker } from "../components/Picker";
import { Empty, Segmented, Sheet, Spinner } from "../components/ui";

const KIND: Record<string, string> = { TH: "Lecture", LAB: "Lab", TUT: "Tutorial" };
const store = { get: () => { try { return JSON.parse(localStorage.getItem("tt_me") || "null"); } catch { return null; } },
  set: (v: unknown) => { try { localStorage.setItem("tt_me", JSON.stringify(v)); } catch { /* ignore */ } } };

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

/** the next session from now (today later, or the next teaching day) */
function nextUp(v: View): { it: Item; when: string } | null {
  const now = new Date();
  const t0 = todayIndex(v.days), hour = now.getHours();
  const isToday = v.days[t0] === ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][now.getDay()];
  for (let k = 0; k < v.days.length; k++) {
    const d = (t0 + k) % v.days.length;
    const list = v.items.filter((i) => i.day === d && (k > 0 || !isToday || v.start_hour + i.start + i.dur > hour)).sort((a, b) => a.start - b.start);
    if (list.length) {
      const it = list[0], start = v.start_hour + it.start;
      const now_ = k === 0 && isToday && start <= hour;
      return { it, when: now_ ? "Now" : k === 0 && isToday ? `Today at ${start}:00` : `${v.days[d]} at ${start}:00` };
    }
  }
  return null;
}

export default function MyWeek() {
  const { me, authOn } = useAuth();
  const toast = useToast();
  const { id: runId } = useSelectedRun();
  const run = useRun(runId);
  const ents = useEntities(runId);
  const saved = store.get();
  const [kind, setKind] = useState<"class" | "faculty">(saved?.kind || (me?.faculty_name ? "faculty" : "class"));
  const [key, setKey] = useState<string>(saved?.key || "");
  // link to the signed-in person's own timetable when we know it
  useEffect(() => {
    if (!ents.data || key) return;
    if (me?.faculty_name && ents.data.faculty.some((f) => f.id === me.faculty_name)) { setKind("faculty"); setKey(me.faculty_name); return; }
    const div = me?.division && ents.data.class.find((c) => c.name === me.division);
    if (div) { setKind("class"); setKey(div.id); return; }
    setKey(kind === "faculty" ? ents.data.faculty[0]?.id : ents.data.class.find((c) => c.programme === "CSBS")?.id || ents.data.class[0]?.id);
  }, [ents.data]); // eslint-disable-line
  useEffect(() => { if (key) store.set({ kind, key }); }, [kind, key]);
  const view = useView(runId, kind, key);
  const options = useMemo(() => !ents.data ? [] : kind === "class"
    ? ents.data.class.map((c) => ({ id: c.id, label: c.name, hint: c.home_room ? `room ${c.home_room}` : "" }))
    : ents.data.faculty.map((f) => ({ id: f.id, label: f.name, hint: `${f.hours} h` })), [ents.data, kind]);

  if (runId == null) return <Empty title="No timetable yet">{authOn && me?.role !== "admin" ? "The timetable hasn't been published yet. You'll get an email when it is." : "Generate a timetable first."}</Empty>;
  const v = view.data;
  const nx = v ? nextUp(v) : null;
  const label = options.find((o) => o.id === key)?.label || "";
  const name = me && me.username !== "local" ? me.username : "";
  const todayN = v ? v.items.filter((i) => i.day === todayIndex(v.days)).length : 0;

  return (
    <>
      <section className="mb-6 grid gap-4 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <div className="flex flex-col justify-between gap-6 rounded-[24px] border border-grid bg-sheet p-6 md:p-8">
          <div className="label flex items-center gap-2"><span className="size-2 rounded-full bg-signal" />{run.data?.published_at ? "Published timetable" : `Run ${runId}`} · {run.data?.term?.toLowerCase()} term</div>
          <div>
            <h1 className="display text-[clamp(36px,4.6vw,64px)] leading-[0.95]">{greeting()}{name ? `, ${name}` : ""}<span className="text-signal">.</span></h1>
            <p className="mt-3 text-[17px] text-ink-2">{v ? <>{label}: <b className="text-ink">{todayN}</b> session{todayN === 1 ? "" : "s"} today, {v.hours} hours this week.</> : "Loading your week…"}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Segmented label="Whose week" value={kind} onChange={(k) => { setKind(k); setKey(k === "faculty" ? ents.data?.faculty[0]?.id || "" : ents.data?.class[0]?.id || ""); }}
              options={[{ value: "class", label: "Class" }, { value: "faculty", label: "Faculty" }]} />
            <Picker label="Choose whose week" value={key} options={options} onChange={setKey} placeholder={kind === "class" ? "Find your class" : "Find your name"} />
          </div>
        </div>
        <div className="flex flex-col justify-between gap-5 rounded-[24px] bg-gradient-to-br from-[#0b0c10] to-[var(--navy)] p-6 text-white md:p-8">
          <div className="flex items-center justify-between">
            <span className="mono text-[11px] text-white/50">NEXT UP</span>
            {nx && <span className={`rounded-full px-3 py-1 text-[12px] font-medium ${nx.when === "Now" ? "bg-signal" : "bg-white/10"}`}>{nx.when}</span>}
          </div>
          {nx ? (<div>
            <div className="display text-[clamp(28px,3.4vw,44px)] !text-white leading-[1]">{nx.it.course}</div>
            <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-white/75">
              <span>{KIND[nx.it.type]}</span>
              <span className="flex items-center gap-1"><MapPin size={14} />{nx.it.room || "room TBA"}</span>
              <span>{kind === "faculty" ? nx.it.group : nx.it.tba ? "Faculty TBA" : nx.it.faculty}</span>
            </div>
          </div>) : <div className="display text-[32px] !text-white">Nothing coming up</div>}
          <div className="flex flex-wrap gap-2">
            <Link to={`/map`} className="inline-flex h-10 items-center gap-2 rounded-full bg-white pl-4 pr-1.5 text-sm font-medium text-[#0d0e12]">
              Find the room<span className="grid size-7 place-items-center rounded-full bg-signal text-white"><ArrowUpRight size={14} /></span>
            </Link>
            <button onClick={async () => { try { await downloadText(`/api/ical?run_id=${runId}&kind=${kind}&key=${encodeURIComponent(key)}`, label.replace(/[^A-Za-z0-9]+/g, "_") + ".ics", "text/calendar"); } catch (e: any) { toast("bad", e.message.includes("term_start") ? "The term start date isn't set yet." : e.message); } }}
              className="inline-flex h-10 items-center gap-2 rounded-full border border-white/20 px-4 text-sm text-white hover:bg-white/10"><CalendarPlus size={15} />Add to my calendar</button>
          </div>
        </div>
      </section>
      {!v ? <Spinner label="Drawing your week" /> : (<>
        <div className="md:hidden"><DayView view={v} mode={kind} /></div>
        <Sheet className="max-md:hidden" title="This week" aside={<Legend />}>
          <Board view={v} mode={kind} editable={false} conflicts={new Set()} onMove={() => {}} onSelect={() => {}} />
        </Sheet>
      </>)}
    </>
  );
}
