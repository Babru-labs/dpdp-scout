"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Clock, MoreHorizontal, PlayCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Connection } from "@/lib/api";

const STATUS_CLASSES: Record<Connection["status"], string> = {
  verified: "text-grade-a bg-grade-a-surface",
  pending:  "text-grade-c bg-grade-c-surface",
  failed:   "text-severity-high bg-severity-high-surface",
};

const STATUS_LABELS: Record<Connection["status"], string> = {
  verified: "Verified",
  pending:  "Pending",
  failed:   "Failed",
};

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

type Props = {
  connections: Connection[];
  onRunScan: (connectionId: string) => void;
  onResumeSetup: (connection: Connection) => void;
  onReverify: (connection: Connection) => void;
  onDelete: (connectionId: string) => void;
  deletingId?: string | null;
};

export function ConnectionTable({
  connections,
  onRunScan,
  onResumeSetup,
  onReverify,
  onDelete,
  deletingId,
}: Props) {
  const router = useRouter();
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setOpenMenuId(null);
      }
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  return (
    <div className="rounded-lg border border-border bg-card" ref={menuRef}>
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border text-left">
            <th className="py-2.5 pl-5 pr-3 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[30%]">
              Name
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[16%]">
              Region
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[14%]">
              Status
            </th>
            <th className="px-3 py-2.5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[16%]">
              Last scan
            </th>
            <th className="py-2.5 pl-3 pr-5 text-xs font-semibold uppercase tracking-widest text-muted-foreground w-[24%] text-right">
              Actions
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {connections.map((conn) => {
            const canScan = conn.status === "verified";
            const isMenuOpen = openMenuId === conn.connection_id;

            return (
              <tr
                key={conn.connection_id}
                onClick={() => router.push(`/connections/${conn.connection_id}`)}
                className="cursor-pointer hover:bg-secondary/30 transition-colors"
              >
                {/* Name (+ schedule indicator) */}
                <td className="py-3 pl-5 pr-3">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-medium text-foreground">
                      {conn.name ?? conn.connection_id.slice(0, 8)}
                    </span>
                    {conn.schedule_summary && (
                      <span
                        title={
                          conn.schedule_summary.paused
                            ? "Schedule paused"
                            : `Scheduled (${conn.schedule_summary.cadence})`
                        }
                        className={cn(
                          "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide",
                          conn.schedule_summary.paused
                            ? "bg-secondary text-muted-foreground"
                            : "bg-grade-a-surface text-grade-a",
                        )}
                      >
                        <Clock className="h-2.5 w-2.5" />
                        {conn.schedule_summary.paused
                          ? "Paused"
                          : conn.schedule_summary.cadence}
                      </span>
                    )}
                  </div>
                </td>
                {/* Region */}
                <td className="px-3 py-3">
                  <span className="font-mono text-xs text-muted-foreground">
                    {conn.region}
                  </span>
                </td>
                {/* Status */}
                <td className="px-3 py-3">
                  <span
                    className={cn(
                      "inline-flex items-center rounded px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide",
                      STATUS_CLASSES[conn.status]
                    )}
                  >
                    {STATUS_LABELS[conn.status]}
                  </span>
                </td>
                {/* Last scan */}
                <td className="px-3 py-3">
                  <span className="text-xs text-muted-foreground">
                    {formatRelative(conn.last_scanned_at)}
                  </span>
                </td>
                {/* Actions */}
                <td className="py-3 pl-3 pr-5">
                  <div className="flex items-center justify-end gap-2">
                    <button
                      onClick={(e) => { e.stopPropagation(); onRunScan(conn.connection_id); }}
                      disabled={!canScan}
                      title={canScan ? "Run scan" : "Verify the connection first"}
                      className={cn(
                        "inline-flex items-center gap-1 rounded px-2.5 py-1 text-xs font-semibold transition-opacity",
                        canScan
                          ? "bg-foreground text-background hover:opacity-80"
                          : "cursor-not-allowed bg-secondary text-muted-foreground opacity-50"
                      )}
                    >
                      <PlayCircle className="h-3 w-3" />
                      Run scan
                    </button>

                    {/* Overflow menu */}
                    <div className="relative">
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          setOpenMenuId((id) =>
                            id === conn.connection_id ? null : conn.connection_id
                          );
                        }}
                        aria-label="More actions"
                        aria-expanded={isMenuOpen}
                        className="flex h-6 w-6 items-center justify-center rounded text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
                      >
                        <MoreHorizontal className="h-4 w-4" />
                      </button>

                      {isMenuOpen && (
                        <div className="absolute right-0 top-full z-20 mt-1 min-w-[140px] rounded-lg border border-border bg-card shadow-lg">
                          <div className="py-1">
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                setOpenMenuId(null);
                                router.push(`/connections/${conn.connection_id}`);
                              }}
                              className="w-full px-3 py-1.5 text-left text-xs text-foreground transition-colors hover:bg-secondary"
                            >
                              View details
                            </button>
                            {conn.status === "pending" ? (
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setOpenMenuId(null);
                                  onResumeSetup(conn);
                                }}
                                className="w-full px-3 py-1.5 text-left text-xs text-foreground transition-colors hover:bg-secondary"
                              >
                                Resume setup
                              </button>
                            ) : (
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setOpenMenuId(null);
                                  onReverify(conn);
                                }}
                                className="w-full px-3 py-1.5 text-left text-xs text-foreground transition-colors hover:bg-secondary"
                              >
                                Re-verify
                              </button>
                            )}
                            <div className="my-1 border-t border-border" />
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                setOpenMenuId(null);
                                onDelete(conn.connection_id);
                              }}
                              disabled={deletingId === conn.connection_id}
                              className="w-full px-3 py-1.5 text-left text-xs text-destructive transition-colors hover:bg-destructive/5 disabled:opacity-40"
                            >
                              {deletingId === conn.connection_id ? "Deleting…" : "Delete"}
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function ConnectionTableSkeleton() {
  return (
    <div className="rounded-lg border border-border bg-card">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border">
            {["w-[30%]", "w-[16%]", "w-[14%]", "w-[16%]", "w-[24%]"].map((w, i) => (
              <th key={i} className={cn("py-2.5 px-3", i === 0 && "pl-5", i === 4 && "pr-5", w)}>
                <div className="h-2.5 rounded bg-secondary animate-pulse" />
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {Array.from({ length: 3 }).map((_, i) => (
            <tr key={i}>
              {[55, 35, 25, 20, 40].map((w, j) => (
                <td key={j} className={cn("py-3 px-3", j === 0 && "pl-5", j === 4 && "pr-5")}>
                  <div
                    className="h-3 rounded bg-secondary animate-pulse"
                    style={{ width: `${w}%`, animationDelay: `${i * 80 + j * 25}ms` }}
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
