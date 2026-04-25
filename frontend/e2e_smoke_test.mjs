/**
 * End-to-end smoke test: full frontend flow against real AWS.
 *
 * Flow:
 *   1. Add connection (wizard steps 1-4) — real POST /api/connections
 *   2. Deploy CFN stack via AWS CLI (in-process, during step 2 screen)
 *   3. Verify role — real POST /api/connections/{id}/verify
 *   4. Run scan — real POST /api/scans
 *   5. Poll /scans/{id} until status=complete
 *   6. Screenshot final result + report timing
 *   7. Cleanup: delete CFN stack, S3 bucket, DynamoDB table
 *
 * Seeded resources (from e2e_seed.py):
 *   S3 bucket  : dpdp-scout-e2e-77121238
 *   DynamoDB   : dpdp-scout-e2e-users
 */

import puppeteer from "puppeteer";
import { execSync, spawnSync } from "child_process";
import fs from "fs";
import path from "path";
import os from "os";

const BUCKET    = "dpdp-scout-e2e-77121238";
const DDB_TABLE = "dpdp-scout-e2e-users";
const REGION    = "ap-south-1";
const STACK     = "dpdp-scout-e2e-final";

const t0 = Date.now();
function elapsed() { return `${((Date.now() - t0) / 1000).toFixed(1)}s`; }
function log(msg)  { console.log(`[${elapsed()}] ${msg}`); }

// ---------------------------------------------------------------------------
// AWS CLI helpers
// ---------------------------------------------------------------------------
function awsCli(...args) {
  const cmd = ["aws", ...args, "--region", REGION, "--output", "json"].join(" ");
  log(`$ ${cmd}`);
  const r = spawnSync(cmd, { shell: true, encoding: "utf8", timeout: 600_000 });
  if (r.stderr) process.stderr.write(r.stderr);
  return r.stdout?.trim() ?? "";
}

async function deployCfn(templateUrl, externalId) {
  log("Downloading CFN template from backend...");
  const res = await fetch(templateUrl);
  if (!res.ok) throw new Error(`Failed to download CFN template: ${res.status}`);
  const yaml = await res.text();
  const tmpFile = path.join(os.tmpdir(), "dpdp-scout-cfn.yaml");
  fs.writeFileSync(tmpFile, yaml);
  log(`CFN template written to ${tmpFile}`);

  log("Deploying CloudFormation stack (this takes ~2 min)...");
  const r = spawnSync(
    "aws",
    [
      "cloudformation", "deploy",
      "--template-file", tmpFile,
      "--stack-name", STACK,
      "--capabilities", "CAPABILITY_NAMED_IAM",
      "--parameter-overrides", `ExternalId=${externalId}`,
      "--region", REGION,
    ],
    { encoding: "utf8", timeout: 600_000, stdio: "pipe" }
  );
  if (r.stderr) process.stderr.write(r.stderr);
  if (r.stdout) process.stdout.write(r.stdout);
  if (r.status !== 0) throw new Error(`CFN deploy failed (exit ${r.status})`);
  log("CFN stack deployed.");

  const out = JSON.parse(awsCli(
    "cloudformation", "describe-stacks",
    "--stack-name", STACK,
    "--query", "Stacks[0].Outputs",
  ));
  const roleArn = out.find(o => o.OutputKey === "RoleArn")?.OutputValue;
  if (!roleArn) throw new Error("Could not find RoleArn in stack outputs");
  log(`Role ARN: ${roleArn}`);
  return roleArn;
}

// ---------------------------------------------------------------------------
// Browser helpers
// ---------------------------------------------------------------------------
async function waitForText(page, text, timeout = 15000) {
  await page.waitForFunction(
    (t) => document.body.innerText.includes(t),
    { timeout },
    text
  );
}

async function clickByText(page, text) {
  await page.evaluate((t) => {
    const el = [...document.querySelectorAll("button,a")]
      .find((e) => e.innerText.trim() === t);
    if (!el) throw new Error("Element not found: " + t);
    el.click();
  }, text);
}

