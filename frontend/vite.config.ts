import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        // Charts in their own chunk: the rest of the app does not wait for them.
        manualChunks: { charts: ["recharts"], vendor: ["react", "react-dom", "react-router", "@tanstack/react-query"] },
      },
    },
  },
  server: {
    // Local development outside Docker: forward /api to a locally running backend.
    proxy: { "/api": "http://localhost:8000" },
    // Vitest only: a test compares public/common-passwords.txt with the backend's list.
    ...((globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env.VITEST
      ? { fs: { allow: [".."] } }
      : {}),
  },
  test: {
    environment: "jsdom",
    globals: true,
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
