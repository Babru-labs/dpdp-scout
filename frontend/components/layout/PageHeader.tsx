"use client";

import { useEffect, useRef, useState } from "react";
import { Building2, ChevronsUpDown } from "lucide-react";
import { cn } from "@/lib/utils";
import { useAuth } from "@/components/auth/AuthProvider";
import { RolePill, WorkspaceSwitcher } from "./WorkspaceSwitcher";

type Props = {
  title: string;
  breadcrumb?: React.ReactNode;
  actions?: React.ReactNode;
};

/**
 * Persistent workspace context badge — always-visible name + role
 * pill on every page that uses PageHeader. Click to open the same
 * workspace-switcher dropdown the sidebar uses (when the user has
 * multiple memberships); single-membership users see context-only,
 * no dropdown affordance.
 *
 * BUG context: founder repeatedly hit "is this broken or am I in
 * the wrong workspace?" before this badge existed.
 */
function WorkspaceBadge() {
  const { memberships, activeOrgId, currentRole, setActiveOrg } = useAuth();
  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function onDocClick(e: MouseEvent) {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  const activeMembership = memberships.find((m) => m.org_id === activeOrgId);
  if (!activeMembership) return null;
  const hasMultiple = memberships.length > 1;

  return (
    <div ref={wrapperRef} className="relative">
      <button
        type="button"
        onClick={() => hasMultiple && setOpen((v) => !v)}
        disabled={!hasMultiple}
        aria-haspopup={hasMultiple ? "listbox" : undefined}
        aria-expanded={hasMultiple ? open : undefined}
        aria-label={hasMultiple ? "Switch workspace" : "Active workspace"}
        className={cn(
          "flex items-center gap-2 rounded border border-border bg-background px-2.5 py-1.5 text-xs text-foreground transition-colors",
          hasMultiple ? "hover:bg-accent cursor-pointer" : "cursor-default",
        )}
      >
        <Building2 className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
        <span className="max-w-[180px] truncate font-medium">
          {activeMembership.org_name}
        </span>
        {currentRole && <RolePill role={currentRole} />}
        {hasMultiple && (
          <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
        )}
      </button>
      {open && hasMultiple && (
        <div className="absolute right-0 top-[calc(100%+4px)] z-20 w-[240px] rounded border border-border bg-popover shadow-md">
          <WorkspaceSwitcher
            memberships={memberships}
            activeOrgId={activeOrgId}
            onSwitch={(orgId) => {
              setOpen(false);
              setActiveOrg(orgId);
            }}
          />
        </div>
      )}
    </div>
  );
}

export function PageHeader({ title, breadcrumb, actions }: Props) {
  return (
    <div className="flex min-h-[50px] shrink-0 items-center justify-between border-b border-border bg-card px-8 py-3">
      <div>
        {breadcrumb && (
          <p className="text-xs text-muted-foreground">{breadcrumb}</p>
        )}
        <h1 className="text-sm font-semibold text-foreground">{title}</h1>
      </div>
      <div className="flex items-center gap-3">
        {actions}
        <WorkspaceBadge />
      </div>
    </div>
  );
}
