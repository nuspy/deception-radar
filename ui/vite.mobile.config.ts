import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "node:path";
import { copyFileSync, mkdirSync, readdirSync } from "node:fs";

// La pagina del telefono, servita dall'app Flutter da 127.0.0.1 (contesto sicuro: la fotocamera
// funziona nel WebView). Porta con sé i file wasm di MediaPipe e il modello del volto, per
// l'analisi autonoma senza rete.
function copyAssets(): Plugin {
  return {
    name: "copy-mediapipe",
    closeBundle() {
      const out = resolve(__dirname, "dist-mobile");
      mkdirSync(resolve(out, "wasm"), { recursive: true });
      mkdirSync(resolve(out, "models"), { recursive: true });
      const wasm = resolve(__dirname, "node_modules/@mediapipe/tasks-vision/wasm");
      for (const f of readdirSync(wasm)) copyFileSync(resolve(wasm, f), resolve(out, "wasm", f));
      copyFileSync(resolve(__dirname, "../models/face_landmarker.task"), resolve(out, "models/face_landmarker.task"));
    },
  };
}

export default defineConfig({
  plugins: [react(), copyAssets()],
  base: "./",
  build: {
    outDir: "dist-mobile",
    emptyOutDir: true,
    rollupOptions: { input: { mobile: resolve(__dirname, "mobile.html") } },
  },
});
