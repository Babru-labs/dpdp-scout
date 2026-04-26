#!/usr/bin/env node
/**
 * DPDP Scout — demo walkthrough video recorder.
 *
 * Records a 1920×1080 Playwright session covering the full product flow:
 *   /connections → Add Connection wizard (4 steps) → Scan page → PDF export → open report
 *
 * AWS calls (verify, scan) are mocked so no real credentials are needed.
 * The POST /api/connections call hits the real backend so the wizard uses
 * a genuine external_id and cloudformation_url.
 *
 * Prerequisites:
 *   npm install --save-dev playwright
 *   npx playwright install chromium
 *   Both dev servers running:
 *     backend:  uvicorn app.api.main:app --reload --port 8000
 *     frontend: npm run dev
 *
 * Usage:
 *   node demo_walkthrough.mjs
 *   (or: npm run demo)
 *
 * Output:
 *   ../assets/videos/dpdp-scout-demo.mp4  — if ffmpeg is on PATH
 *   ../assets/videos/dpdp-scout-demo.webm — fallback if ffmpeg is missing
 */

import { chromium } from 'playwright';
import { execSync, spawnSync } from 'child_process';
import fs from 'fs';
import path from 'path';
import { fileURLToPath, pathToFileURL } from 'url';

const __dirname    = path.dirname(fileURLToPath(import.meta.url));
const VIDEOS_DIR   = path.resolve(__dirname, '..', 'assets', 'videos');
const BACKEND_DIR  = path.resolve(__dirname, '..', 'backend');
const BASE_URL     = 'http://localhost:3000';
const API_BASE     = 'http://localhost:8000';
const DEMO_SCAN_ID  = 'aabbccdd-1234-5678-abcd-ef0123456789';
const MOCK_ROLE_ARN = 'arn:aws:iam::123456789012:role/DPDPScoutReadOnly';
const DEMO_PDF_NAME = 'demo-scan-report.pdf';
const DEMO_PDF_PATH = path.join(VIDEOS_DIR, DEMO_PDF_NAME);

// Pre-generate a PDF that matches exactly what the video shows (grade D, 12 findings, 6 gaps).
// generate_demo_pdf.py calls the backend's generate_scan_pdf() with the same mock data.
const venvPython = path.join(BACKEND_DIR, '.venv', 'Scripts', 'python.exe');
const pythonBin  = fs.existsSync(venvPython) ? venvPython : 'python';
const pdfGen = spawnSync(
  pythonBin,
  [path.join(BACKEND_DIR, 'generate_demo_pdf.py'), DEMO_PDF_PATH],
  { cwd: BACKEND_DIR, stdio: 'pipe', encoding: 'utf8' },
);
if (pdfGen.status !== 0) {
  console.error('[demo] PDF pre-generation failed:\n', pdfGen.stderr);
  process.exit(1);
}
console.log(pdfGen.stdout.trim());
const PDF_BYTES = fs.readFileSync(DEMO_PDF_PATH);

const pause = (ms) => new Promise((r) => setTimeout(r, ms));

// ── Smooth scroll ──────────────────────────────────────────────────────────

async function smoothScrollBy(page, pixels) {
  const step = 7;
  for (let moved = 0; moved < pixels; moved += step) {
    await page.evaluate((s) => window.scrollBy(0, s), Math.min(step, pixels - moved));
    await pause(14);
  }
}

async function smoothScrollToTop(page) {
  const currentY = await page.evaluate(() => window.scrollY);
  const step = 10;
  for (let y = currentY; y > 0; y -= step) {
    await page.evaluate((s) => window.scrollBy(0, -s), Math.min(step, y));
    await pause(10);
  }
}

// ── Mock data ──────────────────────────────────────────────────────────────

const NOW_ISO  = new Date().toISOString();
const DONE_ISO = new Date(Date.now() + 19_500).toISOString();

const MOCK_SCAN_RUNNING = { scan_id: DEMO_SCAN_ID, status: 'running' };

