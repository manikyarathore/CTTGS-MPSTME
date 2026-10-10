import mongoose from "mongoose";

const slotSchema = new mongoose.Schema(
  {
    day: Number,      // 0=Mon..5=Sat
    slot: Number,      // 1..N (1hr each)
    durationSlots: { type: Number, default: 1 }, // 2 for labs
    subject: { type: mongoose.Schema.Types.ObjectId, ref: "Subject" },
    faculty: { type: mongoose.Schema.Types.ObjectId, ref: "Faculty" },
    room: { type: mongoose.Schema.Types.ObjectId, ref: "Classroom" }
  },
  { _id: false }
);

const timetableSchema = new mongoose.Schema(
  {
    generationBatchId: { type: String, required: true, index: true },
    year: { type: Number, required: true },
    semester: { type: Number, required: true },
    slots: [slotSchema],
    status: { type: String, enum: ["draft", "published"], default: "published" }
  },
  { timestamps: true }
);

timetableSchema.index({ year: 1, semester: 1 });

export default mongoose.model("Timetable", timetableSchema);
