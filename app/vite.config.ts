import { resolve } from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss()],
  clearScreen: false,
  // never watch the Rust build folder: Windows locks files there while cargo compiles (EBUSY)
  server: { port: 1420, strictPort: true, watch: { ignored: ["**/src-tauri/**", "**/node_modules/**"] } },
  envPrefix: ["VITE_", "TAURI_"],
  build: { chunkSizeWarningLimit: 6000 },
  resolve: { alias: { "@": resolve(import.meta.dirname, "./src") } },
})
