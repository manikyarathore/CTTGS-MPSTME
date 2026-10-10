import "dotenv/config";
import fs from "fs";
import bcrypt from "bcryptjs";
import mongoose from "mongoose";
import { connectDB } from "./config/db.js";
import Subject from "./models/Subject.js";
import Faculty from "./models/Faculty.js";
import Classroom from "./models/Classroom.js";
import User from "./models/User.js";

// Seeds subjects, classrooms and faculty from /seed/*.json.
// - Subjects/classrooms/faculty are replaced on every run.
// - Faculty + demo student logins are upserted (other users are never touched).
// - A subject may list "faculty": ["faculty01@cttgs.local", ...] in subjects.json;
//   any schedulable subject without one is assigned round-robin so generation works.

const readSeed = (name) =>
  JSON.parse(fs.readFileSync(new URL(`../../seed/${name}`, import.meta.url)));

async function upsertUser({ name, email, password, role, year, semester }) {
  const passwordHash = await bcrypt.hash(password, 10);
  return User.findOneAndUpdate(
    { email: email.toLowerCase() },
    { name, email: email.toLowerCase(), passwordHash, role, year, semester },
    { upsert: true, new: true, setDefaultsOnInsert: true }
  );
}

async function run() {
  await connectDB();

  const subjects = readSeed("subjects.json");
  const classrooms = readSeed("classrooms.json");
  const facultySeed = readSeed("faculty.json");
  const facultyPassword = process.env.SEED_FACULTY_PASSWORD || "faculty123";

  await Promise.all([Subject.deleteMany({}), Classroom.deleteMany({}), Faculty.deleteMany({})]);

  await Classroom.insertMany(classrooms);

  const facultyByEmail = new Map();
  for (const f of facultySeed) {
    const user = await upsertUser({ ...f, password: facultyPassword, role: "faculty" });
    const faculty = await Faculty.create({
      userId: user._id,
      name: f.name,
      maxLecturesPerDay: f.maxLecturesPerDay ?? 4
    });
    user.facultyRef = faculty._id;
    await user.save();
    facultyByEmail.set(f.email.toLowerCase(), faculty);
  }
  const facultyList = [...facultyByEmail.values()];

  let rr = 0;
  const subjectDocs = subjects.map(({ faculty: emails, ...s }) => {
    let assigned = (emails || [])
      .map((e) => facultyByEmail.get(e.toLowerCase()))
      .filter(Boolean);
    if (assigned.length === 0 && s.schedulingType === "regular" && facultyList.length) {
      assigned = [facultyList[rr++ % facultyList.length]];
    }
    return { ...s, assignedFaculty: assigned.map((f) => f._id) };
  });
  const inserted = await Subject.insertMany(subjectDocs);

  for (const f of facultyList) {
    f.subjectsAssigned = inserted
      .filter((s) => s.assignedFaculty.some((id) => id.equals(f._id)))
      .map((s) => s._id);
    await f.save();
  }

  await upsertUser({
    name: "Demo Student",
    email: "student1@cttgs.local",
    password: process.env.SEED_STUDENT_PASSWORD || "student123",
    role: "student",
    year: 1,
    semester: 1
  });

  console.log(
    `[seed] ${inserted.length} subjects, ${classrooms.length} classrooms, ` +
      `${facultyList.length} faculty (password: ${facultyPassword}), demo student student1@cttgs.local`
  );
  await mongoose.disconnect();
}

run().catch((err) => {
  console.error("[seed] failed:", err);
  process.exit(1);
});