const MOCK_SCAN_COMPLETE = {
  scan_id: DEMO_SCAN_ID,
  status: 'complete',
  started_at: NOW_ISO,
  completed_at: DONE_ISO,
  duration_seconds: 19.5,
  compliance_score: {
    score: 42,
    grade: 'D',
    summary:
      'Critical compliance gaps detected in personal data handling. ' +
      'Immediate remediation required to meet DPDP Act 2023 obligations for ' +
      'data minimisation, purpose limitation, and data-principal rights.',
  },
  summary: {
    data_stores_scanned: 5,
    findings_count: 12,
    gaps_count: 6,
    critical_gaps: 2,
    high_gaps: 3,
  },
  findings: [
    { store: 'prod-users-db',        store_type: 'RDS_INSTANCE', field: 'aadhaar_number',  entity_type: 'IND_AADHAAR',      sensitivity: 'HIGH',   confidence: 0.98, evidence: {} },
    { store: 'prod-users-db',        store_type: 'RDS_INSTANCE', field: 'pan_number',      entity_type: 'IND_PAN',          sensitivity: 'HIGH',   confidence: 0.97, evidence: {} },
    { store: 'prod-users-db',        store_type: 'RDS_INSTANCE', field: 'mobile_number',   entity_type: 'IND_PHONE',        sensitivity: 'MEDIUM', confidence: 0.96, evidence: {} },
    { store: 'prod-users-db',        store_type: 'RDS_INSTANCE', field: 'email_address',   entity_type: 'EMAIL_ADDRESS',    sensitivity: 'MEDIUM', confidence: 0.99, evidence: {} },
    { store: 'legacy-exports',       store_type: 'S3_BUCKET',    field: 'aadhaar',         entity_type: 'IND_AADHAAR',      sensitivity: 'HIGH',   confidence: 0.95, evidence: {} },
    { store: 'legacy-exports',       store_type: 'S3_BUCKET',    field: 'bank_account',    entity_type: 'IND_BANK_ACCOUNT', sensitivity: 'HIGH',   confidence: 0.93, evidence: {} },
    { store: 'analytics-exports-us', store_type: 'S3_BUCKET',    field: 'email',           entity_type: 'EMAIL_ADDRESS',    sensitivity: 'MEDIUM', confidence: 0.99, evidence: {} },
    { store: 'analytics-exports-us', store_type: 'S3_BUCKET',    field: 'phone',           entity_type: 'IND_PHONE',        sensitivity: 'MEDIUM', confidence: 0.94, evidence: {} },
    { store: 'kyc-documents',        store_type: 'S3_BUCKET',    field: 'passport_number', entity_type: 'IND_PASSPORT',     sensitivity: 'HIGH',   confidence: 0.91, evidence: {} },
    { store: 'kyc-documents',        store_type: 'S3_BUCKET',    field: 'driving_licence', entity_type: 'IND_DL',           sensitivity: 'HIGH',   confidence: 0.89, evidence: {} },
    { store: 'sessions-ddb',         store_type: 'DYNAMODB',     field: 'voter_id',        entity_type: 'IND_VOTER_ID',     sensitivity: 'HIGH',   confidence: 0.87, evidence: {} },
    { store: 'sessions-ddb',         store_type: 'DYNAMODB',     field: 'gstin',           entity_type: 'IND_GSTIN',        sensitivity: 'LOW',    confidence: 0.96, evidence: {} },
  ],
  gaps: [
    {
      rule_id: 'R1',
      title: 'Aadhaar stored without encryption',
      description:
        'The prod-users-db RDS instance stores Aadhaar numbers in a plaintext column with no ' +
        'column-level or envelope encryption. Aadhaar is classified as sensitive personal data ' +
        'under the DPDP Act and must be protected with appropriate technical safeguards.',
      dpdp_citation: 'Section 8(4) — Reasonable security safeguards',
      severity: 'critical',
      affected_resources: ['prod-users-db (RDS)', 'legacy-exports (S3)'],
      remediation:
        '1. Enable RDS encryption at rest with a KMS Customer Managed Key.\n' +
        '2. Apply AES-256 column-level encryption to the aadhaar_number field.\n' +
        '3. Enable SSE-KMS default encryption on the legacy-exports S3 bucket.\n' +
        '4. Rotate all unencrypted snapshots and backups created prior to this change.',
    },
    {
      rule_id: 'R2',
      title: 'Public S3 bucket exposes personal data',
      description:
        'legacy-exports has a public read ACL enabled and contains CSV exports with Aadhaar ' +
        'and bank account numbers. This constitutes unauthorised disclosure of sensitive ' +
        'personal data under Section 8(1) of the DPDP Act.',
      dpdp_citation: 'Section 8(1) — Prohibition on unauthorised disclosure',
      severity: 'critical',
      affected_resources: ['legacy-exports (S3)'],
      remediation:
        '1. Immediately enable S3 Block Public Access on the legacy-exports bucket.\n' +
        '2. Remove all public bucket ACLs and bucket policies granting public read.\n' +
        '3. Enable S3 Access Analyzer to detect future misconfigurations automatically.\n' +
        '4. Notify the Data Protection Officer; a potential data exposure event may have occurred.',
    },
    {
      rule_id: 'R3',
      title: 'Personal data transferred outside India without consent',
      description:
        'analytics-exports-us is an S3 bucket in us-east-1 containing email and phone numbers ' +
        'of Indian data principals. Cross-border transfer requires express consent or government ' +
        'notification under DPDP Act Section 17.',
      dpdp_citation: 'Section 17 — Transfer of personal data outside India',
      severity: 'high',
      affected_resources: ['analytics-exports-us (S3, us-east-1)'],
      remediation:
        '1. Migrate the bucket to ap-south-1, or obtain explicit documented consent for the transfer.\n' +
        '2. Update your privacy notice to disclose the cross-border transfer and its purpose.\n' +
        '3. Review data processing agreements with all third-party analytics providers.',
    },
    {
      rule_id: 'R4',
      title: 'Sensitive ID documents retained without a lifecycle policy',
      description:
        'Passport scans and driving licence images in kyc-documents lack an S3 Object Lifecycle ' +
        'rule. The DPDP Act requires personal data to be erased once the purpose for which it was ' +
        'collected is no longer being served.',
      dpdp_citation: 'Section 8(7) — Erasure on purpose fulfilment',
      severity: 'high',
      affected_resources: ['kyc-documents (S3)'],
      remediation:
        '1. Define a documented retention period for KYC documents (e.g. 7 years per PMLA / RBI KYC norms).\n' +
        '2. Add an S3 Lifecycle Expiration rule to delete objects after that period.\n' +
        '3. Require DPO sign-off before any retention period is extended or waived.',
    },
    {
      rule_id: 'R5',
      title: 'PAN and Aadhaar retained beyond onboarding purpose',
      description:
        'prod-users-db contains PAN and Aadhaar data for inactive accounts older than 3 years. ' +
        'Under the DPDP Act, personal data must be erased once the original collection purpose is ' +
        'no longer being served — indefinite retention is not permitted.',
      dpdp_citation: 'Section 8(7) — Erasure on purpose fulfilment',
      severity: 'high',
      affected_resources: ['prod-users-db (RDS)'],
      remediation:
        '1. Identify all accounts with no activity for more than 24 months.\n' +
        '2. Run a targeted erasure job for PAN and Aadhaar columns on those accounts.\n' +
        '3. Schedule a quarterly automated erasure job going forward and log each run.',
    },
    {
      rule_id: 'R6',
      title: 'No Data Principal rights mechanism implemented',
      description:
        'No API or user-facing portal exists for data principals to access, correct, or request ' +
        'erasure of their personal data. Chapter IV of the DPDP Act makes these rights mandatory — ' +
        'their absence is a direct statutory violation.',
      dpdp_citation: 'Chapter IV — Rights of Data Principals (Sections 11–14)',
      severity: 'medium',
      affected_resources: ['prod-users-db (RDS)', 'kyc-documents (S3)', 'sessions-ddb (DynamoDB)'],
      remediation:
        '1. Build a Data Principal portal or self-service API for access and correction requests.\n' +
        '2. Implement a deletion flow that cascades erasure across all personal data stores.\n' +
        '3. Document the grievance redressal process and timelines required under Section 14.',
    },
  ],
  errors: [],
};


