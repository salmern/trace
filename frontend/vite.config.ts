import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The backend (FastAPI) is served from the same Cloud Run service in
// production; in dev, proxy /api to the local backend.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8080",
      "/pubsub": "http://localhost:8080",
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
  },
});
