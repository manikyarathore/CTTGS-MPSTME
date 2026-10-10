import "dotenv/config";
import bcrypt from "bcryptjs";
import mongoose from "mongoose";
import { connectDB } from "../config/db.js";
import User from "../models/User.js";

// Usage: npm run create-admin -- <email> <password> [name]
// Creates the first admin (or resets an existing admin's password).
const [email, password, name = "Admin"] = process.argv.slice(2);

if (!email || !password) {
  console.error("Usage: npm run create-admin -- <email> <password> [name]");
  process.exit(1);
}
if (password.length < 8) {
  console.error("Password must be at least 8 characters");
  process.exit(1);
}

await connectDB();
const passwordHash = await bcrypt.hash(password, 10);
await User.findOneAndUpdate(
  { email: email.toLowerCase() },
  { name, email: email.toLowerCase(), passwordHash, role: "admin" },
  { upsert: true, new: true }
);
console.log(`[create-admin] admin ready: ${email.toLowerCase()}`);
await mongoose.disconnect();
