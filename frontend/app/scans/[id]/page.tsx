import { AppShell } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";
import { ScoreCard } from "@/components/scans/ScoreCard";
import { GapsSection } from "@/components/scans/GapsSection";
import { FindingsTable } from "@/components/scans/FindingsTable";
import { ExportButton } from "@/components/scans/ExportButton";
import { DEMO_SCAN } from "@/lib/fixtures";

export default async function ScanPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;

  // Fixture data — wired to API in next step
  const scan = DEMO_SCAN;
  const score = scan.compliance_score;
  const short = id.slice(0, 8);

  return (
    <AppShell>
      <PageHeader
        title={`Scan #${short}`}
        breadcrumb="Scans"
        actions={<ExportButton scanId={id} />}
      />

      <main className="flex-1">
        <div className="mx-auto max-w-5xl space-y-8 px-8 py-8">
          {/* Score */}
          <ScoreCard
            score={score.score}
            grade={score.grade as "A" | "B" | "C" | "D" | "F"}
            summary={score.summary}
            completedAt="Apr 25, 2026"
            durationSeconds={scan.duration_seconds}
            dataStoresScanned={scan.summary.data_stores_scanned}
            findingsCount={scan.summary.findings_count}
            gapsCount={scan.summary.gaps_count}
          />

          {/* Gaps */}
          <GapsSection gaps={scan.gaps} />

          {/* Findings */}
          <section>
            <SectionHeader title="PII Findings" count={scan.findings.length} />
            <FindingsTable findings={scan.findings} />
          </section>
        </div>
      </main>
    </AppShell>
  );
}

function SectionHeader({ title, count }: { title: string; count: number }) {
  return (
    <div className="mb-4 flex items-center gap-4">
      <span className="whitespace-nowrap text-xs font-semibold uppercase tracking-widest text-muted-foreground">
        {title}
      </span>
      <div className="flex-1 border-t border-border" />
      <span className="tabular-nums text-xs font-medium text-muted-foreground">
        {count}
      </span>
    </div>
  );
}
