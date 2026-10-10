import mongoose from "mongoose";

const facultySchema = new mongoose.Schema(
  {
    userId: { type: mongoose.Schema.Types.ObjectId, ref: "User", required: true },
    name: { type: String, required: true },
    subjectsAssigned: [{ type: mongoose.Schema.Types.ObjectId, ref: "Subject" }],
    maxLecturesPerDay: { type: Number, default: 4 },
    // day: 0=Mon..5=Sat, slot: 1..N — false means unavailable
    weeklyAvailability: [
      {
        day: Number,
        slot: Number,
        free: { type: Boolean, default: true }
      }
    ]
  },
  { timestamps: true }
);

export default mongoose.model("Faculty", facultySchema);
