import { defineConfig } from "@playwright/test";
import os from "node:os";
import path from "node:path";
import { AGENT_SERVICE, API_KEY, AUTH_SERVICE, JUDGE } from "./e2e/api";
import { DANA_SIGNED_IN } from "./e2e/handlers";

// The end-to-end tests change claims, so they run on a backend and dashboard
// of their own, with a freshly seeded database, apart from npm run dev.
const database = path.join(os.tmpdir(), "undercover-e2e.db");

// These start the agent's work, and the app keeps one piece of it going at a time.
const STARTS_WORK = /(run|scoreboard|improvement)\.spec\.ts/;
const SIGNED_IN = {
  dependencies: ["sign in"],
  use: { storageState: DANA_SIGNED_IN },
};

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  reporter: "list",
  use: { baseURL: "http://localhost:5174" },
  projects: [
    { name: "sign in", testMatch: "sign-in.setup.ts" },
    { ...SIGNED_IN, name: "dashboard", testIgnore: STARTS_WORK },
    { ...SIGNED_IN, name: "one at a time", testMatch: STARTS_WORK, workers: 1 },
  ],
  webServer: [
    {
      command: "node e2e/agent-service.ts",
      url: `${AGENT_SERVICE}/ping`,
      reuseExistingServer: false,
    },
    {
      command: "node e2e/auth-service.ts",
      url: AUTH_SERVICE,
      reuseExistingServer: false,
    },
    {
      command: "node e2e/judge.ts",
      url: JUDGE,
      reuseExistingServer: false,
    },
    {
      command:
        "uv run -m backend.seed && uv run -m uvicorn backend.main:app --port 8001",
      url: "http://127.0.0.1:8001/api/health",
      env: {
        UNDERCOVER_DB: database,
        DATABASE_URL: "",
        UNDERCOVER_AGENT: AGENT_SERVICE,
        UNDERCOVER_AGENT_RUNTIME: "",
        UNDERCOVER_API_KEY: API_KEY,
        VITE_SUPABASE_URL: AUTH_SERVICE,
        OPENROUTER_ORIGIN: JUDGE,
        OPENROUTER_API_KEY: "e2e",
        MODEL_NAME: "",
      },
      reuseExistingServer: false,
    },
    {
      command: "npx vite dashboard --mode e2e --port 5174 --strictPort",
      url: "http://localhost:5174",
      env: {
        UNDERCOVER_API: "http://127.0.0.1:8001",
        VITE_SUPABASE_URL: AUTH_SERVICE,
        VITE_SUPABASE_PUBLISHABLE_KEY: "e2e",
      },
      reuseExistingServer: false,
    },
  ],
});
