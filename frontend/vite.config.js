import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The browser talks to /api/* on the Vite dev server, which forwards to FastAPI.
// Same origin for the browser => no CORS setup needed on the backend.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.API_URL || "http://localhost:8000",
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ""),
        timeout: 180000, // LLM answers can be slow
        proxyTimeout: 180000,
      },
    },
  },
});
