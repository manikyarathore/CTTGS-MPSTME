import mongoose from "mongoose";

const classroomSchema = new mongoose.Schema(
  {
    name: { type: String, required: true, unique: true },
    type: { type: String, enum: ["lecture", "lab"], required: true },
    capacity: { type: Number, required: true },
    canHost2HrBlock: { type: Boolean, default: true }
  },
  { timestamps: true }
);

export default mongoose.model("Classroom", classroomSchema);
