import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { readdirSync, readFileSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";

const require = createRequire(import.meta.url);
const load = process.argv[2] === "--load";
const command = load
  ? [join(dirname(require.resolve("vitest/package.json")), "vitest.mjs"), "run", "lib/agent/mock-load.integration.test.ts"]
  : [join(dirname(require.resolve("@playwright/test/package.json")), "cli.js"), "test", ...process.argv.slice(2)];
const migrations = fileURLToPath(new URL("../../../supabase/migrations/", import.meta.url));
const id = randomBytes(5).toString("hex");
const net = `cusis-e2e-${id}`;
const loadReport = load ? join(tmpdir(), `${net}-load.json`) : "";
const db = `${net}-db`;
const rest = `${net}-rest`;
const password = randomBytes(18).toString("hex");
const key = randomBytes(32).toString("hex");
const cleanup = [];

function docker(args, input) {
  const result = spawnSync("docker", args, { input, encoding: "utf8", windowsHide: true });
  if (result.error || result.status !== 0) throw new Error(result.stderr || result.error?.message || "Docker command failed");
  return result.stdout.trim();
}
async function waitFor(check) {
  for (let attempt = 0; attempt < 60; attempt++) {
    try { if (await check()) return; } catch { /* Container is still starting. */ }
    await delay(500);
  }
  throw new Error("Local AutoCUSIS test dependency did not start");
}

try {
  docker(["network", "create", net]);
  cleanup.push(["network", "rm", net]);
  docker(["run", "--rm", "-d", "--network", net, "--name", db, "-p", "127.0.0.1::5432",
    "-e", `POSTGRES_PASSWORD=${password}`, "supabase/postgres:17.12.0.002",
    "postgres", "-c", "listen_addresses=*", "-c", "shared_preload_libraries=pg_cron", "-c", "cron.database_name=postgres"]);
  cleanup.push(["stop", db]);
  await waitFor(() => { docker(["exec", db, "pg_isready", "-h", "127.0.0.1", "-U", "postgres", "-d", "postgres", "-q"]); return true; });
  const psql = ["exec", "-i", db, "psql", "-Xq", "-v", "ON_ERROR_STOP=1", "-U", "supabase_admin", "-d", "postgres"];
  for (const file of readdirSync(migrations).filter((name) => name.endsWith(".sql")).sort()) {
    docker(psql, readFileSync(join(migrations, file)));
  }
  docker(psql, readFileSync(new URL("./catalog.sql", import.meta.url)));
  docker(psql, readFileSync(new URL("./history-security.sql", import.meta.url)));
  const dbAddress = docker(["port", db, "5432/tcp"]);
  docker(["run", "--rm", "-d", "--network", net, "--name", rest, "-p", "127.0.0.1::3000",
    "-e", `PGRST_DB_URI=postgresql://postgres:${password}@${db}/postgres`,
    "-e", "PGRST_DB_SCHEMAS=cusis", "-e", "PGRST_DB_ANON_ROLE=anon",
    "-e", "PGRST_DB_MAX_ROWS=1000", "-e", `PGRST_JWT_SECRET=${key}`, "postgrest/postgrest:v14.18"]);
  cleanup.push(["stop", rest]);
  const restUrl = `http://${docker(["port", rest, "3000/tcp"])}`;
  await waitFor(async () => (await fetch(restUrl, { signal: AbortSignal.timeout(1000) })).ok);
  const child = spawn(process.execPath, command, {
    stdio: "inherit", env: { ...process.env, AUTOCUSIS_TEST_DB_URL: `postgresql://postgres:${password}@${dbAddress}/postgres?sslmode=disable`,
      AUTOCUSIS_TEST_REST_URL: restUrl, AUTOCUSIS_TEST_JWT_SECRET: key, AUTOCUSIS_TEST_LOAD_REPORT: loadReport },
  });
  const status = await new Promise((resolve, reject) => {
    child.on("error", reject);
    child.on("exit", (code) => resolve(code ?? 1));
  });
  if (status === 0 && loadReport) console.info(readFileSync(loadReport, "utf8"));
  process.exitCode = status;
} finally {
  for (const args of cleanup.reverse()) {
    try { docker(args); } catch { /* Preserve the test's exit status. */ }
  }
  if (loadReport) rmSync(loadReport, { force: true });
}
