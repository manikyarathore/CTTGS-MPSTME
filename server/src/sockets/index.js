import { Server } from "socket.io";
import jwt from "jsonwebtoken";

let ioInstance = null;

export function initSocket(httpServer) {
  ioInstance = new Server(httpServer, {
    cors: { origin: process.env.CLIENT_ORIGIN || "*", credentials: true }
  });

  // Auth handshake: client passes the JWT it already has from /auth/login
  ioInstance.use((socket, next) => {
    try {
      const token = socket.handshake.auth?.token;
      if (!token) return next(new Error("No token provided"));
      const payload = jwt.verify(token, process.env.JWT_SECRET);
      socket.user = payload;
      next();
    } catch (err) {
      next(new Error("Invalid token"));
    }
  });

  ioInstance.on("connection", (socket) => {
    const { role, year, semester } = socket.user;

    // Everyone joins their relevant year/semester room so broadcasts stay scoped
    if (role === "student" && year && semester) {
      socket.join(`year:${year}:sem:${semester}`);
    }
    if (role === "admin") {
      socket.join("role:admin");
      // Admin can watch every room's live updates too
      for (let y = 1; y <= 4; y++) {
        for (let s = (y - 1) * 2 + 1; s <= y * 2; s++) {
          socket.join(`year:${y}:sem:${s}`);
        }
      }
    }
    if (role === "faculty") {
      socket.join(`faculty:${socket.user.id}`);
    }

    socket.on("disconnect", () => {});
  });

  return ioInstance;
}

export function getIO() {
  if (!ioInstance) throw new Error("Socket.io not initialized yet");
  return ioInstance;
}
