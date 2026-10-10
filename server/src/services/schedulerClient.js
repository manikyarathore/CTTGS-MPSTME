import axios from "axios";

const ENGINE_URL = process.env.SCHEDULER_ENGINE_URL || "http://localhost:9000";

// Fires the combined constraint set at the C++ engine and returns immediately
// with a jobId — the engine solves in a background thread and calls back
// POST /api/timetable/callback when done. Non-blocking by design.
export async function triggerGeneration({ jobId, generationBatchId, subjects, faculty, classrooms }) {
  const payload = { jobId, generationBatchId, subjects, faculty, classrooms };
  const response = await axios.post(`${ENGINE_URL}/generate`, payload, { timeout: 5000 });
  return response.data; // { accepted: true, jobId }
}
