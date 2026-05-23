"use client";

import { useState } from "react";
import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { Trash2, Users } from "lucide-react";
import {
  api,
  type InviteResponse,
  type MembershipRole,
  type TeamMember,
} from "@/lib/api";
import { useAuth } from "@/components/auth/AuthProvider";
import { AppShell } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState } from "@/components/shared/EmptyState";
import { InlineError } from "@/components/shared/InlineError";
import { mutationErrorMessage } from "@/lib/api-errors";

const ROLE_LABEL: Record<MembershipRole, string> = {
  admin: "Admin",
  member: "Member",
  viewer: "Viewer",
};


export function TeamView() {
  const { currentRole, user } = useAuth();
  const isAdmin = currentRole === "admin";

  const { data: members, isLoading: membersLoading } = useQuery({
    queryKey: ["team-members"],
    queryFn: api.team.listMembers,
  });
  const { data: invites } = useQuery({
    queryKey: ["team-invites"],
    queryFn: api.invites.list,
    enabled: isAdmin, // viewer/member can't list invites; skip the request
  });

  return (
    <AppShell>
      <PageHeader title="Team" />
      <main className="flex-1">
        <div className="mx-auto max-w-4xl space-y-8 px-8 py-8">
          {isAdmin && <InviteForm />}

          <section>
            <h2 className="mb-3 text-sm font-semibold text-foreground">
              Members
            </h2>
            {membersLoading ? (
              <SkeletonRows />
            ) : !members || members.length === 0 ? (
              <EmptyState
                icon={Users}
                title="No members yet"
                description="Add a teammate via the form above."
              />
            ) : (
              <MembersTable
                members={members}
                isAdmin={isAdmin}
                selfUserId={user?.id ?? null}
              />
            )}
          </section>

          {isAdmin && invites && invites.length > 0 && (
            <section>
              <h2 className="mb-3 text-sm font-semibold text-foreground">
                Pending invitations
              </h2>
              <InvitesTable invites={invites} />
            </section>
          )}
        </div>
      </main>
    </AppShell>
  );
}


// ---------------------------------------------------------------------------
// Invite form
// ---------------------------------------------------------------------------
function InviteForm() {
  const queryClient = useQueryClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<MembershipRole>("member");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const createM = useMutation({
    mutationFn: () => api.invites.create(email, role),
    onSuccess: (inv) => {
      setSuccess(`Invitation sent to ${inv.email}.`);
      setError(null);
      setEmail("");
      queryClient.invalidateQueries({ queryKey: ["team-invites"] });
    },
    onError: (err) => {
      setError(mutationErrorMessage(err, { action: "send invitation" }));
      setSuccess(null);
    },
  });

  return (
    <section>
      <h2 className="mb-3 text-sm font-semibold text-foreground">
        Invite a teammate
      </h2>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          createM.mutate();
        }}
        className="flex gap-3 items-end rounded-lg border border-border bg-card p-4"
      >
        <div className="flex-1">
          <label htmlFor="invite-email" className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Email
          </label>
          <input
            id="invite-email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="teammate@example.com"
            className="w-full rounded border border-border bg-background px-2 py-1.5 text-sm"
          />
        </div>
        <div>
          <label htmlFor="invite-role" className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            Role
          </label>
          <select
            id="invite-role"
            value={role}
            onChange={(e) => setRole(e.target.value as MembershipRole)}
            className="rounded border border-border bg-background px-2 py-1.5 text-sm"
          >
            <option value="viewer">Viewer</option>
            <option value="member">Member</option>
            <option value="admin">Admin</option>
          </select>
        </div>
        <button
          type="submit"
          disabled={createM.isPending}
          className="rounded bg-foreground px-3 py-1.5 text-xs font-semibold text-background hover:opacity-80 disabled:opacity-50"
        >
          {createM.isPending ? "Sending…" : "Send invite"}
        </button>
      </form>
      {success && (
        <p className="mt-2 text-xs text-grade-a" role="status">{success}</p>
      )}
      <InlineError message={error} className="mt-2" />
    </section>
  );
}


