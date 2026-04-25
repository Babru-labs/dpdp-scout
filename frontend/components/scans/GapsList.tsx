"use client";

import { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Gap } from "@/lib/api";

type Severity = "critical" | "high" | "medium" | "low";

const SEVERITY_ORDER: Severity[] = ["critical", "high", "medium", "low"];

const SEVERITY_LABEL: Record<Severity, string> = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
};

const SEVERITY_CLASSES: Record<Severity, { pill: string }> = {
  critical: { pill: "text-severity-critical bg-severity-critical-surface" },
  high:     { pill: "text-severity-high bg-severity-high-surface" },
  medium:   { pill: "text-severity-medium bg-severity-medium-surface" },
  low:      { pill: "text-severity-low bg-severity-low-surface" },
};

export function GapsList({
  gaps,
  expandAll = false,
}: {
  gaps: Gap[];
  expandAll?: boolean;
}) {
  const [open, setOpen] = useState<Set<string>>(new Set());

  function toggle(id: string) {
    setOpen((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }

  const sorted = [...gaps].sort(
    (a, b) =>
      SEVERITY_ORDER.indexOf(a.severity as Severity) -
      SEVERITY_ORDER.indexOf(b.severity as Severity)
  );

  return (
    <div className="space-y-3">
      {sorted.map((gap) => {
        const sev = (gap.severity as Severity) ?? "low";
        const { pill } = SEVERITY_CLASSES[sev];
        const isOpen = expandAll || open.has(gap.rule_id);

        return (
          <div
            key={gap.rule_id}
            className="rounded-lg border border-border bg-card px-6 py-5"
          >
            {/* Header row: severity pill + title */}
            <div className="flex items-start gap-3">
              <span
                className={cn(
                  "mt-0.5 inline-flex shrink-0 items-center rounded px-2 py-0.5 text-xs font-semibold uppercase tracking-wide",
                  pill
                )}
              >
                {SEVERITY_LABEL[sev]}
              </span>
              <h3 className="text-sm font-semibold leading-snug text-foreground">
                {gap.title}
              </h3>
            </div>

            {/* DPDP citation */}
            <div className="mt-3 inline-flex items-center rounded bg-secondary px-3 py-1.5">
              <span className="font-mono text-xs text-muted-foreground">
                {gap.dpdp_citation}
              </span>
            </div>

            {/* Description */}
            <p className="mt-3 text-sm leading-relaxed text-foreground">
              {gap.description}
            </p>

            {/* Affected resources */}
            <div className="mt-4">
              <p className="text-xs font-semibold uppercase tracking-widest text-muted-foreground">
                Affected resources
              </p>
              <ul className="mt-2 space-y-1">
                {gap.affected_resources.map((r) => (
                  <li key={r} className="flex items-baseline gap-2">
                    <span className="shrink-0 text-xs text-border">·</span>
                    <span className="font-mono text-xs text-muted-foreground">
                      {r}
                    </span>
                  </li>
                ))}
              </ul>
            </div>

            {/* Collapsible remediation */}
            <div className="mt-4">
              <button
                onClick={() => toggle(gap.rule_id)}
                className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground transition-colors hover:text-foreground"
              >
                {isOpen ? (
                  <ChevronUp className="h-3.5 w-3.5" />
                ) : (
                  <ChevronDown className="h-3.5 w-3.5" />
                )}
                {isOpen ? "Hide remediation" : "Show remediation"}
              </button>

              {isOpen && (
                <div className="mt-3 rounded bg-secondary px-4 py-3">
                  <p className="whitespace-pre-line text-sm leading-relaxed text-foreground">
                    {gap.remediation}
                  </p>
                </div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
