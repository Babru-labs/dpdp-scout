"use client";

import { useState, useMemo } from "react";
import { ChevronsUpDown, ChevronUp, ChevronDown, HardDrive, Database, Server } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Finding } from "@/lib/api";
import type { LucideIcon } from "lucide-react";

type SortKey = "store" | "field" | "entity_type" | "sensitivity" | "confidence";
type SortDir = "asc" | "desc";

const SENSITIVITY_RANK: Record<string, number> = {
  SENSITIVE_PERSONAL: 4,
  HIGH: 3,
  MEDIUM: 2,
  LOW: 1,
};

const SENSITIVITY_CLASSES: Record<string, string> = {
  SENSITIVE_PERSONAL: "text-sensitivity-sensitive-personal bg-sensitivity-sensitive-personal-surface",
  HIGH:               "text-severity-high bg-severity-high-surface",
  MEDIUM:             "text-severity-medium bg-severity-medium-surface",
  LOW:                "text-severity-low bg-severity-low-surface",
};

const SENSITIVITY_LABELS: Record<string, string> = {
  SENSITIVE_PERSONAL: "Sensitive Personal",
  HIGH:               "High",
  MEDIUM:             "Medium",
  LOW:                "Low",
};

const STORE_ICON: Record<string, LucideIcon> = {
  s3:       HardDrive,
  dynamodb: Database,
  rds:      Server,
};

function sortFindings(
  findings: Finding[],
  sort: { key: SortKey; dir: SortDir }
): Finding[] {
  return [...findings].sort((a, b) => {
    let cmp = 0;
    if (sort.key === "sensitivity") {
      cmp = (SENSITIVITY_RANK[a.sensitivity] ?? 0) - (SENSITIVITY_RANK[b.sensitivity] ?? 0);
    } else if (sort.key === "confidence") {
      cmp = a.confidence - b.confidence;
    } else {
      cmp = String(a[sort.key]).localeCompare(String(b[sort.key]));
    }
    return sort.dir === "desc" ? -cmp : cmp;
  });
}

