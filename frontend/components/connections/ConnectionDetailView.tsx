"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  Copy,
  Link2,
  MoreHorizontal,
  PlayCircle,
  RotateCw,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { AppShell } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState } from "@/components/shared/EmptyState";
import { InlineError } from "@/components/shared/InlineError";
import { WrongWorkspace } from "@/components/shared/WrongWorkspace";
import { ApiError } from "@/lib/api";
import { mutationErrorMessage, queryErrorMessage } from "@/lib/api-errors";
import { ConnectWizard, type ResumeData } from "./ConnectWizard/index";
import { ScheduleSection } from "./ScheduleSection";
import { api, type ConnectionDetail, type ConnectionScanItem } from "@/lib/api";

// ---------------------------------------------------------------------------
// Region labels
// ---------------------------------------------------------------------------
const REGION_LABELS: Record<string, string> = {
  "ap-south-1": "Mumbai",
  "ap-south-2": "Hyderabad",
  "ap-southeast-1": "Singapore",
  "ap-southeast-2": "Sydney",
  "us-east-1": "N. Virginia",
  "us-east-2": "Ohio",
  "us-west-1": "N. California",
  "us-west-2": "Oregon",
  "eu-west-1": "Ireland",
  "eu-west-2": "London",
  "eu-central-1": "Frankfurt",
};

function formatRegion(region: string): string {
  const label = REGION_LABELS[region];
  return label ? `${region} — ${label}` : region;
}