// ── Helpers ────────────────────────────────────────────────────────────────

function hasFfmpeg() {
  try { execSync('ffmpeg -version', { stdio: 'pipe' }); return true; }
  catch { return false; }
}

function log(msg) { console.log(`[demo] ${msg}`); }

// ── Main ───────────────────────────────────────────────────────────────────

async function main() {
  fs.mkdirSync(VIDEOS_DIR, { recursive: true });
  log(`Output directory: ${VIDEOS_DIR}`);

  const browser = await chromium.launch({
    headless: false,
    args: ['--window-size=1920,1080', '--disable-infobars'],
  });

  const context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    recordVideo: { dir: VIDEOS_DIR, size: { width: 1920, height: 1080 } },
  });

  // ── API route mocks ────────────────────────────────────────────────────
  let scanPollCount = 0;

  // Mock POST /api/connections/{id}/verify — returns success without real AWS
  await context.route(`${API_BASE}/api/connections/*/verify`, async (route) => {
    await pause(1800); // realistic latency for the "verifying…" spinner
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        verified: true,
        account_id: '123456789012',
        assumed_role_arn: MOCK_ROLE_ARN,
      }),
    });
  });

  // Mock POST /api/scans — returns a known scan ID; let GET /api/scans pass through
  await context.route(`${API_BASE}/api/scans`, async (route) => {
    if (route.request().method() === 'POST') {
      await pause(500);
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          scan_id: DEMO_SCAN_ID,
          status: 'running',
          message: 'Scan started.',
        }),
      });
    } else {
      await route.continue();
    }
  });

  // Mock GET /api/scans/{DEMO_SCAN_ID} — "running" for first 3 polls, then "complete"
  await context.route(`${API_BASE}/api/scans/${DEMO_SCAN_ID}`, async (route) => {
    scanPollCount++;
    log(`  scan poll #${scanPollCount} → ${scanPollCount <= 3 ? 'running' : 'complete'}`);
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(scanPollCount <= 3 ? MOCK_SCAN_RUNNING : MOCK_SCAN_COMPLETE),
    });
  });

  // Mock GET /api/scans/{DEMO_SCAN_ID}/pdf — returns the pre-generated matching report
  const pdfFilename = DEMO_PDF_NAME;
  await context.route(`${API_BASE}/api/scans/${DEMO_SCAN_ID}/pdf`, async (route) => {
    await pause(900); // simulate generation time for the "Generating…" spinner
    await route.fulfill({
      status: 200,
      headers: {
        'Content-Type': 'application/pdf',
        'Content-Disposition': `attachment; filename="${pdfFilename}"`,
      },
      body: PDF_BYTES,
    });
  });

  const page = await context.newPage();
  page.on('console', (msg) => {
    if (msg.type() === 'error') log(`[browser error] ${msg.text()}`);
  });

  try {
    // ── 1. Connections list ──────────────────────────────────────────────
    log('1/11  Navigate to /connections');
    await page.goto(`${BASE_URL}/connections`, { waitUntil: 'networkidle' });
    await pause(2000);

    // ── 2. Open Add Connection wizard ────────────────────────────────────
    log('2/11  Open wizard');
    const addBtn = page.getByRole('button', { name: 'Add connection' }).first();
    await addBtn.hover();
    await pause(600);
    await addBtn.click();
    await page.waitForSelector('input[placeholder="Production AWS"]', { timeout: 8000 });
    await pause(1000);

    // ── 3. Step 1 — name + region ────────────────────────────────────────
    log('3/11  Step 1: fill name + region');
    const nameInput = page.locator('input[placeholder="Production AWS"]');
    await nameInput.click();
    await page.keyboard.type('Production AWS', { delay: 70 });
    await pause(700);

    // Hover region select so viewer sees ap-south-1 is already chosen
    await page.locator('select').first().hover();
    await pause(800);

    const continueBtn1 = page.getByRole('button', { name: 'Continue' });
    await continueBtn1.hover();
    await pause(400);

    const [step1Resp] = await Promise.all([
      page.waitForResponse(
        (r) =>
          r.url().includes('/api/connections') &&
          !r.url().includes('/verify') &&
          !r.url().includes('/cloudformation') &&
          r.request().method() === 'POST',
        { timeout: 10000 },
      ),
      continueBtn1.click(),
    ]);
    const step1Data = await step1Resp.json();
    log(`  connection_id: ${step1Data.connection_id}`);

    // ── 4. Step 2 — CloudFormation deploy screen ─────────────────────────
    log('4/11  Step 2: CloudFormation deploy screen');
    await page.waitForSelector('text=Deploy CloudFormation', { timeout: 8000 });
    await pause(1800);

    // Hover copy buttons so viewer can see Connection ID and External ID
    const copyBtns = page.getByRole('button', { name: /[Cc]opy/ });
    await copyBtns.first().hover();
    await pause(1300);
    await copyBtns.nth(1).hover();
    await pause(1300);

    // Download YAML — real backend serves the real CloudFormation template
    log('  Downloading YAML template');
    const [yamlDownload] = await Promise.all([
      page.waitForEvent('download', { timeout: 8000 }),
      page.getByRole('button', { name: /Download YAML/i }).click(),
    ]);
    await yamlDownload.path();
    await pause(1300);

    // Continue → Step 3
    const continueBtn2 = page.getByRole('button', { name: 'Continue' });
    await continueBtn2.hover();
    await pause(400);
    await continueBtn2.click();

    // ── 5. Step 3 — paste Role ARN ───────────────────────────────────────
    log('5/11  Step 3: paste Role ARN and verify');
    await page.waitForSelector('input[placeholder*="arn:aws:iam"]', { timeout: 8000 });
    await pause(1000);

    await page.locator('input[placeholder*="arn:aws:iam"]').click();
    await page.keyboard.type(MOCK_ROLE_ARN, { delay: 28 });
    await pause(900);

    const verifyBtn = page.getByRole('button', { name: 'Verify connection' });
    await verifyBtn.hover();
    await pause(400);

    await Promise.all([
      page.waitForResponse((r) => r.url().includes('/verify'), { timeout: 10000 }),
      verifyBtn.click(),
    ]);

    // ── 6. Step 4 — success screen ───────────────────────────────────────
    log('6/11  Step 4: success screen');
    await page.waitForSelector('text=Connection verified', { timeout: 10000 });
    await pause(1800);

    // ── 7. Run scan now ──────────────────────────────────────────────────
    log('7/11  Click Run scan now');
    const runScanBtn = page.getByRole('button', { name: 'Run scan now' });
    await runScanBtn.hover();
    await pause(600);

    await Promise.all([
      page.waitForURL(new RegExp(DEMO_SCAN_ID), { timeout: 12000 }),
      page.waitForResponse(
        (r) => r.url().includes('/api/scans') && r.request().method() === 'POST',
        { timeout: 10000 },
      ),
      runScanBtn.click(),
    ]);

    // ── 8. Scan in progress ──────────────────────────────────────────────
    log('8/11  Scan running state');
    await page.waitForSelector('text=Scan in progress', { timeout: 8000 });
    await pause(5500); // React Query polls at 2 s intervals; complete on poll #4 (~6 s total)

    // ── 9. Scan complete — read ScoreCard ────────────────────────────────
    log('9/11  Scan complete: ScoreCard + gaps + findings');
    await page.waitForSelector('text=Compliance Gaps', { timeout: 25000 });
    await pause(2500); // let viewer absorb the grade and summary

    // Scroll down into Gaps section
    await smoothScrollBy(page, 480);
    await pause(1400);

    // Expand the first gap's remediation
    const showRemBtn = page.getByRole('button', { name: 'Show remediation' }).first();
    await showRemBtn.hover();
    await pause(400);
    await showRemBtn.click();
    await pause(2200);

    // Scroll through remaining gaps
    await smoothScrollBy(page, 750);
    await pause(1400);

    // Scroll into findings table
    await smoothScrollBy(page, 900);
    await pause(2200);

    // ── 10. Return to top and export PDF ────────────────────────────────
    log('10/11  Export PDF — download and open report');
    await smoothScrollToTop(page);
    await pause(900);

    const exportBtn = page.getByRole('button', { name: /Export PDF/i });
    await exportBtn.hover();
    await pause(700);

    const [pdfDownload] = await Promise.all([
      page.waitForEvent('download', { timeout: 10000 }),
      exportBtn.click(),
    ]);

    // Save the downloaded PDF to assets/videos/ so we can open it in the browser
    const savedPdfPath = path.join(VIDEOS_DIR, pdfFilename);
    await pdfDownload.saveAs(savedPdfPath);
    log(`  PDF saved: ${savedPdfPath}`);

    // Hold briefly so viewer sees "Export PDF" button return to its idle state
    await pause(1800);

    // ── 11. Open PDF report and scroll through it (same tab) ────────────
    log('11/11  Open PDF report in browser');
    const pdfUrl = pathToFileURL(savedPdfPath).href;
    // Navigate the current tab so the whole session stays in one recording
    await page.goto(pdfUrl, { waitUntil: 'load', timeout: 10000 });
    await pause(2000); // let Chrome's PDF viewer fully render

    // Give the PDF viewer keyboard focus
    await page.mouse.click(960, 500);
    await pause(600);

    // Page Down through the report so viewers can read key sections
    for (let i = 0; i < 4; i++) {
      await page.keyboard.press('PageDown');
      await pause(1500);
    }

    // Return to top so the report cover / title is visible at the end
    await page.keyboard.press('Control+Home');
    await pause(2000);

    log('Demo complete');
  } catch (err) {
    log(`ERROR: ${err.message}`);
    await page.screenshot({ path: path.join(VIDEOS_DIR, 'demo-error.png') }).catch(() => {});
    throw err;
  } finally {
    await context.close(); // flushes and saves the webm recording
    await browser.close();
  }

  // ── Rename / convert video ─────────────────────────────────────────────
  const allWebm = fs
    .readdirSync(VIDEOS_DIR)
    .filter((f) => f.endsWith('.webm'))
    .map((f) => ({ name: f, mtime: fs.statSync(path.join(VIDEOS_DIR, f)).mtimeMs }))
    .sort((a, b) => b.mtime - a.mtime);

  if (allWebm.length === 0) {
    log('WARNING: no .webm file found — video may not have been saved.');
    return;
  }

  // Keep the largest webm (the main page recording); delete smaller orphans
  const bySize = allWebm
    .map((f) => ({ ...f, size: fs.statSync(path.join(VIDEOS_DIR, f.name)).size }))
    .sort((a, b) => b.size - a.size);
  for (const f of bySize.slice(1)) {
    fs.unlinkSync(path.join(VIDEOS_DIR, f.name));
    log(`  Removed orphan recording: ${f.name}`);
  }

  const srcWebm = path.join(VIDEOS_DIR, bySize[0].name);
  const outMp4  = path.join(VIDEOS_DIR, 'dpdp-scout-demo.mp4');
  const outWebm = path.join(VIDEOS_DIR, 'dpdp-scout-demo.webm');

  if (hasFfmpeg()) {
    log('Converting .webm → .mp4 with ffmpeg...');
    const r = spawnSync(
      'ffmpeg',
      [
        '-y', '-i', srcWebm,
        '-c:v', 'libx264', '-preset', 'fast', '-crf', '18',
        '-r', '30',
        '-movflags', '+faststart',
        outMp4,
      ],
      { stdio: 'pipe', encoding: 'utf8' },
    );
    if (r.status !== 0) {
      log(`ffmpeg stderr:\n${r.stderr}`);
      log('Conversion failed — saving as .webm instead.');
      fs.renameSync(srcWebm, outWebm);
      log(`Saved: ${outWebm}`);
    } else {
      fs.unlinkSync(srcWebm);
      log(`Saved: ${outMp4}`);
    }
  } else {
    fs.renameSync(srcWebm, outWebm);
    log(`ffmpeg not found — saved as: ${outWebm}`);
    log('To convert: ffmpeg -i dpdp-scout-demo.webm -c:v libx264 -r 30 dpdp-scout-demo.mp4');
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
