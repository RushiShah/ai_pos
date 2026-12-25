import { defineConfig } from "@playwright/test";

const python = process.platform === "win32" ? ".venv\\Scripts\\python" : ".venv/bin/python";
const env = { APP_ENV: "development", SSO_MOCK: "1" };

export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 15_000 }, // a busy machine can take more than the default 5s to show a new page
  use: { baseURL: "http://localhost:3000" },
  webServer: [
    { command: `${python} -m alembic upgrade head && ${python} -m uvicorn --factory app.main:create_app --port 8000`,
      cwd: "../backend", url: "http://127.0.0.1:8000/api/v1/health", env, reuseExistingServer: false },
    { command: "npm run start", url: "http://localhost:3000/login", reuseExistingServer: false },
  ],
});
