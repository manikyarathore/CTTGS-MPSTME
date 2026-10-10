import crypto from "crypto";
import Subject from "../models/Subject.js";
import Faculty from "../models/Faculty.js";
import Classroom from "../models/Classroom.js";
import Timetable from "../models/Timetable.js";
import JobStatus from "../models/JobStatus.js";
import { triggerGeneration } from "../services/schedulerClient.js";
import { getIO } from "../sockets/index.js";

// POST /api/timetable/generate  (admin only)
// Builds ONE combined constraint set across ALL active semesters (global solve)
// so faculty/room clashes across years are impossible by construction.
export async function generateTimetable(req, res, next) {
  try {
    const subjects = await Subject.find({ schedulingType: "regular" });
    const faculty = await Faculty.find();
    const classrooms = await Classroom.find();

    if (subjects.length === 0) {
      return res.status(400).json({ success: false, message: "No schedulable subjects found" });
    }

    const jobId = crypto.randomUUID();
    const generationBatchId = crypto.randomUUID();

    await JobStatus.create({ jobId, generationBatchId, state: "queued" });

    // Fire-and-forget to the C++ engine; it responds instantly with 202 + jobId.
    await triggerGeneration({
      jobId,
      generationBatchId,
      subjects: subjects.map(mapSubjectForEngine),
      faculty: faculty.map(mapFacultyForEngine),
      classrooms: classrooms.map(mapClassroomForEngine)
    });

    await JobStatus.findOneAndUpdate({ jobId }, { state: "running", startedAt: new Date() });

    res.status(202).json({ success: true, data: { jobId, generationBatchId } });
  } catch (err) {
    next(err);
  }
}

// POST /api/timetable/callback  (internal — called by the C++ engine, not the browser)
// Body: { jobId, generationBatchId, success, timetables: [{year, semester, slots}], error? }
export async function handleEngineCallback(req, res, next) {
  try {
    const { jobId, generationBatchId, success, timetables, error } = req.body;

    const job = await JobStatus.findOne({ jobId });
    if (!job) return res.status(404).json({ success: false, message: "Unknown jobId" });

    if (!success) {
      await JobStatus.findOneAndUpdate(
        { jobId },
        { state: "failed", finishedAt: new Date(), error: error || "Unknown engine error" }
      );
      getIO().to("role:admin").emit("timetable:batch-failed", {
        generationBatchId,
        error: error || "Unknown engine error"
      });
      return res.json({ success: true }); // ack receipt regardless
    }

    // Replace existing timetables for the semesters in this batch, then insert fresh ones
    for (const tt of timetables) {
      await Timetable.deleteMany({ year: tt.year, semester: tt.semester });
    }
    const docs = timetables.map((tt) => ({ ...tt, generationBatchId }));
    await Timetable.insertMany(docs);

    // `error` here is a partial-placement warning (e.g. "3 unit(s) could not be placed")
    await JobStatus.findOneAndUpdate(
      { jobId },
      { state: "done", finishedAt: new Date(), error: error || undefined }
    );

    // Real-time push: notify every affected year/semester room, no polling needed client-side.
    const io = getIO();
    for (const tt of timetables) {
      io.to(`year:${tt.year}:sem:${tt.semester}`).emit("timetable:updated", {
        year: tt.year,
        semester: tt.semester,
        generationBatchId
      });
    }
    io.to("role:admin").emit("timetable:batch-done", { generationBatchId, warning: error || null });

    res.json({ success: true });
  } catch (err) {
    next(err);
  }
}

export async function getJobStatus(req, res, next) {
  try {
    const job = await JobStatus.findOne({ jobId: req.params.jobId });
    if (!job) return res.status(404).json({ success: false, message: "Job not found" });
    res.json({ success: true, data: job });
  } catch (err) {
    next(err);
  }
}

export async function getTimetable(req, res, next) {
  try {
    const { year, semester } = req.params;
    const timetable = await Timetable.findOne({ year, semester })
      .populate("slots.subject", "name code")
      .populate("slots.faculty", "name")
      .populate("slots.room", "name type");
    if (!timetable) return res.status(404).json({ success: false, message: "Not generated yet" });
    res.json({ success: true, data: timetable });
  } catch (err) {
    next(err);
  }
}

export async function getFacultySchedule(req, res, next) {
  try {
    const timetables = await Timetable.find({ "slots.faculty": req.params.facultyId })
      .populate("slots.subject", "name code")
      .populate("slots.room", "name type");
    res.json({ success: true, data: timetables });
  } catch (err) {
    next(err);
  }
}

// --- mapping helpers: DB shape -> engine JSON contract ---
function mapSubjectForEngine(s) {
  return {
    id: s._id.toString(),
    year: s.year,
    semester: s.semester,
    theoryCredits: s.theoryCredits,
    hasLab: s.hasLab,
    labSessionsPerWeek: s.labSessionsPerWeek,
    isElective: s.isElective,
    electiveGroup: s.electiveGroup || null,
    assignedFaculty: s.assignedFaculty.map((f) => f.toString())
  };
}
function mapFacultyForEngine(f) {
  return {
    id: f._id.toString(),
    maxLecturesPerDay: f.maxLecturesPerDay,
    weeklyAvailability: f.weeklyAvailability
  };
}
function mapClassroomForEngine(c) {
  return {
    id: c._id.toString(),
    type: c.type,
    canHost2HrBlock: c.canHost2HrBlock
  };
}
