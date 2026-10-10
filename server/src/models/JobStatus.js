import mongoose from "mongoose";

const jobStatusSchema = new mongoose.Schema(
  {
    jobId: { type: String, required: true, unique: true },
    generationBatchId: { type: String, required: true },
    state: { type: String, enum: ["queued", "running", "done", "failed"], default: "queued" },
    startedAt: Date,
    finishedAt: Date,
    error: String
  },
  { timestamps: true }
);

export default mongoose.model("JobStatus", jobStatusSchema);
