"use client";

import { useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { History, ChevronDown, ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  api,
  type AuditCategory,
  type AuditEvent,
} from "@/lib/api";
import { queryErrorMessage } from "@/lib/api-errors";
import { AppShell } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState } from "@/components/shared/EmptyState";

const CATEGORY_OPTIONS: { value: AuditCategory | ""; label: string }[] = [
  { value: "", label: "All categories" },
  { value: "auth", label: "Auth" },
  { value: "connection", label: "Connections" },
  { value: "scan", label: "Scans" },
  { value: "schedule", label: "Schedules" },
  { value: "channel", label: "Notifications" },
  { value: "settings", label: "Settings" },
  { value: "system", label: "System" },
];

const EVENT_LABELS: Record<string, string> = {
  "auth.login": "Login",
  "auth.password_reset.requested": "Password reset requested",
  "auth.password_reset.completed": "Password reset completed",
  "connection.created": "Connection created",
  "connection.verified": "Connection verified",
  "connection.deleted": "Connection deleted",
  "scan.triggered": "Scan triggered",
  "scan.completed": "Scan completed",
  "scan.failed": "Scan failed",
  "scan.timed_out": "Scan timed out",
  "schedule.created": "Schedule created",
  "schedule.updated": "Schedule updated",
  "schedule.deleted": "Schedule deleted",
  "schedule.paused": "Schedule paused",
  "schedule.resumed": "Schedule resumed",
  "channel.created": "Channel created",
  "channel.updated": "Channel updated",
  "channel.deleted": "Channel deleted",
  "channel.test_sent": "Channel test sent",
  "channel.preference_updated": "Channel preference updated",
};

function formatRelative(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}


export function AuditLogView() {
  const [category, setCategory] = useState<AuditCategory | "">("");

  const {
    data,
    isLoading,
    isError,
    error,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
  } = useInfiniteQuery({
    queryKey: ["audit", category],
    queryFn: ({ pageParam }) =>
      api.audit.list({
        cursor: pageParam ?? undefined,
        category: category || undefined,
        limit: 50,
      }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });

  const events: AuditEvent[] = (data?.pages ?? []).flatMap((p) => p.events);

  return (
    <AppShell>
      <PageHeader title="Audit log" />
      <main className="flex-1">
        <div className="mx-auto max-w-5xl space-y-6 px-8 py-8">
          <div className="flex items-center gap-3">
            <label className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Category
            </label>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as AuditCategory | "")}
              className="rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
            >
              {CATEGORY_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </div>

          {isLoading && <SkeletonRows />}
          {isError && (
            <EmptyState
              icon={History}
              title="Couldn't load audit log"
              description={queryErrorMessage(error, { resource: "the audit log" })}
            />
          )}
          {!isLoading && events.length === 0 && (
            <EmptyState
              icon={History}
              title="No activity yet"
              description="Events appear here as users sign in, run scans, and configure the workspace."
            />
          )}

          {events.length > 0 && (
            <div className="rounded-lg border border-border bg-card overflow-hidden">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border bg-secondary/30">
                    <th className="py-2.5 pl-5 pr-3 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground w-[18%]">
                      Time
                    </th>
                    <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground w-[22%]">
                      Actor
                    </th>
                    <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground w-[24%]">
                      Event
                    </th>
                    <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground w-[20%]">
                      Resource
                    </th>
                    <th className="py-2.5 pl-3 pr-5 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground w-[16%]">
                      Details
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {events.map((e) => (
                    <AuditRow key={e.id} event={e} />
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {hasNextPage && (
            <div className="flex justify-center">
              <button
                onClick={() => fetchNextPage()}
                disabled={isFetchingNextPage}
                className="rounded border border-border bg-background px-3 py-1.5 text-xs font-semibold text-foreground hover:bg-secondary disabled:opacity-50"
              >
                {isFetchingNextPage ? "Loading…" : "Load more"}
              </button>
            </div>
          )}
        </div>
      </main>
    </AppShell>
  );
}


function AuditRow({ event }: { event: AuditEvent }) {
  const [expanded, setExpanded] = useState(false);
  const hasMetadata = Object.keys(event.metadata).length > 0;
  const actor = event.actor_email ?? event.actor_label ?? "—";
  const eventLabel = EVENT_LABELS[event.event_type] ?? event.event_type;

  return (
    <>
      <tr className="hover:bg-secondary/20 transition-colors">
        <td className="py-3 pl-5 pr-3">
          <span
            className="text-xs text-muted-foreground"
            title={event.created_at}
          >
            {formatRelative(event.created_at)}
          </span>
        </td>
        <td className="px-3 py-3">
          <span className="text-xs text-foreground break-all">{actor}</span>
          {event.actor_label && event.actor_email && (
            <span className="ml-1 text-[11px] text-muted-foreground">
              ({event.actor_label})
            </span>
          )}
        </td>
        <td className="px-3 py-3">
          <span className="text-xs font-medium text-foreground">{eventLabel}</span>
          <span className="ml-2 text-[11px] text-muted-foreground">
            {event.event_category}
          </span>
        </td>
        <td className="px-3 py-3">
          {event.resource_type ? (
            <span className="font-mono text-[11px] text-muted-foreground">
              {event.resource_type}
              {event.resource_id ? `:${event.resource_id.slice(0, 8)}` : ""}
            </span>
          ) : (
            <span className="text-xs text-muted-foreground">—</span>
          )}
        </td>
        <td className="py-3 pl-3 pr-5">
          {hasMetadata ? (
            <button
              onClick={() => setExpanded((v) => !v)}
              aria-expanded={expanded}
              className="inline-flex items-center gap-1 text-xs text-foreground hover:underline"
            >
              {expanded ? (
                <ChevronDown className="h-3 w-3" />
              ) : (
                <ChevronRight className="h-3 w-3" />
              )}
              {expanded ? "Hide" : "Show"}
            </button>
          ) : (
            <span className="text-xs text-muted-foreground">—</span>
          )}
        </td>
      </tr>
      {expanded && hasMetadata && (
        <tr className="bg-secondary/10">
          <td colSpan={5} className="px-5 py-3">
            <pre className={cn(
              "text-[11px] font-mono whitespace-pre-wrap break-all",
              "text-muted-foreground",
            )}>
              {JSON.stringify(event.metadata, null, 2)}
            </pre>
          </td>
        </tr>
      )}
    </>
  );
}


function SkeletonRows() {
  return (
    <div className="rounded-lg border border-border bg-card">
      {Array.from({ length: 6 }).map((_, i) => (
        <div
          key={i}
          className={cn(
            "flex items-center gap-4 px-5 py-3",
            i > 0 && "border-t border-border",
          )}
        >
          <div className="h-3 w-20 rounded bg-secondary animate-pulse" />
          <div className="h-3 w-40 rounded bg-secondary animate-pulse" />
          <div className="h-3 w-24 rounded bg-secondary animate-pulse" />
          <div className="ml-auto h-3 w-16 rounded bg-secondary animate-pulse" />
        </div>
      ))}
    </div>
  );
}
