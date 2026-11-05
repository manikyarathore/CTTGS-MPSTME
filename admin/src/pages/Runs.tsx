import clsx from "clsx";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Trash2, Wand2 } from "lucide-react";
import { api } from "../lib/api";
import { useIsAdmin, useRuns, useToast } from "../lib/app";
import { Button, Dot, Empty, PageHead, Sheet, Spinner, Table } from "../components/ui";

const STATUS: Record<string, string> = { done: "Finished", failed: "No timetable", cancelled: "Stopped", running: "Solving", queued: "Waiting" };

export default function Runs() {
  const runs = useRuns();
  const admin = useIsAdmin();
  const toast = useToast();
  const qc = useQueryClient();
  const del = useMutation({
    mutationFn: (id: number) => api(`/api/runs/${id}`, { method: "DELETE" }),
    onSuccess: () => { toast("info", "Run deleted."); qc.invalidateQueries({ queryKey: ["runs"] }); },
    onError: (e: Error) => toast("bad", e.message),
  });
  const resolve = useMutation({
    mutationFn: (id: number) => api<{ id: number }>(`/api/runs/${id}/resolve`, { method: "POST", json: {} }),
    onSuccess: (r) => { toast("info", `Re-solving as run ${r.id}.`); qc.invalidateQueries({ queryKey: ["runs"] }); },
    onError: (e: Error) => toast("bad", e.message),
  });
  if (runs.isLoading) return <Spinner />;
  const list = runs.data || [];
  return (
    <>
      <PageHead title="Runs" lead="Every generation is kept with the exact files and settings it used, so you can compare runs and go back to any of them." />
      {!list.length ? <Empty title="No runs yet" action={<Link to="/generate"><Button variant="primary">Generate</Button></Link>}>Your first generation will appear here.</Empty> : (
        <Sheet pad={false}>
          <Table>
            <thead><tr><th>Run</th><th>Started</th><th>Result</th><th>Rule breaks</th><th>Faculty idle h</th><th>One-class days</th><th>Saturday h</th><th>Note</th><th /></tr></thead>
            <tbody>
              {list.map((r) => {
                const s = r.stats || {};
                return (
                  <tr key={r.id} className="hover:bg-paper">
                    <td className="wide whitespace-nowrap font-semibold">{r.status === "done" ? <Link to={`/timetables?run=${r.id}`} className="text-signal">Run {r.id}</Link> : `Run ${r.id}`}
                      {r.published_at && <span className="ml-2 rounded-full border border-ok/50 px-2 py-0.5 font-sans text-[11px] font-medium text-ok">published</span>}</td>
                    <td className="whitespace-nowrap text-ink-2">{new Date(r.created_at).toLocaleString()}</td>
                    <td><span className="flex items-center gap-2 whitespace-nowrap">
                      <Dot tone={r.status === "done" ? "ok" : r.status === "failed" ? "bad" : r.status === "cancelled" ? "idle" : "live"} />
                      {STATUS[r.status]}{s.stopped_early ? " early" : ""}</span>
                    </td>
                    <td className={clsx(s.violations ? "text-bad" : "")}>{s.violations ?? "—"}</td>
                    <td>{s.faculty_idle_hours ?? "—"}</td>
                    <td>{s.faculty_single_class_days ?? "—"}</td>
                    <td>{s.saturday_hours ?? "—"}</td>
                    <td className="max-w-[220px] truncate text-ink-2" title={r.message || r.note}>{r.note || (r.status === "failed" ? r.message : "") || (r.parent_id ? `from run ${r.parent_id}` : "")}</td>
                    <td className="whitespace-nowrap text-right">
                      {admin && r.status === "done" && <Button size="sm" variant="ghost" onClick={() => resolve.mutate(r.id)} title="Re-solve keeping locked sessions (choose programmes on the Timetables page)"><Wand2 size={14} /></Button>}
                      {admin && !["running", "queued"].includes(r.status) && (
                        <Button size="sm" variant="ghost" aria-label={`Delete run ${r.id}`} onClick={() => { if (confirm(`Delete run ${r.id}? Its timetable and files go too.`)) del.mutate(r.id); }}><Trash2 size={14} /></Button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        </Sheet>
      )}
    </>
  );
}
