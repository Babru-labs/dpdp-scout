"use client";

import Link from "next/link";
import { Activity } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";
import { ScanTable, ScanTableSkeleton } from "@/components/scans/ScanTable";
import { EmptyState } from "@/components/shared/EmptyState";
import { RequireAuth } from "@/components/auth/RequireAuth";
import { api } from "@/lib/api";

export default function ScansPage() {
  return (
    <RequireAuth>
      <ScansPageInner />
    </RequireAuth>
  );
}

function ScansPageInner() {
  const { data: scans, isLoading, isError } = useQuery({
    queryKey: ["scans"],
    queryFn: api.scans.list,
  });

  return (
    <AppShell>
      <PageHeader title="Scans" />
      <main className="flex-1">
        <div className="mx-auto max-w-5xl px-8 py-8">
          {isLoading ? (
            <ScanTableSkeleton />
          ) : isError ? (
            <EmptyState
              icon={Activity}
              title="Failed to load scans"
              description="Could not reach the backend. Make sure the server is running on port 8000."
            />
          ) : !scans || scans.length === 0 ? (
            <EmptyState
              icon={Activity}
              title="No scans yet"
              description="Run your first scan from the Connections page."
              action={
                <Link
                  href="/connections"
                  className="inline-flex items-center rounded bg-foreground px-3 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80"
                >
                  Go to Connections
                </Link>
              }
            />
          ) : (
            <ScanTable scans={scans} />
          )}
        </div>
      </main>
    </AppShell>
  );
}
