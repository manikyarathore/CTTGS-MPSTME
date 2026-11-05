import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Built files go straight into the backend so the server (and the offline app) serves them.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { outDir: "../app/static/admin", emptyOutDir: true, chunkSizeWarningLimit: 900 },
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
});
