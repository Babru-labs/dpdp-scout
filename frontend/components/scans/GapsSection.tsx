"use client";

import { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { GapsList } from "./GapsList";
import type { Gap } from "@/lib/api";

export function GapsSection({ gaps }: { gaps: Gap[] }) {
  const [expandAll, setExpandAll] = useState(false);

  return (
    <section>
      <div className="mb-4 flex items-center gap-4">
        <span className="whitespace-nowrap text-xs font-semibold uppercase tracking-widest text-muted-foreground">
          Compliance Gaps
        </span>
        <div className="flex-1 border-t border-border" />
        <button
          onClick={() => setExpandAll((v) => !v)}
          className="flex items-center gap-1 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
        >
          {expandAll ? (
            <ChevronUp className="h-3.5 w-3.5" />
          ) : (
            <ChevronDown className="h-3.5 w-3.5" />
          )}
          {expandAll ? "Collapse all" : "Expand all"}
        </button>
        <span className="tabular-nums text-xs font-medium text-muted-foreground">
          {gaps.length}
        </span>
      </div>
      <GapsList gaps={gaps} expandAll={expandAll} />
    </section>
  );
}
