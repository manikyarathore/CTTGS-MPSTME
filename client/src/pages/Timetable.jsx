import { useEffect, useState } from "react";
import api from "../api/axios";
import { useAuth } from "../context/AuthContext";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export default function Timetable() {
  const { user, socket } = useAuth();
  const [year, setYear] = useState(user?.year || 1);
  const [semester, setSemester] = useState(user?.semester || 1);
  const [timetable, setTimetable] = useState(null);

  async function fetchTimetable() {
    try {
      const res = await api.get(`/timetable/${year}/${semester}`);
      setTimetable(res.data.data);
    } catch {
      setTimetable(null);
    }
  }

  useEffect(() => {
    fetchTimetable();
  }, [year, semester]);

  // Real-time: no refresh needed — a socket event triggers a silent re-fetch.
  useEffect(() => {
    if (!socket) return;
    const onUpdate = (payload) => {
      if (payload.year === year && payload.semester === semester) fetchTimetable();
    };
    socket.on("timetable:updated", onUpdate);
    return () => socket.off("timetable:updated", onUpdate);
  }, [socket, year, semester]);

  return (
    <div className="max-w-5xl mx-auto p-8">
      <div className="flex items-center gap-3 mb-6">
        <h1 className="text-xl font-semibold text-ink">Timetable</h1>
        <select value={year} onChange={(e) => setYear(Number(e.target.value))} className="border border-slate-300 rounded-md text-sm px-2 py-1">
          {[1, 2, 3, 4].map((y) => <option key={y} value={y}>Year {y}</option>)}
        </select>
        <select value={semester} onChange={(e) => setSemester(Number(e.target.value))} className="border border-slate-300 rounded-md text-sm px-2 py-1">
          {[1, 2, 3, 4, 5, 6, 7, 8].map((s) => <option key={s} value={s}>Sem {s}</option>)}
        </select>
        <span className="text-xs text-slate ml-auto">Live — updates automatically</span>
      </div>

      {!timetable && <p className="text-sm text-slate">No timetable generated yet for this semester.</p>}

      {timetable && (
        <div className="grid grid-cols-6 gap-2">
          {DAYS.map((day, dayIdx) => (
            <div key={day} className="bg-white border border-slate-200 rounded-lg p-2">
              <p className="text-xs font-medium text-slate mb-2">{day}</p>
              {timetable.slots
                .filter((s) => s.day === dayIdx)
                .sort((a, b) => a.slot - b.slot)
                .map((s, i) => (
                  <div key={i} className="text-xs bg-slate-50 border border-slate-100 rounded p-2 mb-1">
                    <p className="font-medium text-ink">{s.subject?.name || s.subject}</p>
                    <p className="text-slate">Slot {s.slot} · {s.durationSlots}h</p>
                    <p className="text-slate">{s.room?.name || s.room}</p>
                  </div>
                ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
