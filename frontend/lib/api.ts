export const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

// Active org id, kept in a module-level singleton so the request() helper
// can inject the X-Org-Id header without threading it through every call.
// AuthProvider is the source of truth — it persists the value to
// localStorage and calls setActiveOrgId() on hydrate + on switch.
let _activeOrgId: string | null = null;

export function setActiveOrgId(orgId: string | null): void {
  _activeOrgId = orgId;
}

export function getActiveOrgId(): string | null {
  return _activeOrgId;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((init?.headers as Record<string, string>) ?? {}),
  };
  if (_activeOrgId) headers["X-Org-Id"] = _activeOrgId;
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",  // send the auth cookie cross-origin
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${body}`);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

// fastapi-users' login endpoint is form-encoded (OAuth2-password convention).
// Request helper above is JSON-only, so login uses fetch() directly.
async function formRequest(path: string, body: Record<string, string>): Promise<void> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    credentials: "include",
    body: new URLSearchParams(body).toString(),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${text}`);
  }
}

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type ConnectionCreated = {
  connection_id: string;
  name: string | null;
  external_id: string;
  region: string;
  cloudformation_url: string;
  launch_stack_url: string | null;
};

export type ScheduleCadence = "daily" | "weekly" | "monthly";

export type Schedule = {
  id: string;
  connection_id: string;
  cadence: ScheduleCadence;
  hour_utc: number;
  day_of_week: number | null;
  day_of_month: number | null;
  sample_size: number;
  paused: boolean;
  last_run_at: string | null;
  next_run_at: string;
  created_at: string;
  updated_at: string;
};

// Compact summary returned in the connections list — saves a per-row
// round-trip when rendering the "🕐 Daily" / "🕐 Paused" indicator.
export type ScheduleSummary = {
  cadence: ScheduleCadence;
  paused: boolean;
};

export type Connection = {
  connection_id: string;
  name: string | null;
  external_id: string;
  region: string;
  status: "verified" | "pending" | "failed";
  verified_at: string | null;
  last_scanned_at: string | null;
  launch_stack_url: string | null;
  schedule_summary: ScheduleSummary | null;
};

export type ConnectionScanItem = {
  scan_id: string;
  status: "running" | "complete" | "failed";
  started_at: string;
  compliance_score: number | null;
  compliance_grade: string | null;
  findings_count: number;
  gaps_count: number;
  duration_seconds: number | null;
};

