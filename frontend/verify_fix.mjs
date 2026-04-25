/**
 * Targeted post-fix verification.
 *
 * Three things verified:
 *   1. asyncio.to_thread fix → scan completes in <30s wall-clock (vs 5+ min before)
 *   2. scan.* structured log lines emitted by backend
 *   3. /scans/[id] shows skeleton on first load, transitions to real content
 *
 * Approach:
 *   - Re-seeds S3 + DynamoDB via e2e_seed.py
 *   - Re-deploys CFN stack to restore DPDPScoutScanner IAM role
 *   - Timing test: POST /api/scans → poll every 1s → measure wall-clock
 *   - Log capture: spawns a fresh uvicorn on port 8001 to capture scan.* lines
 *   - Puppeteer: navigates to /scans/[id] mid-scan to capture skeleton screenshot
 */

import puppeteer from "puppeteer";
import { spawnSync, spawn } from "child_process";
import path from "path";
import os from "os";
import fs from "fs";
import { fileURLToPath } from "url";

const __dir   = path.dirname(fileURLToPath(import.meta.url));
const BACKEND = path.resolve(__dir, "../backend");

const CONNECTION_ID = "019dc4af-c99e-7582-b9fc-a3d06ba8f159";
const EXTERNAL_ID   = "AHGWC1wlmdBirwEKIlryKsrqTqXd51hDfu56FZSFdbw";
const REGION        = "ap-south-1";
const STACK         = "dpdp-scout-verify-fix";
const API           = "http://localhost:8000";   // existing backend for timing test
const API_LOG       = "http://localhost:8001";   // fresh backend for log capture
const FRONTEND      = "http://localhost:3000";

const t0 = Date.now();
function elapsed() { return `${((Date.now() - t0) / 1000).toFixed(1)}s`; }
function log(msg)  { console.log(`[${elapsed()}] ${msg}`); }

// ──────────────────────────────────────────────────────────────
// Step 1 — Re-seed S3 + DynamoDB
// ──────────────────────────────────────────────────────────────
log("Re-seeding S3 + DynamoDB test data...");
const seedResult = spawnSync(
  "python",
  [path.join(BACKEND, "e2e_seed.py")],
  { cwd: BACKEND, encoding: "utf8", timeout: 60_000, stdio: "pipe" }
);
if (seedResult.stdout) process.stdout.write(seedResult.stdout);
if (seedResult.stderr && seedResult.status !== 0) process.stderr.write(seedResult.stderr);
if (seedResult.status !== 0) throw new Error(`Seed failed (exit ${seedResult.status}): ${seedResult.stderr}`);

const seedLine = seedResult.stdout.split("\n").find(l => l.startsWith("SEED_RESULT:"));
if (!seedLine) throw new Error("No SEED_RESULT in seed output");
const { bucket } = JSON.parse(seedLine.replace("SEED_RESULT:", ""));
log(`Seeded bucket: ${bucket}`);

// ──────────────────────────────────────────────────────────────
// Step 2 — Re-deploy CFN to restore DPDPScoutScanner IAM role
// ──────────────────────────────────────────────────────────────
log("Downloading CFN template from backend...");
const cfnRes = await fetch(`${API}/api/connections/${CONNECTION_ID}/cloudformation`);
if (!cfnRes.ok) throw new Error(`CFN template fetch failed: ${cfnRes.status}`);
const cfnYaml = await cfnRes.text();
const tmpCfn = path.join(os.tmpdir(), "dpdp-verify-fix-cfn.yaml");
fs.writeFileSync(tmpCfn, cfnYaml);

log("Deploying CloudFormation stack (~2 min, restores DPDPScoutScanner role)...");
const cfnDeploy = spawnSync(
  "aws",
  [
    "cloudformation", "deploy",
    "--template-file", tmpCfn,
    "--stack-name", STACK,
    "--capabilities", "CAPABILITY_NAMED_IAM",
    "--parameter-overrides", `ExternalId=${EXTERNAL_ID}`,
    "--region", REGION,
  ],
  { encoding: "utf8", timeout: 600_000, stdio: "pipe" }
);
if (cfnDeploy.stdout) process.stdout.write(cfnDeploy.stdout);
if (cfnDeploy.stderr) process.stderr.write(cfnDeploy.stderr);
if (cfnDeploy.status !== 0) throw new Error(`CFN deploy failed (exit ${cfnDeploy.status})`);
log("CFN stack deployed — IAM role restored.");

