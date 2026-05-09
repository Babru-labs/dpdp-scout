"use client";

import { Loader2, AlertTriangle } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";
import { ScoreCard } from "./ScoreCard";
import { GapsSection } from "./GapsSection";
import { FindingsTable } from "./FindingsTable";
import { ExportButton } from "./ExportButton";
import { ApiError, api, type ScanComplete } from "@/lib/api";
import { WrongWorkspace } from "@/components/shared/WrongWorkspace";

type Props = { scanId: string };

export function ScanDetailView({ scanId }: Props) {
  const short = scanId.slice(0, 8);

  const { data: scan, isLoading, isError, error } = useQuery({
    queryKey: ["scan", scanId],
    queryFn: () => api.scans.get(scanId),
    retry: (failureCount, err) => {
      // Don't retry 404s — render WrongWorkspace immediately so the
      // user can switch to the org that holds the scan (if any).
      if (err instanceof ApiError && err.status === 404) return false;
      return failureCount < 3;
    },
    refetchInterval: (query) => {
      const data = query.state.data;
      return data?.status === "running" ? 2000 : false;
    },
  });

  const is404 = isError && error instanceof ApiError && error.status === 404;

  const actions = scan?.status === "complete" ? <ExportButton scanId={scanId} /> : null;

  // Attribution: render "Manual · alice@example.com" / "Schedule" /
  // "Manual" depending on what the scan-detail endpoint returned.
  const attribution = scan
    ? scan.triggered_by === "manual"
      ? `Manual${scan.triggered_by_user_email ? ` · ${scan.triggered_by_user_email}` : ""}`
      : scan.triggered_by === "schedule"
        ? "Schedule"
        : scan.triggered_by
    : null;

  return (
    <AppShell>
      <PageHeader
        title={`Scan #${short}`}
        breadcrumb={
          attribution ? (
            <span>
              Scans <span className="text-muted-foreground">· {attribution}</span>
            </span>
          ) : "Scans"
        }
        actions={actions}
      />
      <main className="flex-1">
        <div className="mx-auto max-w-5xl space-y-8 px-8 py-8">
          {isLoading && <ScanDetailSkeleton />}
          {is404 && <WrongWorkspace resourceType="scan" resourceId={scanId} />}
          {isError && !is404 && (
            <div className="flex flex-col items-center gap-3 py-16 text-center">
              <AlertTriangle className="h-8 w-8 text-severity-high" />
              <p className="text-sm font-semibold text-foreground">Failed to load scan</p>
              <p className="text-xs text-muted-foreground">
                Could not reach the backend. Make sure the server is running on port 8000.
              </p>
            </div>
          )}
          {scan?.status === "running" && <ScanRunningState />}
          {scan?.status === "failed" && (
            <div className="mx-auto flex max-w-xl flex-col items-center gap-3 py-16 text-center">
              <AlertTriangle className="h-8 w-8 text-severity-high" />
              <p className="text-sm font-semibold text-foreground">
                {scan.error_message?.includes("timed out")
                  ? "Scan timed out"
                  : "Scan failed"}
              </p>
              <p className="text-xs text-muted-foreground">
                {scan.error_message ??
                  "The scanner encountered an error. Check the backend logs for details."}
              </p>
            </div>
          )}
          {scan?.status === "complete" && <ScanCompleteContent scan={scan} scanId={scanId} />}
        </div>
      </main>
    </AppShell>
  );
}

function ScanCompleteContent({ scan, scanId }: { scan: ScanComplete; scanId: string }) {
  const score = scan.compliance_score;
  const completedAt = new Date(scan.completed_at).toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });

  return (
    <>
      <ScoreCard
        score={score.score}
        grade={score.grade as "A" | "B" | "C" | "D" | "F"}
        summary={score.summary}
        completedAt={completedAt}
        durationSeconds={scan.duration_seconds}
        dataStoresScanned={scan.summary.data_stores_scanned}
        findingsCount={scan.summary.findings_count}
        gapsCount={scan.summary.gaps_count}
      />
      <GapsSection gaps={scan.gaps} />
      <section>
        <SectionHeader title="PII Findings" count={scan.findings.length} />
        <FindingsTable findings={scan.findings} />
      </section>
    </>
  );
}

function ScanRunningState() {
  return (
    <div className="flex flex-col items-center gap-4 py-20 text-center">
      <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
      <p className="text-sm font-semibold text-foreground">Scan in progress</p>
      <p className="text-xs text-muted-foreground">
        Scanning your AWS data stores for PII. This page updates automatically.
      </p>
    </div>
  );
}

function ScanDetailSkeleton() {
  return (
    <div className="space-y-8">
      {/* ScoreCard skeleton */}
      <div className="rounded-lg border border-border bg-card px-10 py-12 space-y-6">
        <div className="h-28 w-32 rounded bg-secondary animate-pulse" />
        <div className="h-3 w-24 rounded bg-secondary animate-pulse" />
        <div className="border-t border-border" />
        <div className="space-y-2">
          <div className="h-3 w-full max-w-lg rounded bg-secondary animate-pulse" />
          <div className="h-3 w-3/4 max-w-md rounded bg-secondary animate-pulse" />
        </div>
        <div className="border-t border-border" />
        {/* Metadata row */}
        <div className="flex items-center gap-6">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="h-3 w-20 rounded bg-secondary animate-pulse"
              style={{ animationDelay: `${i * 40}ms` }} />
          ))}
        </div>
      </div>
      {/* Gaps skeleton */}
      <div className="space-y-3">
        {Array.from({ length: 3 }).map((_, i) => (
          <div key={i} className="h-14 rounded-lg border border-border bg-card animate-pulse"
            style={{ animationDelay: `${i * 60}ms` }} />
        ))}
      </div>
      {/* FindingsTable skeleton */}
      <div className="rounded-lg border border-border overflow-hidden">
        <div className="h-10 bg-secondary/50 animate-pulse" />
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="flex items-center gap-4 border-t border-border px-4 py-3"
            style={{ animationDelay: `${i * 40}ms` }}>
            <div className="h-3 w-32 rounded bg-secondary animate-pulse" />
            <div className="h-3 w-20 rounded bg-secondary animate-pulse" />
            <div className="h-3 w-24 rounded bg-secondary animate-pulse" />
            <div className="h-3 w-16 rounded bg-secondary animate-pulse" />
          </div>
        ))}
      </div>
    </div>
  );
}

function SectionHeader({ title, count }: { title: string; count: number }) {
  return (
    <div className="mb-4 flex items-center gap-4">
      <span className="whitespace-nowrap text-xs font-semibold uppercase tracking-widest text-muted-foreground">
        {title}
      </span>
      <div className="flex-1 border-t border-border" />
      <span className="tabular-nums text-xs font-medium text-muted-foreground">{count}</span>
    </div>
  );
}