export function FindingsTable({ findings }: { findings: Finding[] }) {
  const [sort, setSort] = useState<{ key: SortKey; dir: SortDir }>({
    key: "sensitivity",
    dir: "desc",
  });
  const [filterSensitivity, setFilterSensitivity] = useState("all");
  const [filterEntityType, setFilterEntityType] = useState("all");

  const entityTypes = useMemo(
    () => [...new Set(findings.map((f) => f.entity_type))].sort(),
    [findings]
  );

  const rows = useMemo(() => {
    const filtered = findings.filter((f) => {
      if (filterSensitivity !== "all" && f.sensitivity !== filterSensitivity) return false;
      if (filterEntityType !== "all" && f.entity_type !== filterEntityType) return false;
      return true;
    });
    return sortFindings(filtered, sort);
  }, [findings, filterSensitivity, filterEntityType, sort]);

  function handleSort(key: SortKey) {
    setSort((prev) =>
      prev.key === key
        ? { key, dir: prev.dir === "desc" ? "asc" : "desc" }
        : { key, dir: "desc" }
    );
  }

  return (
    <div className="rounded-lg border border-border bg-card">
      {/* Filter bar */}
      <div className="flex items-center gap-3 border-b border-border px-4 py-3">
        <select
          value={filterSensitivity}
          onChange={(e) => setFilterSensitivity(e.target.value)}
          className="h-7 rounded border border-border bg-background px-2 text-xs text-foreground"
        >
          <option value="all">All sensitivities</option>
          <option value="SENSITIVE_PERSONAL">Sensitive Personal</option>
          <option value="HIGH">High</option>
          <option value="MEDIUM">Medium</option>
          <option value="LOW">Low</option>
        </select>
        <select
          value={filterEntityType}
          onChange={(e) => setFilterEntityType(e.target.value)}
          className="h-7 rounded border border-border bg-background px-2 text-xs text-foreground"
        >
          <option value="all">All entity types</option>
          {entityTypes.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
        <span className="ml-auto text-xs text-muted-foreground tabular-nums">
          {rows.length} of {findings.length} findings
        </span>
      </div>

      {/* Table */}
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border">
            <Th sortKey="store" current={sort} onSort={handleSort} className="pl-4 pr-3 w-[30%]">
              Store
            </Th>
            <Th sortKey="field" current={sort} onSort={handleSort} className="px-3 w-[18%]">
              Field
            </Th>
            <Th sortKey="entity_type" current={sort} onSort={handleSort} className="px-3 w-[18%]">
              Entity type
            </Th>
            <Th sortKey="sensitivity" current={sort} onSort={handleSort} className="px-3 w-[14%]">
              Sensitivity
            </Th>
            <Th sortKey="confidence" current={sort} onSort={handleSort} className="pl-3 pr-4 w-[10%] text-right">
              Confidence
            </Th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {rows.map((f, i) => {
            const Icon = STORE_ICON[f.store_type] ?? Database;
            const sensClass = SENSITIVITY_CLASSES[f.sensitivity] ?? SENSITIVITY_CLASSES.LOW;
            return (
              <tr key={i} className="hover:bg-secondary/40 transition-colors">
                {/* Store */}
                <td className="py-2.5 pl-4 pr-3">
                  <StoreCell store={f.store} icon={Icon} />
                </td>
                {/* Field */}
                <td className="px-3 py-2.5">
                  <span className="font-mono text-xs text-foreground">{f.field}</span>
                </td>
                {/* Entity type */}
                <td className="px-3 py-2.5">
                  <span className="inline-flex items-center rounded bg-secondary px-2 py-0.5 font-mono text-xs text-muted-foreground">
                    {f.entity_type}
                  </span>
                </td>
                {/* Sensitivity */}
                <td className="px-3 py-2.5">
                  <span
                    className={cn(
                      "inline-flex items-center rounded px-2 py-0.5 text-xs font-semibold uppercase tracking-wide",
                      sensClass
                    )}
                  >
                    {SENSITIVITY_LABELS[f.sensitivity] ?? f.sensitivity}
                  </span>
                </td>
                {/* Confidence */}
                <td className="py-2.5 pl-3 pr-4 text-right">
                  <span className="font-mono text-xs text-muted-foreground tabular-nums">
                    {f.confidence.toFixed(2)}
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

function StoreCell({ store, icon: Icon }: { store: string; icon: LucideIcon }) {
  const slash = store.indexOf("/");
  const primary = slash === -1 ? store : store.slice(0, slash);
  const secondary = slash === -1 ? null : store.slice(slash + 1);

  return (
    <div className="flex items-center gap-2 min-w-0">
      <Icon className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0">
        <div className="truncate text-xs font-semibold text-foreground">
          {primary}
        </div>
        {secondary && (
          <div className="truncate text-[11px] text-muted-foreground">
            {secondary}
          </div>
        )}
      </div>
    </div>
  );
}

function Th({
  sortKey,
  current,
  onSort,
  children,
  className,
}: {
  sortKey: SortKey;
  current: { key: SortKey; dir: SortDir };
  onSort: (k: SortKey) => void;
  children: React.ReactNode;
  className?: string;
}) {
  const active = current.key === sortKey;
  const Icon = active
    ? current.dir === "desc"
      ? ChevronDown
      : ChevronUp
    : ChevronsUpDown;

  return (
    <th className={cn("py-2.5 text-left", className)}>
      <button
        onClick={() => onSort(sortKey)}
        className="inline-flex items-center gap-1 text-xs font-semibold uppercase tracking-widest text-muted-foreground hover:text-foreground transition-colors"
      >
        {children}
        <Icon className={cn("h-3 w-3 shrink-0", active ? "text-foreground" : "text-border")} />
      </button>
    </th>
  );
}
