import Subject from "../models/Subject.js";

export async function listSubjects(req, res, next) {
  try {
    const filter = {};
    if (req.query.year) filter.year = Number(req.query.year);
    if (req.query.semester) filter.semester = Number(req.query.semester);
    const subjects = await Subject.find(filter).populate("assignedFaculty", "name");
    res.json({ success: true, data: subjects });
  } catch (err) {
    next(err);
  }
}

export async function createSubject(req, res, next) {
  try {
    const subject = await Subject.create(req.body);
    res.status(201).json({ success: true, data: subject });
  } catch (err) {
    next(err);
  }
}

export async function updateSubject(req, res, next) {
  try {
    const subject = await Subject.findByIdAndUpdate(req.params.id, req.body, {
      new: true,
      runValidators: true
    });
    if (!subject) return res.status(404).json({ success: false, message: "Subject not found" });
    res.json({ success: true, data: subject });
  } catch (err) {
    next(err);
  }
}

export async function deleteSubject(req, res, next) {
  try {
    await Subject.findByIdAndDelete(req.params.id);
    res.json({ success: true, message: "Subject deleted" });
  } catch (err) {
    next(err);
  }
}
