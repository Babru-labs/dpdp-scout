"use client";

import { Download } from "lucide-react";
import { Button } from "@/components/ui/button";

export function ExportButton({ scanId }: { scanId: string }) {
  return (
    <Button
      variant="outline"
      size="sm"
      onClick={() => console.log("Export PDF", scanId)}
    >
      <Download className="mr-2 h-3.5 w-3.5" />
      Export PDF
    </Button>
  );
}
