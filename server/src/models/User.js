import mongoose from "mongoose";

const userSchema = new mongoose.Schema(
  {
    name: { type: String, required: true },
    email: { type: String, required: true, unique: true, lowercase: true, trim: true },
    passwordHash: { type: String, required: true },
    role: { type: String, enum: ["admin", "faculty", "student"], required: true },
    year: { type: Number, min: 1, max: 4 },       // for students
    semester: { type: Number, min: 1, max: 8 },   // for students
    facultyRef: { type: mongoose.Schema.Types.ObjectId, ref: "Faculty" }
  },
  { timestamps: true }
);

export default mongoose.model("User", userSchema);
