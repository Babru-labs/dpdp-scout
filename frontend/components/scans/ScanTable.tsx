"use client";

import { useRouter } from "next/navigation";
import { cn } from "@/lib/utils";
import type { ScanListItem } from "@/lib/api";

const GRADE_TEXT: Record<string, string> = {
  A: "text-grade-a",
  B: "text-grade-b",
  C: "text-grade-c",
  D: "text-grade-d",
  F: "text-grade-f",
};

const STATUS_CLASSES: Record<string, string> = {
  complete: "text-grade-a bg-grade-a-surface",
  running:  "text-grade-b bg-grade-b-surface",
  failed:   "text-severity-high bg-severity-high-surface",
};

function formatDuration(seconds: number | null): string {
  if (seconds === null) return "—";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  return `${Math.floor(seconds / 60)}m ${Math.round(seconds % 60)}s`;
}

function formatDate(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export function ScanTable({ scans }: { scans: ScanListItem[] }) {
  const router = useRouter();

  return (
    <div className="rounded-lg border border-border bg-card">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border text-left">
            <th className="py-2.5 pl-5 pr-3 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[26%]">
              Connection
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[10%]">
              Score
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[10%]">
              Status
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[10%] text-right">
              Findings
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[10%] text-right">
              Gaps
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[10%] text-right">
              Duration
            </th>
            <th className="py-2.5 pl-3 pr-5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[24%] text-right">
              Started
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {scans.map((scan) => {
            const gradeText = scan.compliance_grade ? GRADE_TEXT[scan.compliance_grade] ?? "" : "";
            const statusClass = STATUS_CLASSES[scan.status] ?? STATUS_CLASSES.failed;
            return (
              <tr
                key={scan.scan_id}
                onClick={() => router.push(`/scans/${scan.scan_id}`)}
                className="cursor-pointer hover:bg-secondary/40 transition-colors"
              >
                <td className="py-3 pl-5 pr-3">
                  <span className="text-xs font-medium text-foreground">
                    {scan.connection_name ?? "—"}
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
                <td className="px-3 py-3 text-right">
                  <span className="font-mono text-xs tabular-nums text-muted-foreground">
                    {formatDuration(scan.duration_seconds)}
                  </span>
                </td>
                <td className="py-3 pl-3 pr-5 text-right">
                  <span className="text-xs text-muted-foreground">
                    {formatDate(scan.started_at)}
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

export function ScanTableSkeleton() {
  return (
    <div className="rounded-lg border border-border bg-card">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border">
            {["w-[26%]", "w-[10%]", "w-[10%]", "w-[10%]", "w-[10%]", "w-[10%]", "w-[24%]"].map((w, i) => (
              <th key={i} className={cn("py-2.5 px-3", i === 0 && "pl-5", i === 6 && "pr-5", w)}>
                <div className="h-3 rounded bg-secondary animate-pulse" />
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {Array.from({ length: 4 }).map((_, i) => (
            <tr key={i}>
              {[60, 30, 40, 20, 20, 20, 50].map((w, j) => (
                <td key={j} className={cn("py-3 px-3", j === 0 && "pl-5", j === 6 && "pr-5")}>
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
