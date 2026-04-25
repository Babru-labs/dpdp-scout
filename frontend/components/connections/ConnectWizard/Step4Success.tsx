"use client";

import { useState } from "react";
import { CheckCircle2, Loader2 } from "lucide-react";
import { api } from "@/lib/api";

type WizardData = {
  connectionId: string;
  name: string;
};

type Props = {
  data: WizardData;
  onScanStarted?: (scanId: string) => void;
  onDone: () => void;
};

export function Step4Success({ data, onScanStarted, onDone }: Props) {
  const [isStarting, setIsStarting] = useState(false);
  const [scanError, setScanError] = useState<string | null>(null);

  async function handleRunScan() {
    setIsStarting(true);
    setScanError(null);
    try {
      const result = await api.scans.start({ connection_id: data.connectionId });
      onDone();
      onScanStarted?.(result.scan_id);
    } catch (err) {
      setScanError(err instanceof Error ? err.message : "Failed to start scan.");
      setIsStarting(false);
    }
  }

  return (
    <div>
      {/* Body */}
      <div className="flex flex-col items-center py-4 text-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-full bg-grade-a-surface">
          <CheckCircle2 className="h-6 w-6 text-grade-a" />
        </div>
        <h2 className="mt-4 text-sm font-semibold text-foreground">
          Connection verified
        </h2>
        <p className="mt-1 max-w-xs text-xs text-muted-foreground">
          {`Your AWS account${data.name ? ` "${data.name}"` : ""} is connected. You can now run scans whenever you'd like.`}
        </p>

        {scanError && (
          <p className="mt-4 rounded border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
            {scanError}
          </p>
        )}
      </div>

      {/* Footer */}
      <div className="mt-6 flex items-center justify-end gap-3 border-t border-border pt-4">
        <button
          type="button"
          onClick={onDone}
          className="rounded border border-border bg-background px-4 py-1.5 text-xs font-semibold text-foreground transition-colors hover:bg-secondary"
        >
          Done
        </button>
        <button
          type="button"
          onClick={handleRunScan}
          disabled={isStarting}
          className="inline-flex items-center gap-1.5 rounded bg-foreground px-4 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80 disabled:opacity-40"
        >
          {isStarting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          Run scan now
        </button>
      </div>
    </div>
  );
}
