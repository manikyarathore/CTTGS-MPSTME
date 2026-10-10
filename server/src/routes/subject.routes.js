import { Router } from "express";
import {
  listSubjects,
  createSubject,
  updateSubject,
  deleteSubject
} from "../controllers/subject.controller.js";
import { requireAuth, requireRole } from "../middleware/auth.middleware.js";

const router = Router();

router.get("/", requireAuth, listSubjects);
router.post("/", requireAuth, requireRole("admin"), createSubject);
router.put("/:id", requireAuth, requireRole("admin"), updateSubject);
router.delete("/:id", requireAuth, requireRole("admin"), deleteSubject);

export default router;
