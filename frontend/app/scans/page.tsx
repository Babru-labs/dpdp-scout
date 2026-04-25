import Link from "next/link";
import { Activity } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";
import { ScanTable } from "@/components/scans/ScanTable";
import { EmptyState } from "@/components/shared/EmptyState";
import { DEMO_SCAN_LIST } from "@/lib/fixtures";

export default function ScansPage() {
  const scans = DEMO_SCAN_LIST;

  return (
    <AppShell>
      <PageHeader title="Scans" />
      <main className="flex-1">
        <div className="mx-auto max-w-5xl px-8 py-8">
          {scans.length === 0 ? (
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
