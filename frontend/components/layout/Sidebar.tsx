"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  Activity,
  Bell,
  Building2,
  ChevronsUpDown,
  History,
  Link2,
  LogOut,
  Shield,
  User as UserIcon,
  Users,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useAuth } from "@/components/auth/AuthProvider";
import { WorkspaceSwitcher } from "./WorkspaceSwitcher";

const NAV = [
  { href: "/scans", label: "Scans", icon: Activity },
  { href: "/connections", label: "Connections", icon: Link2 },
  { href: "/settings/team", label: "Team", icon: Users },
  { href: "/settings/notifications", label: "Notifications", icon: Bell },
  { href: "/settings/audit", label: "Audit log", icon: History },
];

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, memberships, activeOrgId, currentRole, setActiveOrg, logout } = useAuth();

  const [switcherOpen, setSwitcherOpen] = useState(false);
  const switcherWrapperRef = useRef<HTMLDivElement>(null);

  // Close the switcher panel when the user clicks anywhere else.
  useEffect(() => {
    if (!switcherOpen) return;
    function onDocClick(e: MouseEvent) {
      if (
        switcherWrapperRef.current &&
        !switcherWrapperRef.current.contains(e.target as Node)
      ) {
        setSwitcherOpen(false);
      }
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [switcherOpen]);

  const activeMembership = memberships.find((m) => m.org_id === activeOrgId);
  const hasMultiple = memberships.length > 1;

  async function handleLogout() {
    await logout();
    router.replace("/login");
  }

  return (
    <aside className="flex h-full w-[220px] shrink-0 flex-col border-r border-sidebar-border bg-sidebar">
      {/* Brand */}
      <div className="flex items-center gap-2.5 border-b border-sidebar-border px-5 py-[18px]">
        <Shield className="h-4 w-4 text-foreground" />
        <span className="text-sm font-semibold tracking-tight text-foreground">
          DPDP Scout
        </span>
      </div>

      {/* Workspace block — always visible at the TOP. Was previously at
          the bottom and conditionally-rendered. Persistent context per
          BUG: "is this broken or am I in the wrong workspace?" */}
      {user && (
        <div ref={switcherWrapperRef} className="relative border-b border-sidebar-border p-3">
          {memberships.length === 0 ? (
            <p className="px-2 py-1 text-[11px] leading-snug text-muted-foreground">
              You haven&apos;t been added to any workspace yet. Contact your administrator.
            </p>
          ) : (
            <>
              <button
                type="button"
                onClick={() => hasMultiple && setSwitcherOpen((v) => !v)}
                disabled={!hasMultiple}
                aria-haspopup={hasMultiple ? "listbox" : undefined}
                aria-expanded={hasMultiple ? switcherOpen : undefined}
                aria-label={hasMultiple ? "Switch workspace" : "Active workspace"}
                className={cn(
                  "flex w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-left transition-colors",
                  hasMultiple
                    ? "hover:bg-accent cursor-pointer"
                    : "cursor-default",
                )}
              >
                <div className="flex min-w-0 flex-1 items-center gap-2">
                  <Building2 className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                  <div className="min-w-0">
                    <p className="truncate text-xs font-semibold text-foreground">
                      {activeMembership?.org_name ?? "—"}
                    </p>
                    {currentRole && (
                      <p className="text-[10px] uppercase tracking-wide text-muted-foreground">
                        {currentRole}
                      </p>
                    )}
                  </div>
                </div>
                {hasMultiple && (
                  <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                )}
              </button>
              {switcherOpen && hasMultiple && (
                <div
                  className="absolute left-3 right-3 top-[calc(100%-4px)] z-20 rounded border border-border bg-popover shadow-md"
                >
                  <WorkspaceSwitcher
                    memberships={memberships}
                    activeOrgId={activeOrgId}
                    onSwitch={(orgId) => {
                      setSwitcherOpen(false);
                      setActiveOrg(orgId);
                    }}
                  />
                </div>
              )}
            </>
          )}
        </div>
      )}

      {/* Nav */}
      <nav className="flex-1 space-y-0.5 px-3 py-4">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = pathname.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex items-center gap-3 rounded px-3 py-2 text-sm transition-colors",
                active
                  ? "bg-accent text-accent-foreground font-medium"
                  : "text-sidebar-foreground hover:bg-accent hover:text-accent-foreground"
              )}
            >
              <Icon className="h-4 w-4 shrink-0" />
              {label}
            </Link>
          );
        })}
      </nav>

      {/* User block at the bottom — account link + sign-out only.
          Workspace info has moved to the top per the persistent-context
          fix; we don't duplicate it here. */}
      {user && (
        <div className="border-t border-sidebar-border px-3 py-3 space-y-1">
          <Link
            href="/account"
            className="flex items-center gap-3 rounded px-3 py-2 text-xs text-sidebar-foreground hover:bg-accent hover:text-accent-foreground"
          >
            <UserIcon className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">{user.name || user.email}</span>
          </Link>
          <button
            onClick={handleLogout}
            className="mt-1 flex w-full items-center gap-3 rounded px-3 py-2 text-xs text-sidebar-foreground hover:bg-accent hover:text-accent-foreground"
          >
            <LogOut className="h-3.5 w-3.5 shrink-0" />
            Sign out
          </button>
        </div>
      )}
    </aside>
  );
}
