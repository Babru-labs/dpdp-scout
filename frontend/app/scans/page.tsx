import { AppShell } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";

// Scan list page — built in step J
export default function ScansPage() {
  return (
    <AppShell>
      <PageHeader title="Scans" />
      <main className="flex flex-1 items-center justify-center text-sm text-muted-foreground">
        Scan list — coming in next step
      </main>
    </AppShell>
  );
}
