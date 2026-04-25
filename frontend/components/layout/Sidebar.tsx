"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, Link2, Shield } from "lucide-react";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/scans", label: "Scans", icon: Activity },
  { href: "/connections", label: "Connections", icon: Link2 },
];

export function Sidebar() {
  const pathname = usePathname();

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
    </aside>
  );
}
