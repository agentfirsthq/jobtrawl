import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const target = "http://127.0.0.1:8787";

export default defineConfig({
  base: "./",
  plugins: [react()],
  build: { outDir: "dist" },
  server: { proxy: { "/api": target, "/feed.xml": target } },
});