// ---------------------------------------------------------------------------
// Members table
// ---------------------------------------------------------------------------
function MembersTable({
  members,
  isAdmin,
  selfUserId,
}: {
  members: TeamMember[];
  isAdmin: boolean;
  selfUserId: string | null;
}) {
  const queryClient = useQueryClient();

  const changeRoleM = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: MembershipRole }) =>
      api.team.changeRole(userId, role),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["team-members"] }),
  });

  const removeM = useMutation({
    mutationFn: (userId: string) => api.team.removeMember(userId),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["team-members"] }),
  });

  const [actionError, setActionError] = useState<string | null>(null);

  return (
    <>
      <div className="rounded-lg border border-border bg-card overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border bg-secondary/30">
              <th className="py-2.5 pl-5 pr-3 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground w-[35%]">
                Email
              </th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground w-[20%]">
                Name
              </th>
              <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground w-[20%]">
                Role
              </th>
              <th className="py-2.5 pl-3 pr-5 text-right text-[11px] font-semibold uppercase tracking-widest text-muted-foreground w-[25%]">
                Actions
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {members.map((m) => {
              const isSelf = m.user_id === selfUserId;
              return (
                <tr key={m.user_id} className="hover:bg-secondary/20">
                  <td className="py-3 pl-5 pr-3">
                    <span className="text-xs text-foreground break-all">
                      {m.email}
                    </span>
                    {isSelf && (
                      <span className="ml-2 text-[11px] text-muted-foreground">
                        (you)
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-3">
                    <span className="text-xs text-muted-foreground">
                      {m.name ?? "—"}
                    </span>
                  </td>
                  <td className="px-3 py-3">
                    {isAdmin ? (
                      <select
                        aria-label={`Role for ${m.email}`}
                        value={m.role}
                        onChange={(e) => {
                          setActionError(null);
                          changeRoleM.mutate(
                            {
                              userId: m.user_id,
                              role: e.target.value as MembershipRole,
                            },
                            {
                              onError: (err) =>
                                setActionError(
                                  mutationErrorMessage(err, { action: "change role" }),
                                ),
                            },
                          );
                        }}
                        className="rounded border border-border bg-background px-2 py-1 text-xs"
                      >
                        <option value="viewer">Viewer</option>
                        <option value="member">Member</option>
                        <option value="admin">Admin</option>
                      </select>
                    ) : (
                      <span className="text-xs text-foreground">
                        {ROLE_LABEL[m.role]}
                      </span>
                    )}
                  </td>
                  <td className="py-3 pl-3 pr-5 text-right">
                    {isAdmin ? (
                      <button
                        onClick={() => {
                          setActionError(null);
                          if (!window.confirm(
                            isSelf
                              ? "Remove yourself from this workspace?"
                              : `Remove ${m.email}?`,
                          )) return;
                          removeM.mutate(m.user_id, {
                            onError: (err) =>
                              setActionError(
                                mutationErrorMessage(err, { action: "remove member" }),
                              ),
                          });
                        }}
                        className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs font-semibold text-destructive transition-colors hover:bg-destructive/5"
                      >
                        <Trash2 className="h-3 w-3" />
                        Remove
                      </button>
                    ) : (
                      <span className="text-xs text-muted-foreground">—</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <InlineError message={actionError} className="mt-2" />
    </>
  );
}


// ---------------------------------------------------------------------------
// Invites table
// ---------------------------------------------------------------------------
function InvitesTable({ invites }: { invites: InviteResponse[] }) {
  const queryClient = useQueryClient();
  const [resendNotice, setResendNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const revokeM = useMutation({
    mutationFn: (id: string) => api.invites.revoke(id),
    onMutate: () => setActionError(null),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["team-invites"] }),
    onError: (err) => setActionError(mutationErrorMessage(err, {
      action: "revoke invitation",
    })),
  });
  const resendM = useMutation({
    mutationFn: (id: string) => api.invites.resend(id),
    onMutate: () => {
      setActionError(null);
      setResendNotice(null);
    },
    onSuccess: (inv) => {
      // Resend mints a fresh token (we don't keep the original
      // plaintext server-side) — both links remain valid until the
      // older one expires. Set expectations so an admin who hits
      // Resend twice doesn't think the first link is invalidated.
      setResendNotice(
        `A new invite link was sent to ${inv.email}. The previous link will continue to work until it expires.`,
      );
      queryClient.invalidateQueries({ queryKey: ["team-invites"] });
    },
    onError: (err) => setActionError(mutationErrorMessage(err, {
      action: "resend invitation",
    })),
  });

  return (
    <>
    <div className="rounded-lg border border-border bg-card overflow-hidden">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border bg-secondary/30">
            <th className="py-2.5 pl-5 pr-3 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">Email</th>
            <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">Role</th>
            <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">Status</th>
            <th className="px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">Sent by</th>
            <th className="py-2.5 pl-3 pr-5 text-right text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {invites.map((inv) => (
            <tr key={inv.id}>
              <td className="py-3 pl-5 pr-3 text-xs break-all">{inv.email}</td>
              <td className="px-3 py-3 text-xs">{ROLE_LABEL[inv.role]}</td>
              <td className="px-3 py-3 text-xs capitalize">{inv.status}</td>
              <td className="px-3 py-3 text-xs text-muted-foreground">
                {inv.invited_by_email ?? "—"}
              </td>
              <td className="py-3 pl-3 pr-5 text-right">
                {inv.status === "pending" || inv.status === "expired" ? (
                  <div className="inline-flex gap-2">
                    <button
                      onClick={() => resendM.mutate(inv.id)}
                      disabled={resendM.isPending}
                      className="rounded border border-border bg-background px-2 py-1 text-xs hover:bg-secondary disabled:opacity-50"
                    >
                      Resend
                    </button>
                    <button
                      onClick={() => revokeM.mutate(inv.id)}
                      disabled={revokeM.isPending || inv.status === "expired"}
                      className="rounded px-2 py-1 text-xs text-destructive hover:bg-destructive/5 disabled:opacity-30"
                    >
                      Revoke
                    </button>
                  </div>
                ) : (
                  <span className="text-xs text-muted-foreground">—</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    {resendNotice && (
      <p className="mt-2 text-xs text-grade-a" role="status">
        {resendNotice}
      </p>
    )}
    <InlineError message={actionError} className="mt-2" />
    </>
  );
}


function SkeletonRows() {
  return (
    <div className="rounded-lg border border-border bg-card">
      {Array.from({ length: 3 }).map((_, i) => (
        <div
          key={i}
          className={`flex items-center gap-4 px-5 py-3 ${i > 0 ? "border-t border-border" : ""}`}
        >
          <div className="h-3 w-32 rounded bg-secondary animate-pulse" />
          <div className="h-3 w-20 rounded bg-secondary animate-pulse" />
          <div className="ml-auto h-3 w-16 rounded bg-secondary animate-pulse" />
        </div>
      ))}
    </div>
  );
}