export type ConnectionDetail = {
  connection_id: string;
  name: string | null;
  external_id: string;
  region: string;
  role_arn: string | null;
  status: "verified" | "pending" | "failed";
  verified_at: string | null;
  last_scanned_at: string | null;
  created_at: string | null;
  launch_stack_url: string | null;
  scans: ConnectionScanItem[];
  schedule: Schedule | null;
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
  connection_name: string | null;
  compliance_score: number | null;
  compliance_grade: string | null;
  findings_count: number;
  gaps_count: number;
  duration_seconds: number | null;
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
  // Single human-readable string set by the worker on terminal failure
  // (timeout / worker crash / unhandled exception). Prefer this for UI.
  error_message: string | null;
  // Structured per-stage error log from the orchestrator. Detailed but
  // verbose; surface only on a "details" expander.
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
// Auth types
// ---------------------------------------------------------------------------

export type User = {
  id: string;
  email: string;
  name: string | null;
  is_active: boolean;
  is_superuser: boolean;
  is_verified: boolean;
};

export type Membership = {
  org_id: string;
  org_name: string;
  role: "admin" | "member" | "viewer";
};

// ---------------------------------------------------------------------------
// Notifications
// ---------------------------------------------------------------------------

export type ChannelType = "slack" | "email";

export type NotificationEventType =
  | "scan.completed"
  | "scan.failed"
  | "compliance.score_changed";

export type NotificationPreference = {
  event_type: NotificationEventType;
  is_enabled: boolean;
  // Currently only compliance.score_changed uses config: { threshold: number }
  config: Record<string, unknown>;
};

export type NotificationChannel = {
  id: string;
  name: string;
  channel_type: ChannelType;
  // Slack: { webhook_url: string (masked on read) }
  // Email: { to_address: string, cc?: string[] }
  config: Record<string, unknown>;
  is_enabled: boolean;
  preferences: NotificationPreference[];
  created_at: string;
  updated_at: string;
};

// ---------------------------------------------------------------------------
// API functions
// ---------------------------------------------------------------------------

export const api = {
  health: () => request<{ status: string; time: string }>("/api/health"),

  auth: {
    register: (body: { email: string; password: string; name?: string }) =>
      request<User>("/api/auth/register", {
        method: "POST",
        body: JSON.stringify(body),
      }),

    // OAuth2-password (form-encoded). Sets the auth cookie on success.
    login: (email: string, password: string) =>
      formRequest("/api/auth/login", { username: email, password }),

    logout: () => request<void>("/api/auth/logout", { method: "POST" }),

    forgotPassword: (email: string) =>
      request<void>("/api/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ email }),
      }),

    resetPassword: (token: string, password: string) =>
      request<void>("/api/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token, password }),
      }),

    me: () => request<User>("/api/users/me"),

    updateMe: (body: { name?: string; password?: string }) =>
      request<User>("/api/users/me", {
        method: "PATCH",
        body: JSON.stringify(body),
      }),

    memberships: () => request<Membership[]>("/api/users/me/memberships"),
  },

  connections: {
    create: (body: { name?: string; region?: string }) =>
      request<ConnectionCreated>("/api/connections", {
        method: "POST",
        body: JSON.stringify(body),
      }),

    list: () => request<Connection[]>("/api/connections"),

    get: (id: string) => request<ConnectionDetail>(`/api/connections/${id}`),

    verify: (id: string, body: { role_arn: string }) =>
      request<VerifyResult>(`/api/connections/${id}/verify`, {
        method: "POST",
        body: JSON.stringify(body),
      }),

    delete: (id: string) =>
      request<void>(`/api/connections/${id}`, { method: "DELETE" }),

    cloudformationUrl: (id: string) =>
      `${API_BASE}/api/connections/${id}/cloudformation`,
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

  notifications: {
    listChannels: () =>
      request<NotificationChannel[]>("/api/notifications/channels"),

    getChannel: (id: string) =>
      request<NotificationChannel>(`/api/notifications/channels/${id}`),

    createChannel: (body: {
      name: string;
      channel_type: ChannelType;
      config: Record<string, unknown>;
      is_enabled?: boolean;
    }) =>
      request<NotificationChannel>("/api/notifications/channels", {
        method: "POST",
        body: JSON.stringify(body),
      }),

    updateChannel: (
      id: string,
      body: Partial<{ name: string; config: Record<string, unknown>; is_enabled: boolean }>,
    ) =>
      request<NotificationChannel>(`/api/notifications/channels/${id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),

    deleteChannel: (id: string) =>
      request<void>(`/api/notifications/channels/${id}`, { method: "DELETE" }),

    upsertPreference: (
      channelId: string,
      eventType: NotificationEventType,
      body: { is_enabled: boolean; config?: Record<string, unknown> },
    ) =>
      request<NotificationPreference>(
        `/api/notifications/channels/${channelId}/preferences/${eventType}`,
        { method: "PUT", body: JSON.stringify(body) },
      ),

    deletePreference: (channelId: string, eventType: NotificationEventType) =>
      request<void>(
        `/api/notifications/channels/${channelId}/preferences/${eventType}`,
        { method: "DELETE" },
      ),

    testChannel: (id: string) =>
      request<void>(`/api/notifications/channels/${id}/test`, { method: "POST" }),
  },

  schedules: {
    get: (connectionId: string) =>
      request<Schedule>(`/api/connections/${connectionId}/schedule`),

    create: (
      connectionId: string,
      body: {
        cadence: ScheduleCadence;
        hour_utc?: number;
        day_of_week?: number | null;
        day_of_month?: number | null;
        sample_size?: number;
        paused?: boolean;
      },
    ) =>
      request<Schedule>(`/api/connections/${connectionId}/schedule`, {
        method: "POST",
        body: JSON.stringify(body),
      }),

    update: (
      connectionId: string,
      body: Partial<{
        cadence: ScheduleCadence;
        hour_utc: number;
        day_of_week: number | null;
        day_of_month: number | null;
        sample_size: number;
        paused: boolean;
      }>,
    ) =>
      request<Schedule>(`/api/connections/${connectionId}/schedule`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),

    delete: (connectionId: string) =>
      request<void>(`/api/connections/${connectionId}/schedule`, {
        method: "DELETE",
      }),

    pause: (connectionId: string) =>
      request<Schedule>(`/api/connections/${connectionId}/schedule/pause`, {
        method: "POST",
      }),

    resume: (connectionId: string) =>
      request<Schedule>(`/api/connections/${connectionId}/schedule/resume`, {
        method: "POST",
      }),
  },
};
