import mongoose from "mongoose";

const subjectSchema = new mongoose.Schema(
  {
    name: { type: String, required: true },
    code: { type: String, required: true, unique: true },
    year: { type: Number, required: true, min: 1, max: 4 },
    semester: { type: Number, required: true, min: 1, max: 8 },
    theoryCredits: { type: Number, required: true, min: 0 },
    hasLab: { type: Boolean, default: false },
    labSessionsPerWeek: { type: Number, default: 0, min: 0 },
    isElective: { type: Boolean, default: false },
    electiveGroup: { type: String, default: null },
    schedulingType: {
      type: String,
      enum: ["regular", "project", "excluded"],
      default: "regular"
    },
    assignedFaculty: [{ type: mongoose.Schema.Types.ObjectId, ref: "Faculty" }]
  },
  { timestamps: true }
);

subjectSchema.index({ year: 1, semester: 1 });

export default mongoose.model("Subject", subjectSchema);
