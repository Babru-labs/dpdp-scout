"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Building2, Loader2 } from "lucide-react";
import { useAuth } from "@/components/auth/AuthProvider";
import { api, type ResourceType } from "@/lib/api";

type Props = {
  resourceType: ResourceType;
  resourceId: string;
};

const RESOURCE_LABELS: Record<ResourceType, string> = {
  connection: "connection",
  scan: "scan",
  schedule: "schedule",
  channel: "notification channel",
  invite: "invite",
};

/**
 * Renders on a 404 from a resource detail page. Asks the backend
 * "do I have access to this resource in any of my orgs?" and either:
 *   (a) offers a one-click "Switch to {org_name}" button if accessible
 *       in another workspace, or
 *   (b) shows a generic not-found message if accessible=false (which
 *       includes both "doesn't exist" and "exists in an org I'm not a
 *       member of" — same reply by design, no information disclosure).
 */
export function WrongWorkspace({ resourceType, resourceId }: Props) {
  const { activeOrgId, setActiveOrg } = useAuth();
  const label = RESOURCE_LABELS[resourceType];

  const { data, isLoading, error } = useQuery({
    queryKey: ["resource-access", resourceType, resourceId],
    queryFn: () => api.users.checkResourceAccess(resourceType, resourceId),
    retry: false,
  });

  if (isLoading) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 px-6 py-16 text-center">
        <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
        <p className="text-sm text-muted-foreground">Checking access…</p>
      </div>
    );
  }

  // Network failure or other error from the access-check itself —
  // fall back to a generic not-found rather than showing a confusing
  // "we couldn't check, but you're definitely not allowed" message.
  const accessible = data?.accessible === true;
  const isInOtherOrg =
    accessible && data && data.org_id && data.org_id !== activeOrgId;

  if (isInOtherOrg && data) {
    return (
      <div className="mx-auto flex max-w-md flex-col items-center gap-4 px-6 py-16 text-center">
        <Building2 className="h-8 w-8 text-muted-foreground" />
        <div className="space-y-1">
          <h2 className="text-sm font-semibold text-foreground">
            Wrong workspace
          </h2>
          <p className="text-sm text-muted-foreground">
            This {label} is in <span className="font-medium text-foreground">{data.org_name}</span>.
            Switch workspaces to view it.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setActiveOrg(data.org_id!)}
          className="inline-flex items-center gap-1.5 rounded bg-foreground px-4 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80"
        >
          Switch to {data.org_name}
          <ArrowRight className="h-3.5 w-3.5" />
        </button>
      </div>
    );
  }

  // accessible=false, OR accessible=true but it's somehow our active org
  // (last case shouldn't happen — would mean a real not-found in the
  // current workspace; treat the same way for safety). Also reach here
  // if the access-check itself errored out.
  return (
    <div className="mx-auto flex max-w-md flex-col items-center gap-3 px-6 py-16 text-center">
      <h2 className="text-sm font-semibold text-foreground">Not found</h2>
      <p className="text-sm text-muted-foreground">
        This {label} doesn&apos;t exist or has been deleted.
      </p>
      {error && (
        <p className="text-xs text-muted-foreground">
          (Couldn&apos;t verify access in your other workspaces — try refreshing.)
        </p>
      )}
    </div>
  );
}
