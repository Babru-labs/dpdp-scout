"use client";

import { useState } from "react";
import { AlertCircle, Download, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ApiError, fetchBinary } from "@/lib/api";

/**
 * Translate a thrown error from the PDF export flow into a customer-facing
 * message. Same shape as authErrorMessage() but tuned for the export
 * action — copy talks about the PDF, not about login.
 */
function exportErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 401) {
      return "Your session has expired. Sign in again and retry.";
    }
    if (err.status === 404) {
      return "Scan not found. Refresh the page and try again.";
    }
    if (err.status >= 500) {
      return `Couldn't generate PDF (server error ${err.status}). Try again in a moment.`;
    }
    return `Couldn't generate PDF (${err.status}). Try again.`;
  }
  if (err instanceof TypeError && /fetch|network/i.test(err.message)) {
    return "Can't reach the server. Check your connection.";
  }
  return "Couldn't generate PDF. Try again.";
}

export function ExportButton({ scanId }: { scanId: string }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleExport() {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchBinary(`/api/scans/${scanId}/pdf`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const disposition = res.headers.get("content-disposition") ?? "";
      const match = disposition.match(/filename="([^"]+)"/);
      const filename = match?.[1] ?? `dpdp-scan-${scanId.slice(0, 8)}.pdf`;
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(exportErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex flex-col items-end gap-1.5">
      <Button
        variant="outline"
        size="sm"
        onClick={handleExport}
        disabled={loading}
      >
        {loading ? (
          <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />
        ) : (
          <Download className="mr-2 h-3.5 w-3.5" />
        )}
        {loading ? "Generating…" : "Export PDF"}
      </Button>
      {error && (
        <p
          role="alert"
          className="flex items-start gap-1.5 text-sm text-destructive"
        >
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>{error}</span>
        </p>
      )}
    </div>
  );
}