function formatRelative(iso: string | null): string {
  if (!iso) return "Never";
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 60) return mins <= 1 ? "Just now" : `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function formatDuration(seconds: number | null): string {
  if (seconds === null) return "—";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  return `${Math.floor(seconds / 60)}m ${Math.round(seconds % 60)}s`;
}

// ---------------------------------------------------------------------------
// Status pill
// ---------------------------------------------------------------------------
const STATUS_CLASSES: Record<ConnectionDetail["status"], string> = {
  verified: "text-grade-a bg-grade-a-surface",
  pending:  "text-grade-c bg-grade-c-surface",
  failed:   "text-severity-high bg-severity-high-surface",
};

const STATUS_LABELS: Record<ConnectionDetail["status"], string> = {
  verified: "Verified",
  pending:  "Pending",
  failed:   "Failed",
};

const SCAN_STATUS_CLASSES: Record<string, string> = {
  complete: "text-grade-a bg-grade-a-surface",
  running:  "text-grade-b bg-grade-b-surface",
  failed:   "text-severity-high bg-severity-high-surface",
};

const GRADE_TEXT: Record<string, string> = {
  A: "text-grade-a",
  B: "text-grade-b",
  C: "text-grade-c",
  D: "text-grade-d",
  F: "text-grade-f",
};

// ---------------------------------------------------------------------------
// Copy button
// ---------------------------------------------------------------------------
function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      onClick={() => {
        navigator.clipboard.writeText(text);
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      }}
      title="Copy to clipboard"
      className="ml-1.5 inline-flex flex-shrink-0 text-muted-foreground transition-colors hover:text-foreground"
    >
      {copied ? (
        <Check className="h-3 w-3 text-grade-a" />
      ) : (
        <Copy className="h-3 w-3" />
      )}
    </button>
  );
}

// ---------------------------------------------------------------------------
// Scan history table (connection-scoped — no Connection column)
// ---------------------------------------------------------------------------
function ConnectionScanTable({ scans }: { scans: ConnectionScanItem[] }) {
  const router = useRouter();
  return (
    <div className="rounded-lg border border-border bg-card">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border text-left">
            <th className="py-2.5 pl-5 pr-3 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[30%]">
              Started
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[12%]">
              Status
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[12%]">
              Score
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[12%] text-right">
              Findings
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[12%] text-right">
              Gaps
            </th>
            <th className="py-2.5 pl-3 pr-5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[22%] text-right">
              Duration
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {scans.map((scan) => {
            const gradeText = scan.compliance_grade ? GRADE_TEXT[scan.compliance_grade] ?? "" : "";
            const statusClass = SCAN_STATUS_CLASSES[scan.status] ?? SCAN_STATUS_CLASSES.failed;
            return (
              <tr
                key={scan.scan_id}
                onClick={() => router.push(`/scans/${scan.scan_id}`)}
                className="cursor-pointer hover:bg-secondary/40 transition-colors"
              >
                <td className="py-3 pl-5 pr-3">
                  <span className="text-xs text-muted-foreground">
                    {formatDate(scan.started_at)}
                  </span>
                </td>
                <td className="px-3 py-3">
                  <span
                    className={cn(
                      "inline-flex items-center rounded px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide",
                      statusClass
                    )}
                  >
                    {scan.status}
                  </span>
                </td>
                <td className="px-3 py-3">
                  {scan.compliance_score !== null ? (
                    <span className={cn("font-mono text-sm font-semibold tabular-nums", gradeText)}>
                      {scan.compliance_score}
                      {scan.compliance_grade && (
                        <span className="ml-1 text-xs font-semibold opacity-70">{scan.compliance_grade}</span>
                      )}
                    </span>
                  ) : (
                    <span className="text-xs text-muted-foreground">—</span>
                  )}
                </td>
                <td className="px-3 py-3 text-right">
                  <span className="font-mono text-xs tabular-nums text-muted-foreground">
                    {scan.status === "complete" ? scan.findings_count : "—"}
                  </span>
                </td>
                <td className="px-3 py-3 text-right">
                  <span className="font-mono text-xs tabular-nums text-muted-foreground">
                    {scan.status === "complete" ? scan.gaps_count : "—"}
                  </span>
                </td>
                <td className="py-3 pl-3 pr-5 text-right">
                  <span className="font-mono text-xs tabular-nums text-muted-foreground">
                    {formatDuration(scan.duration_seconds)}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function ConnectionScanTableSkeleton() {
  return (
    <div className="rounded-lg border border-border bg-card">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border">
            {["w-[30%]", "w-[12%]", "w-[12%]", "w-[12%]", "w-[12%]", "w-[22%]"].map((w, i) => (
              <th key={i} className={cn("py-2.5 px-3", i === 0 && "pl-5", i === 5 && "pr-5", w)}>
                <div className="h-2.5 rounded bg-secondary animate-pulse" />
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {Array.from({ length: 3 }).map((_, i) => (
            <tr key={i}>
              {[55, 35, 30, 20, 20, 25].map((w, j) => (
                <td key={j} className={cn("py-3 px-3", j === 0 && "pl-5", j === 5 && "pr-5")}>
                  <div
                    className="h-3 rounded bg-secondary animate-pulse"
                    style={{ width: `${w}%`, animationDelay: `${i * 60 + j * 20}ms` }}
                  />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Info card skeleton
// ---------------------------------------------------------------------------
function InfoCardSkeleton() {
  return (
    <div className="rounded-lg border border-border bg-card p-6">
      <div className="grid grid-cols-2 gap-x-8 gap-y-5">
        {Array.from({ length: 6 }).map((_, i) => (
          <div key={i} className="space-y-1.5">
            <div className="h-2.5 w-20 rounded bg-secondary animate-pulse" style={{ animationDelay: `${i * 40}ms` }} />
            <div className="h-3.5 w-full rounded bg-secondary animate-pulse" style={{ animationDelay: `${i * 40 + 20}ms` }} />
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------
export function ConnectionDetailView({ connectionId }: { connectionId: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [isWizardOpen, setIsWizardOpen] = useState(false);
  const [resumeData, setResumeData] = useState<ResumeData | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [overflowOpen, setOverflowOpen] = useState(false);

  const { data: conn, isLoading, isError, error } = useQuery({
    queryKey: ["connection", connectionId],
    queryFn: () => api.connections.get(connectionId),
    retry: false,  // 404s shouldn't retry — render WrongWorkspace immediately
  });

  function closeWizard() {
    setIsWizardOpen(false);
    setResumeData(null);
    queryClient.invalidateQueries({ queryKey: ["connection", connectionId] });
  }

  function handleReverify() {
    if (!conn) return;
    setResumeData({
      connectionId: conn.connection_id,
      externalId: conn.external_id,
      name: conn.name ?? "",
      region: conn.region,
      launchStackUrl: conn.launch_stack_url,
      cloudformationUrl: `/api/connections/${conn.connection_id}/cloudformation`,
      startAtStep: conn.status === "pending" ? 2 : 3,
    });
    setIsWizardOpen(true);
  }

  async function handleRunScan() {
    if (!conn) return;
    setActionError(null);
    try {
      const result = await api.scans.start({ connection_id: conn.connection_id });
      router.push(`/scans/${result.scan_id}`);
    } catch (err) {
      setActionError(mutationErrorMessage(err, { action: "start scan" }));
    }
  }

  async function handleDelete() {
    if (!conn) return;
    if (!window.confirm(`Delete "${conn.name ?? conn.connection_id}"? This cannot be undone.`)) return;
    setIsDeleting(true);
    setOverflowOpen(false);
    setActionError(null);
    try {
      await api.connections.delete(conn.connection_id);
      queryClient.invalidateQueries({ queryKey: ["connections"] });
      router.push("/connections");
    } catch (err) {
      setActionError(mutationErrorMessage(err, { action: "delete connection" }));
      setIsDeleting(false);
    }
  }

  // ── Loading state ──────────────────────────────────────────────────────
  if (isLoading) {
    return (
      <AppShell>
        <PageHeader
          title="Connection"
          breadcrumb={
            <Link href="/connections" className="hover:text-foreground transition-colors">
              Connections
            </Link>
          }
        />
        <main className="flex-1">
          <div className="mx-auto max-w-5xl px-8 py-8 space-y-8">
            <InfoCardSkeleton />
            <ConnectionScanTableSkeleton />
          </div>
        </main>
      </AppShell>
    );
  }

  // ── 404: render the smart cross-org switcher (offers "Switch to {org}"
  //        if the user has access to this connection in another workspace).
  if (isError && error instanceof ApiError && error.status === 404) {
    return (
      <AppShell>
        <PageHeader
          title="Connection"
          breadcrumb={
            <Link href="/connections" className="hover:text-foreground transition-colors">
              Connections
            </Link>
          }
        />
        <main className="flex-1">
          <WrongWorkspace resourceType="connection" resourceId={connectionId} />
        </main>
      </AppShell>
    );
  }

  // ── Other error / no data ──────────────────────────────────────────────
  if (isError || !conn) {
    return (
      <AppShell>
        <PageHeader
          title="Connection"
          breadcrumb={
            <Link href="/connections" className="hover:text-foreground transition-colors">
              Connections
            </Link>
          }
        />
        <main className="flex-1">
          <div className="mx-auto max-w-5xl px-8 py-8">
            <EmptyState
              icon={Link2}
              title="Couldn't load connection"
              description={queryErrorMessage(error, { resource: "this connection" })}
              action={
                <Link
                  href="/connections"
                  className="inline-flex items-center rounded bg-foreground px-3 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80"
                >
                  Back to Connections
                </Link>
              }
            />
          </div>
        </main>
      </AppShell>
    );
  }

  // ── Action buttons ─────────────────────────────────────────────────────
  const reverifyLabel = conn.status === "pending" ? "Resume setup" : "Re-verify";

  const actions = (
    <div className="flex items-center gap-2">
      <button
        onClick={handleRunScan}
        disabled={conn.status !== "verified"}
        title={conn.status !== "verified" ? "Verify the connection first" : undefined}
        className={cn(
          "inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-semibold transition-opacity",
          conn.status === "verified"
            ? "bg-foreground text-background hover:opacity-80"
            : "cursor-not-allowed bg-secondary text-muted-foreground opacity-50"
        )}
      >
        <PlayCircle className="h-3 w-3" />
        Run scan
      </button>

      <button
        onClick={handleReverify}
        className="inline-flex items-center gap-1.5 rounded border border-border bg-background px-3 py-1.5 text-xs font-semibold text-foreground transition-colors hover:bg-secondary"
      >
        <RotateCw className="h-3 w-3" />
        {reverifyLabel}
      </button>

      {/* Overflow — Delete */}
      <div className="relative">
        <button
          onClick={() => setOverflowOpen((v) => !v)}
          aria-label="More actions"
          aria-expanded={overflowOpen}
          className="flex h-7 w-7 items-center justify-center rounded border border-border text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
        >
          <MoreHorizontal className="h-4 w-4" />
        </button>
        {overflowOpen && (
          <div className="absolute right-0 top-full z-20 mt-1 min-w-[120px] rounded-lg border border-border bg-card shadow-lg">
            <div className="py-1">
              <button
                onClick={handleDelete}
                disabled={isDeleting}
                className="w-full px-3 py-1.5 text-left text-xs text-destructive transition-colors hover:bg-destructive/5 disabled:opacity-40"
              >
                {isDeleting ? "Deleting…" : "Delete"}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );

  const displayName = conn.name ?? conn.connection_id.slice(0, 8);

  return (
    <AppShell>
      <PageHeader
        title={displayName}
        breadcrumb={
          <>
            <Link href="/connections" className="hover:text-foreground transition-colors">
              Connections
            </Link>
            {" / "}
            {displayName}
          </>
        }
        actions={actions}
      />

      <main className="flex-1">
        <div className="mx-auto max-w-5xl px-8 py-8 space-y-8">

          {/* Inline error from Run Scan / Delete actions. Lives at the
              top so it's near the action buttons in the PageHeader. */}
          <InlineError message={actionError} />

          {/* ── Connection info card ────────────────────────────────── */}
          <div className="rounded-lg border border-border bg-card p-6">
            <div className="mb-5 flex items-start justify-between">
              <h2 className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">
                Connection details
              </h2>
              <span
                className={cn(
                  "inline-flex items-center rounded px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide",
                  STATUS_CLASSES[conn.status]
                )}
              >
                {STATUS_LABELS[conn.status]}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-x-8 gap-y-5">
              <InfoRow label="Region">
                <span className="font-mono text-xs">{formatRegion(conn.region)}</span>
              </InfoRow>

              <InfoRow label="Role ARN">
                {conn.role_arn ? (
                  <span className="flex items-center">
                    <span className="truncate font-mono text-xs">{conn.role_arn}</span>
                    <CopyButton text={conn.role_arn} />
                  </span>
                ) : (
                  <span className="text-xs text-muted-foreground italic">Not set — verify to configure</span>
                )}
              </InfoRow>

              <InfoRow label="External ID">
                <span className="flex items-center">
                  <span className="truncate font-mono text-xs">{conn.external_id}</span>
                  <CopyButton text={conn.external_id} />
                </span>
              </InfoRow>

              <InfoRow label="Created">
                <span className="text-xs text-foreground">{formatRelative(conn.created_at)}</span>
              </InfoRow>

              <InfoRow label="Last verified">
                <span className="text-xs text-foreground">{formatRelative(conn.verified_at)}</span>
              </InfoRow>

              <InfoRow label="Last scan">
                <span className="text-xs text-foreground">{formatRelative(conn.last_scanned_at)}</span>
              </InfoRow>
            </div>
          </div>

          {/* ── Scheduled scans ─────────────────────────────────────── */}
          <ScheduleSection
            connectionId={conn.connection_id}
            schedule={conn.schedule}
            disabled={conn.status !== "verified"}
          />

          {/* ── Scan history ───────────────────────────────────────── */}
          <div>
            <div className="mb-4 flex items-center gap-2">
              <h2 className="text-sm font-semibold text-foreground">Scan history</h2>
              {conn.scans.length > 0 && (
                <span className="inline-flex items-center rounded-full bg-secondary px-2 py-0.5 text-xs font-semibold text-muted-foreground">
                  {conn.scans.length}
                </span>
              )}
            </div>

            {conn.scans.length === 0 ? (
              <EmptyState
                icon={PlayCircle}
                title="No scans yet"
                description="Run your first scan to see compliance results for this connection."
                action={
                  conn.status === "verified" ? (
                    <button
                      onClick={handleRunScan}
                      className="inline-flex items-center gap-1.5 rounded bg-foreground px-3 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80"
                    >
                      <PlayCircle className="h-3 w-3" />
                      Run your first scan
                    </button>
                  ) : undefined
                }
              />
            ) : (
              <ConnectionScanTable scans={conn.scans} />
            )}
          </div>
        </div>
      </main>

      {isWizardOpen && (
        <ConnectWizard
          resumeConnection={resumeData}
          onClose={closeWizard}
          onScanStarted={(scanId) => router.push(`/scans/${scanId}`)}
        />
      )}
    </AppShell>
  );
}

// ---------------------------------------------------------------------------
// Info row helper
// ---------------------------------------------------------------------------
function InfoRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="mb-1 text-xs font-semibold text-muted-foreground">{label}</p>
      <div className="text-foreground">{children}</div>
    </div>
  );
}