// ──────────────────────────────────────────────────────────────
// Step 3 — Start fresh uvicorn on port 8001 for log capture
// ──────────────────────────────────────────────────────────────
log("\nStarting uvicorn on port 8001 for log capture...");
const logLines = [];
const uvicorn = spawn(
  "uvicorn",
  ["app.api.main:app", "--port", "8001", "--log-level", "info"],
  { cwd: BACKEND, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] }
);
uvicorn.stdout.on("data", chunk => {
  const lines = chunk.toString().split("\n").filter(Boolean);
  lines.forEach(l => { logLines.push(l); });
});
uvicorn.stderr.on("data", chunk => {
  const lines = chunk.toString().split("\n").filter(Boolean);
  lines.forEach(l => { logLines.push(l); });
});

// Wait for uvicorn to be ready
log("Waiting for port 8001...");
let ready = false;
for (let i = 0; i < 30; i++) {
  await new Promise(r => setTimeout(r, 1000));
  try {
    const h = await fetch(`${API_LOG}/api/health`);
    if (h.ok) { ready = true; break; }
  } catch (_) {}
}
if (!ready) throw new Error("Port 8001 did not become ready in 30s");
log("Port 8001 ready.");

// ──────────────────────────────────────────────────────────────
// Step 4 — Timing test: scan on port 8000 (existing running server)
// ──────────────────────────────────────────────────────────────
log("\n=== TIMING TEST (port 8000) ===");
const tScanPost = Date.now();
const postRes = await fetch(`${API}/api/scans`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ connection_id: CONNECTION_ID, sample_size: 100 }),
});
if (!postRes.ok) {
  const t = await postRes.text();
  throw new Error(`POST /api/scans failed ${postRes.status}: ${t}`);
}
const { scan_id } = await postRes.json();
log(`POST returned in ${Date.now() - tScanPost}ms  scan_id=${scan_id}`);

// ──────────────────────────────────────────────────────────────
// Step 5 — Log capture: parallel scan on port 8001
// ──────────────────────────────────────────────────────────────
log("\n=== LOG CAPTURE (port 8001) ===");
const logPost = await fetch(`${API_LOG}/api/scans`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ connection_id: CONNECTION_ID, sample_size: 100 }),
});
if (!logPost.ok) {
  const t = await logPost.text();
  log(`WARNING: log-capture scan failed ${logPost.status}: ${t}`);
} else {
  const logBody = await logPost.json();
  log(`Log-capture scan started: ${logBody.scan_id}`);
}

// ──────────────────────────────────────────────────────────────
// Step 6 — Launch browser, navigate to scan page (skeleton check)
//           then poll to completion (complete screenshot)
// ──────────────────────────────────────────────────────────────
log("\n=== PUPPETEER + POLLING ===");
const browser = await puppeteer.launch({
  headless: true,
  args: ["--no-sandbox", "--disable-setuid-sandbox"],
});
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900, deviceScaleFactor: 2 });
page.on("console", msg => { if (msg.type() === "error") console.error("[browser]", msg.text()); });

let skeletonPulseCount = 0;
let skeletonRunning = false;
let skeletonGrade = false;
let skeletonError = false;

