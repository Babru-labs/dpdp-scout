"use client";

import { Check } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Membership, MembershipRole } from "@/lib/api";

type Props = {
  memberships: Membership[];
  activeOrgId: string | null;
  onSwitch: (orgId: string) => void;
};

/**
 * Dropdown panel that lists every membership with role pill + active
 * indicator. Used by both the Sidebar (anchored under the top
 * workspace block) and the PageHeader badge (anchored under the badge).
 *
 * Click on the active row → no-op (don't reload). Click on another row
 * → calls onSwitch(orgId), which the parent wires to AuthProvider.
 * The parent is also responsible for closing the panel on outside-click.
 */
export function WorkspaceSwitcher({ memberships, activeOrgId, onSwitch }: Props) {
  return (
    <ul
      role="listbox"
      aria-label="Switch workspace"
      className="max-h-72 overflow-y-auto py-1"
    >
      {memberships.map((m) => {
        const isActive = m.org_id === activeOrgId;
        return (
          <li key={m.org_id} role="option" aria-selected={isActive}>
            <button
              type="button"
              onClick={() => {
                if (!isActive) onSwitch(m.org_id);
              }}
              className={cn(
                "flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs transition-colors",
                isActive
                  ? "bg-accent/60 text-accent-foreground cursor-default"
                  : "text-foreground hover:bg-accent",
              )}
            >
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{m.org_name}</p>
              </div>
              <RolePill role={m.role} />
              {isActive && <Check className="h-3.5 w-3.5 shrink-0 text-foreground" />}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * Small role indicator. Uses the existing destructive/accent/muted
 * tokens — no new theme colors. Used in both the switcher and the
 * PageHeader badge so role appears consistently.
 */
export function RolePill({ role }: { role: MembershipRole }) {
  const label = role.charAt(0).toUpperCase() + role.slice(1);
  return (
    <span
      className={cn(
        "shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide",
        role === "admin" && "bg-foreground/10 text-foreground",
        role === "member" && "bg-foreground/[0.06] text-muted-foreground",
        role === "viewer" && "bg-muted text-muted-foreground",
      )}
    >
      {label}
    </span>
  );
}
