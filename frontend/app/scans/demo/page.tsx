import { ScoreCard } from "@/components/scans/ScoreCard";

export default function ScanDemoPage() {
  return (
    <div className="min-h-screen bg-background p-8">
      <div className="mx-auto max-w-4xl">
        <ScoreCard
          score={77}
          grade="B"
          summary="3 compliance gaps identified across 2 data stores. Encryption controls are absent on S3 and DynamoDB. Aadhaar-specific data protections are required under the DPDP Act and UIDAI regulations — immediate remediation recommended before your next audit."
          completedAt="Apr 25, 2026"
          durationSeconds={8.4}
          dataStoresScanned={2}
          findingsCount={12}
          gapsCount={3}
        />
      </div>
    </div>
  );
}
