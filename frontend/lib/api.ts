const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${body}`);
  }
  return res.json() as Promise<T>;
}

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type ConnectionCreated = {
  connection_id: string;
  role_arn: string;
  external_id: string;
  region: string;
  cloudformation_url: string;
  launch_stack_url: string | null;
};

export type Connection = {
  connection_id: string;
  role_arn: string;
  region: string;
  last_scanned_at: string | null;
  launch_stack_url: string | null;
};

export type VerifyResult = {
  verified: boolean;
  account_id: string;
  assumed_role_arn: string;
};

export type ScanStarted = {
  scan_id: string;
  status: "running";
  message: string;
};

export type ScanListItem = {
  scan_id: string;
  status: "running" | "complete" | "failed";
  started_at: string;
  compliance_score: number | null;
  compliance_grade: string | null;
};

export type Finding = {
  store: string;
  store_type: string;
  field: string;
  entity_type: string;
  sensitivity: string;
  confidence: number;
  evidence: Record<string, unknown>;
};

export type Gap = {
  rule_id: string;
  title: string;
  description: string;
  dpdp_citation: string;
  severity: "critical" | "high" | "medium" | "low";
  affected_resources: string[];
  remediation: string;
};

export type ScanRunning = {
  scan_id: string;
  status: "running";
};

export type ScanFailed = {
  scan_id: string;
  status: "failed";
  errors: unknown[];
};

export type ScanComplete = {
  scan_id: string;
  status: "complete";
  started_at: string;
  completed_at: string;
  duration_seconds: number;
  compliance_score: {
    score: number;
    grade: string;
    summary: string;
  };
  summary: {
    data_stores_scanned: number;
    findings_count: number;
    gaps_count: number;
    critical_gaps: number;
    high_gaps: number;
  };
  findings: Finding[];
  gaps: Gap[];
  errors: unknown[];
};

export type ScanDetail = ScanRunning | ScanFailed | ScanComplete;

// ---------------------------------------------------------------------------
// API functions
// ---------------------------------------------------------------------------

export const api = {
  health: () => request<{ status: string; time: string }>("/api/health"),

  connections: {
    create: (body: { role_arn: string; region: string }) =>
      request<ConnectionCreated>("/api/connections", {
        method: "POST",
        body: JSON.stringify(body),
      }),

    list: () => request<Connection[]>("/api/connections"),

    verify: (id: string) =>
      request<VerifyResult>(`/api/connections/${id}/verify`),

    cloudformationUrl: (id: string) => `${BASE}/api/connections/${id}/cloudformation`,
  },

  scans: {
    start: (body: { connection_id: string; sample_size?: number }) =>
      request<ScanStarted>("/api/scans", {
        method: "POST",
        body: JSON.stringify(body),
      }),

    get: (id: string) => request<ScanDetail>(`/api/scans/${id}`),

    list: () => request<ScanListItem[]>("/api/scans"),
  },
};