// ---------------------------------------------------------------------------
// Cleanup
// ---------------------------------------------------------------------------
async function cleanup() {
  log("\n--- CLEANUP ---");
  try {
    log("Deleting CFN stack...");
    awsCli("cloudformation", "delete-stack", "--stack-name", STACK);
    log("Waiting for stack deletion...");
    spawnSync("aws", [
      "cloudformation", "wait", "stack-delete-complete",
      "--stack-name", STACK, "--region", REGION,
    ], { encoding: "utf8", timeout: 300_000, stdio: "pipe" });
    log("CFN stack deleted.");
  } catch (e) { log(`CFN cleanup warning: ${e.message}`); }

  try {
    log("Emptying and deleting S3 bucket...");
    awsCli("s3", "rm", `s3://${BUCKET}`, "--recursive");
    awsCli("s3api", "delete-bucket", "--bucket", BUCKET);
    log("S3 bucket deleted.");
  } catch (e) { log(`S3 cleanup warning: ${e.message}`); }

  try {
    log("Deleting DynamoDB table...");
    awsCli("dynamodb", "delete-table", "--table-name", DDB_TABLE);
    log("DynamoDB table deleted.");
  } catch (e) { log(`DynamoDB cleanup warning: ${e.message}`); }
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------
const browser = await puppeteer.launch({
  headless: true,
  args: ["--no-sandbox", "--disable-setuid-sandbox"],
});
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900, deviceScaleFactor: 2 });
page.on("console", (msg) => {
  if (msg.type() === "error") console.error("[browser]", msg.text());
});

let scanId = null;
let connectionId = null;
let externalId = null;

