"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Activity, Link2, LogOut, Shield, User as UserIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { useAuth } from "@/components/auth/AuthProvider";

const NAV = [
  { href: "/scans", label: "Scans", icon: Activity },
  { href: "/connections", label: "Connections", icon: Link2 },
];

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();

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

      {/* User block */}
      {user && (
        <div className="border-t border-sidebar-border px-3 py-3">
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
