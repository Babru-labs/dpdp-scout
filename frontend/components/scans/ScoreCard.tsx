type Grade = "A" | "B" | "C" | "D" | "F";

type Props = {
  score: number;
  grade: Grade;
  summary: string;
  completedAt: string;
  durationSeconds: number;
  dataStoresScanned: number;
  findingsCount: number;
  gapsCount: number;
};

const GRADE_LABEL: Record<Grade, string> = {
  A: "Excellent",
  B: "Partially Compliant",
  C: "Needs Attention",
  D: "At Risk",
  F: "Non-Compliant",
};

const GRADE_CLASSES: Record<Grade, { text: string; surface: string }> = {
  A: { text: "text-grade-a", surface: "bg-grade-a-surface" },
  B: { text: "text-grade-b", surface: "bg-grade-b-surface" },
  C: { text: "text-grade-c", surface: "bg-grade-c-surface" },
  D: { text: "text-grade-d", surface: "bg-grade-d-surface" },
  F: { text: "text-grade-f", surface: "bg-grade-f-surface" },
};

export function ScoreCard({
  score,
  grade,
  summary,
  completedAt,
  durationSeconds,
  dataStoresScanned,
  findingsCount,
  gapsCount,
}: Props) {
  const { text, surface } = GRADE_CLASSES[grade];

  return (
    <div className="rounded-lg border border-border bg-card px-10 py-12">
      {/* Hero: score + meta label */}
      <div>
        <div className={`text-[128px] font-semibold leading-none tracking-tight ${text}`}>
          {score}
        </div>
        <p className="mt-2 text-sm font-semibold uppercase tracking-widest text-muted-foreground">
          Grade {grade}&nbsp;&nbsp;·&nbsp;&nbsp;Out of 100
        </p>
      </div>

      <div className="my-8 border-t border-border" />

      {/* Summary */}
      <p className="max-w-2xl text-base leading-relaxed text-foreground">
        {summary}
      </p>

      <div className="my-6 border-t border-border" />

      {/* Metadata row */}
      <div className="flex flex-wrap items-center gap-y-2 text-sm text-muted-foreground">
        <Stat value={dataStoresScanned} label="data stores scanned" />
        <Sep />
        <Stat value={findingsCount} label="findings" />
        <Sep />
        <Stat value={gapsCount} label="gaps identified" />
        <Sep />
        <Stat value={`${durationSeconds}s`} label="scan duration" />
        <Sep />
        <Stat value={completedAt} label="completed" />
        <Sep />
        <span
          className={`inline-flex items-center rounded px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${text} ${surface}`}
        >
          {GRADE_LABEL[grade]}
        </span>
      </div>
    </div>
  );
}

function Stat({ value, label }: { value: string | number; label: string }) {
  return (
    <span>
      <span className="font-semibold text-foreground">{value}</span>{" "}
      {label}
    </span>
  );
}

function Sep() {
  return <span className="mx-3 text-border select-none">·</span>;
}
