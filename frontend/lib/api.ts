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

/**
 * Typed error for non-2xx responses. Lets call sites distinguish
 * "server said no" (any ApiError instance) from "couldn't reach the
 * server" (a TypeError thrown by fetch itself).
 *
 * Login form depends on this distinction to decide between
 *   "Invalid email or password"  vs  "Can't reach the server".
 */
export class ApiError extends Error {
  readonly status: number;
  readonly body: string;
  constructor(status: number, body: string) {
    super(`${status}: ${body}`);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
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
    throw new ApiError(res.status, body);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

/**
 * JSON-body POST that doesn't expect a JSON response — used for
 * /api/auth/register-with-invite which returns 204 + Set-Cookie.
 * Throws ApiError on non-2xx like `request()` does.
 */
async function formRequestNoBodyJSON(
  path: string,
  body: Record<string, unknown>,
): Promise<void> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new ApiError(res.status, text);
  }
}

/**
 * Authenticated fetch for non-JSON responses (binary downloads, streams).
 *
 * Mirrors `request()`'s auth setup — `credentials: "include"` so the cookie
 * goes cross-origin, plus the X-Org-Id header — but returns the raw
 * `Response` so the caller can `.blob()`, `.arrayBuffer()`, or stream as
 * needed. Throws `ApiError` on non-2xx responses, same as `request()`.
 *
 * Use for endpoints that return application/pdf, text/csv, etc. PR #18
 * regression: ExportButton.tsx originally called `fetch()` directly with
 * no options object, dropping the auth cookie and silently 401'ing.
 */
export async function fetchBinary(
  path: string,
  init?: RequestInit,
): Promise<Response> {
  const headers = new Headers(init?.headers);
  if (_activeOrgId) headers.set("X-Org-Id", _activeOrgId);

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "include",
    headers,
  });

  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new ApiError(res.status, body);
  }
  return res;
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
    throw new ApiError(res.status, text);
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

// Common attribution fields surfaced on every status flavor so the
// UI can render "Manual · alice@example.com" or "Schedule" without
// type-checking which variant it has.
type ScanAttribution = {
  triggered_by: "manual" | "schedule" | "api";
  triggered_by_user_email: string | null;
};

export type ScanRunning = ScanAttribution & {
  scan_id: string;
  status: "running";
};

export type ScanFailed = ScanAttribution & {
  scan_id: string;
  status: "failed";
  // Single human-readable string set by the worker on terminal failure
  // (timeout / worker crash / unhandled exception). Prefer this for UI.
  error_message: string | null;
  // Structured per-stage error log from the orchestrator. Detailed but
  // verbose; surface only on a "details" expander.
  errors: unknown[];
};

export type ScanComplete = ScanAttribution & {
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

export type MembershipRole = "admin" | "member" | "viewer";

// ---------------------------------------------------------------------------
// Invites + team
// ---------------------------------------------------------------------------

export type InviteStatus = "pending" | "accepted" | "revoked" | "expired";

export type InviteResponse = {
  id: string;
  email: string;
  role: MembershipRole;
  status: InviteStatus;
  expires_at: string;
  created_at: string;
  invited_by_email: string | null;
};

export type InvitePreview = {
  email: string;
  org_name: string;
  role: MembershipRole;
  expires_at: string;
};

export type TeamMember = {
  user_id: string;
  email: string;
  name: string | null;
  role: MembershipRole;
  joined_at: string | null;
};

// ---------------------------------------------------------------------------
// Audit log
// ---------------------------------------------------------------------------

export type AuditCategory =
  | "auth"
  | "connection"
  | "scan"
  | "schedule"
  | "channel"
  | "settings"
  | "system";

export type AuditEvent = {
  id: string;
  created_at: string;
  actor_user_id: string | null;
  actor_email: string | null;
  actor_label: string | null;
  event_category: AuditCategory;
  event_type: string;
  resource_type: string | null;
  resource_id: string | null;
  metadata: Record<string, unknown>;
  ip_address: string | null;
};

export type AuditEventListResponse = {
  events: AuditEvent[];
  next_cursor: string | null;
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
// Resource access — used by the smart cross-org 404 flow
// ---------------------------------------------------------------------------

export type ResourceType =
  | "connection"
  | "scan"
  | "schedule"
  | "channel"
  | "invite";

export type ResourceAccessCheck = {
  accessible: boolean;
  org_id: string | null;
  org_name: string | null;
  role: MembershipRole | null;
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

    // Token-gated signup. Backend returns 204 + Set-Cookie (matches
    // login UX) — caller should call refetch() afterward to populate
    // user state.
    registerWithInvite: (body: {
      email: string;
      password: string;
      name?: string | null;
      invite_token: string;
    }) =>
      formRequestNoBodyJSON("/api/auth/register-with-invite", body),

    // Returns the full URL the browser should navigate to for the
    // Google OAuth flow. Mounted only when the backend has client
    // credentials configured; the frontend gates the button on
    // NEXT_PUBLIC_GOOGLE_OAUTH_ENABLED separately.
    googleLoginUrl: () => `${API_BASE}/api/auth/google/authorize`,
  },

  invites: {
    list: () => request<InviteResponse[]>("/api/invites"),
    create: (email: string, role: MembershipRole) =>
      request<InviteResponse>("/api/invites", {
        method: "POST",
        body: JSON.stringify({ email, role }),
      }),
    revoke: (id: string) =>
      request<void>(`/api/invites/${id}/revoke`, { method: "POST" }),
    resend: (id: string) =>
      request<InviteResponse>(`/api/invites/${id}/resend`, { method: "POST" }),
    accept: (token: string) =>
      request<{ invite_id: string; org_id: string; role: MembershipRole }>(
        "/api/invites/accept",
        { method: "POST", body: JSON.stringify({ token }) },
      ),
    preview: (token: string) =>
      request<InvitePreview>(`/api/invites/preview/${encodeURIComponent(token)}`),
  },

  users: {
    /**
     * Used by the smart cross-org 404 flow: when a resource lookup
     * 404s in the active workspace, the frontend asks "do I have
     * access to this in any of my orgs?" and offers a one-click
     * switch to the org that holds it. Returns accessible=false if
     * the resource doesn't exist or lives in an org the user has no
     * membership in (the same response — no information disclosure).
     */
    checkResourceAccess: (resource_type: ResourceType, resource_id: string) =>
      request<ResourceAccessCheck>("/api/users/me/resource-access-check", {
        method: "POST",
        body: JSON.stringify({ resource_type, resource_id }),
      }),
  },

  team: {
    listMembers: () => request<TeamMember[]>("/api/team/members"),
    changeRole: (userId: string, role: MembershipRole) =>
      request<{ user_id: string; role: MembershipRole }>(
        `/api/team/members/${userId}`,
        { method: "PATCH", body: JSON.stringify({ role }) },
      ),
    removeMember: (userId: string) =>
      request<void>(`/api/team/members/${userId}`, { method: "DELETE" }),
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

  audit: {
    list: (params: {
      cursor?: string;
      limit?: number;
      category?: AuditCategory;
      event_type?: string;
      actor_user_id?: string;
      resource_type?: string;
      resource_id?: string;
      since?: string;
      until?: string;
    }) => {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== "") qs.append(k, String(v));
      });
      const q = qs.toString();
      return request<AuditEventListResponse>(
        `/api/audit${q ? `?${q}` : ""}`,
      );
    },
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
