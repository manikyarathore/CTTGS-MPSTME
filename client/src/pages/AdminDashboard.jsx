import { useEffect, useState } from "react";
import api from "../api/axios";
import { useAuth } from "../context/AuthContext";

const YEARS = [1, 2, 3, 4];

export default function AdminDashboard() {
  const [subjects, setSubjects] = useState([]);
  const [year, setYear] = useState(1);
  const [generating, setGenerating] = useState(false);
  const [jobId, setJobId] = useState(null);
  const [statusMsg, setStatusMsg] = useState("");
  const { socket } = useAuth();

  useEffect(() => {
    api.get(`/subjects?year=${year}`).then((res) => setSubjects(res.data.data));
  }, [year]);

  useEffect(() => {
    if (!socket) return;
    const onBatchDone = ({ generationBatchId, warning }) => {
      setGenerating(false);
      setStatusMsg(
        `Generation complete — batch ${generationBatchId.slice(0, 8)}` +
          (warning ? ` · warning: ${warning}` : "")
      );
    };
    const onBatchFailed = ({ error }) => {
      setGenerating(false);
      setStatusMsg(`Generation failed: ${error}`);
    };
    socket.on("timetable:batch-done", onBatchDone);
    socket.on("timetable:batch-failed", onBatchFailed);
    return () => {
      socket.off("timetable:batch-done", onBatchDone);
      socket.off("timetable:batch-failed", onBatchFailed);
    };
  }, [socket]);

  async function handleGenerate() {
    setGenerating(true);
    setStatusMsg("Solving across all 8 semesters…");
    try {
      const res = await api.post("/timetable/generate");
      setJobId(res.data.data.jobId);
    } catch (err) {
      setGenerating(false);
      setStatusMsg(err.response?.data?.message || "Failed to start generation");
    }
  }

  return (
    <div className="max-w-5xl mx-auto p-8">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-xl font-semibold text-ink">CSBS Subjects</h1>
          <p className="text-sm text-slate">Credits drive lecture count; toggle labs per subject.</p>
        </div>
        <button
          onClick={handleGenerate}
          disabled={generating}
          className="bg-accent text-white rounded-md px-4 py-2 text-sm font-medium disabled:opacity-50"
        >
          {generating ? "Generating…" : "Generate All Semesters"}
        </button>
      </div>

      {statusMsg && (
        <p className="text-sm text-slate mb-4 border border-slate-200 bg-white rounded-md px-3 py-2">
          {statusMsg} {jobId && `(job ${jobId.slice(0, 8)})`}
        </p>
      )}

      <div className="flex gap-2 mb-4">
        {YEARS.map((y) => (
          <button
            key={y}
            onClick={() => setYear(y)}
            className={`px-3 py-1 rounded-md text-sm border ${
              y === year ? "bg-ink text-white border-ink" : "bg-white text-slate border-slate-300"
            }`}
          >
            Year {y}
          </button>
        ))}
      </div>

      <table className="w-full text-sm bg-white border border-slate-200 rounded-lg overflow-hidden">
        <thead className="bg-slate-100 text-left text-slate">
          <tr>
            <th className="p-3">Subject</th>
            <th className="p-3">Sem</th>
            <th className="p-3">Theory Credits</th>
            <th className="p-3">Has Lab</th>
            <th className="p-3">Lab Sessions/wk</th>
            <th className="p-3">Type</th>
          </tr>
        </thead>
        <tbody>
          {subjects.map((s) => (
            <tr key={s._id} className="border-t border-slate-100">
              <td className="p-3">{s.name}</td>
              <td className="p-3">{s.semester}</td>
              <td className="p-3">{s.theoryCredits}</td>
              <td className="p-3">{s.hasLab ? "Yes" : "No"}</td>
              <td className="p-3">{s.labSessionsPerWeek}</td>
              <td className="p-3 capitalize">{s.schedulingType}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
