import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "node:path";

// La GUI e la pagina del renderer per le esportazioni video. Il motore serve `dist/` sulla 7340.
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: {
    outDir: "dist",
    emptyOutDir: true,
    rollupOptions: {
      input: {
        index: resolve(__dirname, "index.html"),
        export: resolve(__dirname, "export.html"),
      },
    },
  },
  server: {
    port: 5173,
    fs: { allow: [".."] },
    proxy: {
      "/api": "http://127.0.0.1:7340",
      "/llm": "http://127.0.0.1:7340",
      "/ws": { target: "ws://127.0.0.1:7340", ws: true },
    },
  },
});
