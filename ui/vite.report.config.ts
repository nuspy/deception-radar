import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "node:path";

// La pagina HTML delle uscite: un solo script classico (IIFE) e un solo foglio di stile, che
// il motore incolla dentro `report.html`. Così la pagina si apre con un doppio clic (file://),
// dove gli script a moduli sono bloccati.
export default defineConfig({
  plugins: [react()],
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    outDir: "dist-report",
    emptyOutDir: true,
    cssCodeSplit: false,
    assetsInlineLimit: 100_000_000,
    lib: {
      entry: resolve(__dirname, "src/report/main.tsx"),
      name: "RadarReport",
      formats: ["iife"],
      fileName: () => "report.js",
    },
    rollupOptions: { output: { assetFileNames: "report.[ext]" } },
  },
});
