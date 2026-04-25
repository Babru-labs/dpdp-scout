"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link2 } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState } from "@/components/shared/EmptyState";
import { ConnectionTable, ConnectionTableSkeleton } from "./ConnectionTable";
import { ConnectWizard, type ResumeData } from "./ConnectWizard/index";
import type { Connection } from "@/lib/api";
import { api } from "@/lib/api";

export function ConnectionsView() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [isWizardOpen, setIsWizardOpen] = useState(false);
  const [resumeData, setResumeData] = useState<ResumeData | null>(null);

  const { data: connections, isLoading, isError } = useQuery({
    queryKey: ["connections"],
    queryFn: api.connections.list,
  });

  function openFreshWizard() {
    setResumeData(null);
    setIsWizardOpen(true);
  }

  function closeWizard() {
    setIsWizardOpen(false);
    setResumeData(null);
    queryClient.invalidateQueries({ queryKey: ["connections"] });
  }

  function handleScanStarted(scanId: string) {
    router.push(`/scans/${scanId}`);
  }

  function handleRunScan(connectionId: string) {
    api.scans
      .start({ connection_id: connectionId })
      .then((result) => router.push(`/scans/${result.scan_id}`))
      .catch((err) => alert(err instanceof Error ? err.message : "Failed to start scan."));
  }

  function handleResumeSetup(conn: Connection) {
    setResumeData({
      connectionId: conn.connection_id,
      externalId: conn.external_id,
      name: conn.name ?? "",
      region: conn.region,
      launchStackUrl: conn.launch_stack_url,
      cloudformationUrl: `/api/connections/${conn.connection_id}/cloudformation`,
    });
    setIsWizardOpen(true);
  }

  const addButton = (
    <button
      onClick={openFreshWizard}
      className="inline-flex items-center gap-1.5 rounded bg-foreground px-3 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80"
    >
      Add connection
    </button>
  );

  function renderContent() {
    if (isLoading) return <ConnectionTableSkeleton />;
    if (isError) return (
      <EmptyState
        icon={Link2}
        title="Failed to load connections"
        description="Could not reach the backend. Make sure the server is running on port 8000."
      />
    );
    if (!connections || connections.length === 0) return (
      <EmptyState
        icon={Link2}
        title="No AWS connections yet"
        description="Connect your first AWS account to start scanning."
        action={
          <button
            onClick={openFreshWizard}
            className="inline-flex items-center rounded bg-foreground px-3 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80"
          >
            Add connection
          </button>
        }
      />
    );
    return (
      <ConnectionTable
        connections={connections}
        onRunScan={handleRunScan}
        onResumeSetup={handleResumeSetup}
        onViewDetails={(id) => console.log("View details:", id)}
        onReverify={(id) => console.log("Re-verify:", id)}
        onDelete={(id) => {
          if (window.confirm("Delete this connection? This cannot be undone.")) {
            console.log("Delete:", id);
          }
        }}
      />
    );
  }

  return (
    <AppShell>
      <PageHeader title="Connections" actions={addButton} />
      <main className="flex-1">
        <div className="mx-auto max-w-5xl px-8 py-8">
          {renderContent()}
        </div>
      </main>
      {isWizardOpen && (
        <ConnectWizard
          resumeConnection={resumeData}
          onClose={closeWizard}
          onScanStarted={handleScanStarted}
        />
      )}
    </AppShell>
  );
}
