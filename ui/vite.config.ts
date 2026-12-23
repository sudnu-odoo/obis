/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the backend runs on its own port (`make dev`); the UI forwards /api to it.
const backend = `http://127.0.0.1:${process.env.ODOO_AI_PORT ?? "1421"}`;

export default defineConfig({
  plugins: [react()],
  clearScreen: false,
  server: { port: 1420, strictPort: true, proxy: { "/api": { target: backend, ws: true } } },
  define: { "process.env.IS_PREACT": JSON.stringify("false") },
  test: {
    environment: "jsdom",
    setupFiles: ["src/test/setup.ts"],
    css: false,
    // Excalidraw's ESM build has extension-less imports that Node cannot resolve on its own.
    server: { deps: { inline: ["@excalidraw/excalidraw"] } },
  },
});
