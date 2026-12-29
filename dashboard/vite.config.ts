import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  // npm run dev reads .env at the repo root. Every test sets its own values.
  envDir: mode === "development" ? ".." : false,
  server: {
    proxy: { "/api": process.env.UNDERCOVER_API ?? "http://127.0.0.1:8000" },
  },
  test: {
    environment: "jsdom",
    setupFiles: "src/setupTests.ts",
    env: {
      VITE_SUPABASE_URL: "https://project.supabase.test",
      VITE_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_test",
    },
    coverage: {
      include: ["src/**"],
      exclude: ["src/main.tsx", "src/**/*.d.ts"],
      thresholds: { statements: 80 },
    },
  },
}));
