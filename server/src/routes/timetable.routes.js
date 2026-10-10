import { Router } from "express";
import {
  generateTimetable,
  handleEngineCallback,
  getJobStatus,
  getTimetable,
  getFacultySchedule
} from "../controllers/timetable.controller.js";
import { requireAuth, requireRole } from "../middleware/auth.middleware.js";

const router = Router();

// Admin triggers the global generation across all 8 semesters
router.post("/generate", requireAuth, requireRole("admin"), generateTimetable);

// Internal — the C++ engine calls this directly, not the browser.
// In production, lock this down further (e.g. shared secret header / internal network only).
router.post("/callback", handleEngineCallback);

router.get("/status/:jobId", requireAuth, getJobStatus);
router.get("/faculty/:facultyId", requireAuth, getFacultySchedule);
router.get("/:year/:semester", requireAuth, getTimetable);

export default router;