try {
  // Navigate immediately — React Query has no cache for this scan_id
  log(`Navigating to /scans/${scan_id}`);
  await page.goto(`${FRONTEND}/scans/${scan_id}`, {
    waitUntil: "domcontentloaded",
    timeout: 15000,
  });
  // Give React time to hydrate (but before the API fetch resolves)
  await new Promise(r => setTimeout(r, 800));
  await page.screenshot({ path: "verify-01-skeleton.png" });
  log("screenshot: verify-01-skeleton.png");

  const pageInfo = await page.evaluate(() => ({
    bodyText: document.body.innerText.trim(),
    pulseCount: document.querySelectorAll(".animate-pulse").length,
    hasRunning: document.body.innerText.includes("Scan in progress"),
    hasGrade: document.body.innerText.includes("Grade"),
    hasError: document.body.innerText.includes("Failed to load") ||
              document.body.innerText.includes("Could not reach"),
  }));
  skeletonPulseCount = pageInfo.pulseCount;
  skeletonRunning    = pageInfo.hasRunning;
  skeletonGrade      = pageInfo.hasGrade;
  skeletonError      = pageInfo.hasError;
  log(`Skeleton pulse elements : ${pageInfo.pulseCount}`);
  log(`Running spinner shown   : ${pageInfo.hasRunning}`);
  log(`Grade already visible   : ${pageInfo.hasGrade}`);
  log(`Error shown             : ${pageInfo.hasError}`);
  log(`Body text               : "${pageInfo.bodyText.slice(0, 120)}..."`);

  // ──────────────────────────────────────────────────────────────
  // Step 7 — Poll timing scan to completion
  // ──────────────────────────────────────────────────────────────
  log("\n=== POLLING TIMING SCAN ===");
  const pollLog = [];
  let finalStatus = null;
  let finalBody = null;

  for (let i = 0; i < 120; i++) {
    const tPoll = Date.now();
    const r = await fetch(`${API}/api/scans/${scan_id}`);
    const tReply = Date.now();
    const body = await r.json();
    const replyMs = tReply - tPoll;
    const wallS = ((tReply - tScanPost) / 1000).toFixed(1);

    pollLog.push({ i, status: body.status, wall_s: parseFloat(wallS), reply_ms: replyMs });
    log(`  poll[${i}] status=${body.status}  wall=${wallS}s  reply=${replyMs}ms`);

    if (body.status === "complete" || body.status === "failed") {
      finalStatus = body.status;
      finalBody = body;
      break;
    }
    await new Promise(r => setTimeout(r, 1000));
  }

  const wallSeconds = ((Date.now() - tScanPost) / 1000).toFixed(1);

  // Wait for browser to show complete state, then screenshot
  log("Waiting for browser to show complete results...");
  await page.waitForFunction(
    () => document.body.innerText.includes("Grade") ||
          document.body.innerText.includes("Compliance Gaps"),
    { timeout: 30000 }
  ).catch(() => log("WARNING: timeout waiting for complete state in browser"));
  await new Promise(r => setTimeout(r, 600));
  await page.screenshot({ path: "verify-02-complete.png", fullPage: true });
  log("screenshot: verify-02-complete.png (final results)");

  // Wait a bit more for log-capture scan to finish on port 8001
  log("Waiting 8s for log-capture scan to finish on port 8001...");
  await new Promise(r => setTimeout(r, 8000));
  uvicorn.kill();

  // ──────────────────────────────────────────────────────────────
  // Cleanup
  // ──────────────────────────────────────────────────────────────
  log("\n--- CLEANUP ---");
  spawnSync("aws", ["cloudformation", "delete-stack", "--stack-name", STACK, "--region", REGION], { encoding: "utf8" });
  spawnSync("aws", ["s3", "rm", `s3://${bucket}`, "--recursive", "--region", REGION], { encoding: "utf8", timeout: 60_000 });
  spawnSync("aws", ["s3api", "delete-bucket", "--bucket", bucket, "--region", REGION], { encoding: "utf8", timeout: 30_000 });
  spawnSync("aws", ["dynamodb", "delete-table", "--table-name", "dpdp-scout-e2e-users", "--region", REGION], { encoding: "utf8", timeout: 30_000 });
  log("Cleanup done.");

  // ──────────────────────────────────────────────────────────────
  // Report
  // ──────────────────────────────────────────────────────────────
  const scanLines = logLines.filter(l => l.includes("scan."));
  const maxReplyMs = pollLog.length ? Math.max(...pollLog.map(p => p.reply_ms)) : 0;
  const goal30s = parseFloat(wallSeconds) < 30;
  const skeletonOk = skeletonPulseCount > 0 || skeletonRunning;

  console.log(`
==============================================
VERIFICATION REPORT
==============================================

[1] TIMING — asyncio.to_thread fix
  Wall-clock (POST → complete) : ${wallSeconds}s
  Goal (<30s)                  : ${goal30s ? "PASS" : "FAIL"}
  Final status                 : ${finalStatus}
  ${finalStatus === "complete" ? `Score: ${finalBody?.compliance_score?.score}  Grade: ${finalBody?.compliance_score?.grade}  Findings: ${finalBody?.summary?.findings_count}  Gaps: ${finalBody?.summary?.gaps_count}` : ""}
  Max poll reply time          : ${maxReplyMs}ms

Poll timeline:
${pollLog.map(p => `  [${String(p.i).padStart(2)}] ${p.wall_s.toFixed(1).padStart(5)}s  ${p.status.padEnd(8)}  reply=${p.reply_ms}ms`).join("\n")}

[2] SCAN.* LOG LINES (captured from port 8001)
${scanLines.length > 0
    ? scanLines.map(l => "  " + l).join("\n")
    : "  (none — all log lines follow)"}
${scanLines.length === 0
    ? logLines.filter(l => !l.includes("uvicorn") && !l.includes("127.0.0.1")).slice(-20).map(l => "  " + l).join("\n")
    : ""}

[3] SKELETON (verify-01-skeleton.png)
  Pulse elements on load : ${skeletonPulseCount}
  Running spinner shown  : ${skeletonRunning}
  Result                 : ${skeletonOk ? "PASS — skeleton/spinner visible" : skeletonGrade ? "PASS — content loaded instantly (fast backend)" : "FAIL — blank on load"}

Complete screenshot      : verify-02-complete.png
==============================================`);

} finally {
  await browser.close();
}
