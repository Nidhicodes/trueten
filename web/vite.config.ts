import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Built files go inside the Python package so `python -m fitrec.demo` serves them with no Node installed.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: "./",
  build: { outDir: "../src/fitrec/web_dist", emptyOutDir: true, chunkSizeWarningLimit: 1200 },
  server: { host: "127.0.0.1", proxy: { "/api": "http://127.0.0.1:8765" } },
});
