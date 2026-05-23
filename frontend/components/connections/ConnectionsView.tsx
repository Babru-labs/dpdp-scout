"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link2 } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState } from "@/components/shared/EmptyState";
import { InlineError } from "@/components/shared/InlineError";
import { ConnectionTable, ConnectionTableSkeleton } from "./ConnectionTable";
import { ConnectWizard, type ResumeData } from "./ConnectWizard/index";
import type { Connection } from "@/lib/api";
import { api } from "@/lib/api";
import { mutationErrorMessage, queryErrorMessage } from "@/lib/api-errors";
import { useAuth } from "@/components/auth/AuthProvider";

export function ConnectionsView() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { currentRole } = useAuth();
  // Adding/deleting connections is admin-only on the backend (RBAC).
  // Mirror that on the UI so non-admins don't see buttons that 403.
  const canManage = currentRole === "admin";
  const [isWizardOpen, setIsWizardOpen] = useState(false);
  const [resumeData, setResumeData] = useState<ResumeData | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [scanError, setScanError] = useState<string | null>(null);

  const { data: connections, isLoading, isError, error } = useQuery({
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
    setScanError(null);
    api.scans
      .start({ connection_id: connectionId })
      .then((result) => router.push(`/scans/${result.scan_id}`))
      .catch((err) => setScanError(mutationErrorMessage(err, { action: "start scan" })));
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

  function handleReverify(conn: Connection) {
    setResumeData({
      connectionId: conn.connection_id,
      externalId: conn.external_id,
      name: conn.name ?? "",
      region: conn.region,
      launchStackUrl: conn.launch_stack_url,
      cloudformationUrl: `/api/connections/${conn.connection_id}/cloudformation`,
      startAtStep: 3,
    });
    setIsWizardOpen(true);
  }

  async function handleDelete(connectionId: string) {
    if (!window.confirm("Delete this connection? This cannot be undone.")) return;
    setDeletingId(connectionId);
    setDeleteError(null);
    try {
      await api.connections.delete(connectionId);
      queryClient.invalidateQueries({ queryKey: ["connections"] });
    } catch (err) {
      setDeleteError(mutationErrorMessage(err, { action: "delete connection" }));
    } finally {
      setDeletingId(null);
    }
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
        title="Couldn't load connections"
        description={queryErrorMessage(error, { resource: "connections" })}
      />
    );
    if (!connections || connections.length === 0) return (
      <EmptyState
        icon={Link2}
        title="No AWS connections yet"
        description={
          canManage
            ? "Connect your first AWS account to start scanning."
            : "Ask an admin to connect an AWS account to this workspace."
        }
        action={
          canManage ? (
            <button
              onClick={openFreshWizard}
              className="inline-flex items-center rounded bg-foreground px-3 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80"
            >
              Add connection
            </button>
          ) : undefined
        }
      />
    );
    return (
      <>
        <InlineError message={deleteError} className="mb-4" />
        <InlineError message={scanError} className="mb-4" />
        <ConnectionTable
          connections={connections}
          onRunScan={handleRunScan}
          onResumeSetup={handleResumeSetup}
          onReverify={handleReverify}
          onDelete={handleDelete}
          deletingId={deletingId}
        />
      </>
    );
  }

  return (
    <AppShell>
      <PageHeader title="Connections" actions={canManage ? addButton : null} />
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