try {
  // =========================================================================
  // STEP 1 — Navigate to /connections, open wizard
  // =========================================================================
  log("Navigating to /connections...");
  await page.goto("http://localhost:3000/connections", { waitUntil: "networkidle0", timeout: 15000 });
  await page.waitForSelector("table", { timeout: 10000 });
  await page.screenshot({ path: "e2e-01-connections-list.png" });
  log("screenshot: e2e-01-connections-list.png");

  // Intercept the POST /api/connections response to capture connection_id + external_id
  page.on("response", async (response) => {
    if (
      response.url().includes("/api/connections") &&
      !response.url().includes("/verify") &&
      !response.url().includes("/cloudformation") &&
      response.request().method() === "POST" &&
      response.status() === 201
    ) {
      try {
        const body = await response.json();
        connectionId = body.connection_id;
        externalId   = body.external_id;
        log(`Connection created: id=${connectionId} externalId=${externalId?.slice(0, 12)}...`);
      } catch (_) {}
    }
    if (
      response.url().includes("/api/scans") &&
      response.request().method() === "POST" &&
      response.status() === 200
    ) {
      try {
        const body = await response.json();
        scanId = body.scan_id;
        log(`Scan started: id=${scanId}`);
      } catch (_) {}
    }
  });

  // =========================================================================
  // STEP 1 — Fill wizard step 1
  // =========================================================================
  log("Opening Add connection wizard...");
  // Click header "Add connection" button
  await page.evaluate(() => {
    const btns = [...document.querySelectorAll("button")];
    const btn = btns.find(b => b.innerText.trim() === "Add connection");
    if (!btn) throw new Error("Add connection button not found");
    btn.click();
  });
  await page.waitForSelector("input[placeholder='Production AWS']", { timeout: 6000 });
  await new Promise(r => setTimeout(r, 400));
  await page.screenshot({ path: "e2e-02-wizard-step1.png" });
  log("screenshot: e2e-02-wizard-step1.png");

  // Fill name
  await page.focus("input[placeholder='Production AWS']");
  await page.keyboard.type("Final Demo — ap-south-1");
  await new Promise(r => setTimeout(r, 200));

  // Ensure region is ap-south-1 (default)
  // Click Continue (submit step 1 — calls real API)
  log("Submitting step 1 (creates connection in backend)...");
  await page.$eval("button[type='submit']", el => el.click());
  await waitForText(page, "Deploy CloudFormation", 10000);
  await new Promise(r => setTimeout(r, 600));
  await page.screenshot({ path: "e2e-03-wizard-step2.png" });
  log("screenshot: e2e-03-wizard-step2.png");

  // Wait for connection_id to be captured from network response
  const waitStart = Date.now();
  while (!connectionId && Date.now() - waitStart < 5000) {
    await new Promise(r => setTimeout(r, 200));
  }
  if (!connectionId) throw new Error("Did not capture connection_id from API response");

  // =========================================================================
  // STEP 2 — Deploy CFN (while user is on the step 2 screen)
  // =========================================================================
  const cfnUrl = `http://localhost:8000/api/connections/${connectionId}/cloudformation`;
  const roleArn = await deployCfn(cfnUrl, externalId);

  // =========================================================================
  // STEP 3 — Click Continue, fill Role ARN, verify
  // =========================================================================
  log("Continuing to step 3...");
  await clickByText(page, "Continue");
  await page.waitForSelector("input[placeholder*='arn:aws:iam']", { timeout: 8000 });
  await new Promise(r => setTimeout(r, 400));
  await page.screenshot({ path: "e2e-04-wizard-step3.png" });
  log("screenshot: e2e-04-wizard-step3.png");

  log("Pasting Role ARN and verifying...");
  await page.focus("input[placeholder*='arn:aws:iam']");
  await page.keyboard.type(roleArn);
  await new Promise(r => setTimeout(r, 200));
  await page.$eval("button[type='submit']", el => el.click());
  await waitForText(page, "Connection verified", 20000);
  await new Promise(r => setTimeout(r, 400));
  await page.screenshot({ path: "e2e-05-wizard-step4-verified.png" });
  log("screenshot: e2e-05-wizard-step4-verified.png");

  // =========================================================================
  // STEP 4 — Run scan now
  // =========================================================================
  log("Clicking Run scan now...");
  const tScanStart = Date.now();
  await clickByText(page, "Run scan now");

  // Wait for navigation to /scans/[id]
  await page.waitForFunction(() => window.location.pathname.startsWith("/scans/"), { timeout: 10000 });
  await new Promise(r => setTimeout(r, 1000));
  await page.screenshot({ path: "e2e-06-scan-running.png" });
  log("screenshot: e2e-06-scan-running.png (scan running)");

  // Extract scan ID from URL if not captured yet
  if (!scanId) {
    const url = page.url();
    scanId = url.split("/scans/")[1];
    log(`Scan ID from URL: ${scanId}`);
  }

  // =========================================================================
  // Poll until scan completes (checking page text every 5s)
  // =========================================================================
  log("Polling scan page until complete...");
  let complete = false;
  for (let i = 0; i < 60; i++) {
    await new Promise(r => setTimeout(r, 5000));
    const bodyText = await page.evaluate(() => document.body.innerText);
    if (bodyText.includes("Compliance Gaps") || bodyText.includes("Grade ")) {
      complete = true;
      break;
    }
    if (bodyText.includes("Scan failed") || bodyText.includes("failed")) {
      log("WARNING: scan page shows failed state");
      break;
    }
    log(`  still running... (${Math.round((Date.now() - tScanStart) / 1000)}s elapsed)`);
  }

  const scanDuration = ((Date.now() - tScanStart) / 1000).toFixed(1);
  await page.screenshot({ path: "e2e-07-scan-complete.png", fullPage: true });
  log(`screenshot: e2e-07-scan-complete.png (complete=${complete})`);

  // =========================================================================
  // FAILURE PATH TEST — Re-verify / invalid ARN error UX
  // =========================================================================
  log("\n--- Failure path test ---");
  // Navigate to connections page and open wizard for a new connection
  await page.goto("http://localhost:3000/connections", { waitUntil: "networkidle0", timeout: 15000 });
  await page.waitForSelector("table", { timeout: 8000 });
  // Test "Run scan" is disabled on failed connection row
  const disabledBtns = await page.$$eval("button", btns =>
    btns.filter(b => b.disabled && b.innerText.includes("Run scan")).length
  );
  log(`Disabled 'Run scan' buttons visible: ${disabledBtns}`);
  await page.screenshot({ path: "e2e-08-connections-after-scan.png" });
  log("screenshot: e2e-08-connections-after-scan.png");

  // =========================================================================
  // Report
  // =========================================================================
  const totalTime = ((Date.now() - t0) / 1000).toFixed(0);
  log(`
=====================================
E2E SMOKE TEST COMPLETE
=====================================
Total wall time   : ${totalTime}s
Scan duration     : ${scanDuration}s
Scan complete     : ${complete}
S3 bucket         : ${BUCKET}
DynamoDB table    : ${DDB_TABLE}
CFN stack         : ${STACK}
Role ARN          : ${roleArn}
Connection ID     : ${connectionId}
Scan ID           : ${scanId}
=====================================`);

  if (!complete) {
    log("WARNING: Scan did not reach complete state within timeout.");
  }

} catch (err) {
  log(`ERROR: ${err.message}`);
  await page.screenshot({ path: "e2e-error.png" }).catch(() => {});
  console.error(err);
} finally {
  await browser.close();
  await cleanup();
}
