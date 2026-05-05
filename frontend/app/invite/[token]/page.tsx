"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { ApiError, api, type InvitePreview } from "@/lib/api";
import { authErrorMessage } from "@/lib/auth-errors";
import { useAuth } from "@/components/auth/AuthProvider";

/**
 * /invite/[token] — landing page for invite emails.
 *
 * Two flows:
 *   1. User is already authenticated → POST /api/invites/accept and
 *      redirect to /scans. (Acceptance fails cleanly on email mismatch
 *      / expired / revoked; we surface the error.)
 *   2. User is NOT authenticated → render a signup form pre-filled
 *      with the invited email (from the unauth preview endpoint), and
 *      POST /api/auth/register-with-invite on submit. On success the
 *      backend sets the auth cookie and we navigate to /scans.
 */
export default function InvitePage() {
  return (
    <Suspense fallback={<CenteredCard><p>Loading…</p></CenteredCard>}>
      <InviteInner />
    </Suspense>
  );
}

function CenteredCard({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-sm space-y-5 rounded-lg border border-border bg-card p-6 shadow-sm">
        {children}
      </div>
    </div>
  );
}

function InviteInner() {
  const router = useRouter();
  const params = useParams<{ token: string }>();
  const token = params.token;

  const { isLoading: authLoading, isAuthenticated, refetch } = useAuth();

  const [preview, setPreview] = useState<InvitePreview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);

  // ----- preview fetch (always, regardless of auth state) -----
  useEffect(() => {
    if (!token) return;
    api.invites
      .preview(token)
      .then(setPreview)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 404) {
          setPreviewError(
            "Invitation not found. It may have expired, been revoked, or already been used.",
          );
        } else {
          setPreviewError(authErrorMessage(err));
        }
      });
  }, [token]);

  // ----- if authenticated: auto-accept -----
  const [acceptStatus, setAcceptStatus] = useState<
    "idle" | "accepting" | "ok" | "error"
  >("idle");
  const [acceptError, setAcceptError] = useState<string | null>(null);

  useEffect(() => {
    if (authLoading || !isAuthenticated || !preview) return;
    if (acceptStatus !== "idle") return;
    setAcceptStatus("accepting");
    api.invites
      .accept(token)
      .then(async () => {
        setAcceptStatus("ok");
        await refetch();
        // Brief delay so the user sees "Joined!" before the redirect.
        setTimeout(() => router.replace("/scans"), 800);
      })
      .catch((err) => {
        setAcceptStatus("error");
        if (err instanceof ApiError) {
          setAcceptError(err.body || `Accept failed (${err.status}).`);
        } else {
          setAcceptError(authErrorMessage(err));
        }
      });
  }, [authLoading, isAuthenticated, preview, acceptStatus, token, refetch, router]);

  if (previewError) {
    return (
      <CenteredCard>
        <h1 className="text-lg font-semibold text-foreground">
          Invitation problem
        </h1>
        <p className="text-sm text-destructive">{previewError}</p>
        <Link
          href="/login"
          className="text-xs text-muted-foreground hover:text-foreground"
        >
          Back to sign in
        </Link>
      </CenteredCard>
    );
  }

  if (!preview) {
    return <CenteredCard><p>Loading invitation…</p></CenteredCard>;
  }

  // Authenticated path
  if (isAuthenticated) {
    return (
      <CenteredCard>
        <h1 className="text-lg font-semibold text-foreground">
          Join {preview.org_name}
        </h1>
        {acceptStatus === "accepting" && (
          <p className="text-sm text-muted-foreground">Accepting invitation…</p>
        )}
        {acceptStatus === "ok" && (
          <p className="text-sm text-grade-a">
            Joined as {preview.role}. Redirecting…
          </p>
        )}
        {acceptStatus === "error" && (
          <p className="text-sm text-destructive">{acceptError}</p>
        )}
      </CenteredCard>
    );
  }

  // Unauthenticated path → show signup form
  return <SignupForm token={token} preview={preview} />;
}

function SignupForm({
  token,
  preview,
}: {
  token: string;
  preview: InvitePreview;
}) {
  const router = useRouter();
  const { refetch } = useAuth();
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await api.auth.registerWithInvite({
        email: preview.email,
        password,
        name: name || null,
        invite_token: token,
      });
      await refetch();
      router.replace("/scans");
    } catch (err) {
      setError(authErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <CenteredCard>
      <div>
        <h1 className="text-lg font-semibold text-foreground">
          Join {preview.org_name}
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          You've been invited as a <strong>{preview.role}</strong>.
        </p>
      </div>
      <form onSubmit={onSubmit} className="space-y-4">
        <div>
          <label className="block text-xs font-medium text-foreground">
            Email
          </label>
          <input
            type="email"
            value={preview.email}
            disabled
            className="mt-1 w-full rounded border border-border bg-secondary/40 px-3 py-2 text-sm text-muted-foreground"
          />
          <p className="mt-1 text-[11px] text-muted-foreground">
            This invite is locked to this address.
          </p>
        </div>
        <div>
          <label htmlFor="invite-name" className="block text-xs font-medium text-foreground">
            Name (optional)
          </label>
          <input
            id="invite-name"
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoComplete="name"
            className="mt-1 w-full rounded border border-border bg-background px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label htmlFor="invite-password" className="block text-xs font-medium text-foreground">
            Password
          </label>
          <input
            id="invite-password"
            type="password"
            required
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
            className="mt-1 w-full rounded border border-border bg-background px-3 py-2 text-sm"
          />
        </div>
        {error && (
          <p className="text-xs text-destructive" role="alert">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={submitting}
          className="w-full rounded bg-foreground px-4 py-2 text-sm font-semibold text-background hover:opacity-80 disabled:opacity-50"
        >
          {submitting ? "Creating account…" : "Create account & join"}
        </button>
      </form>
      <p className="text-center text-xs text-muted-foreground">
        Already have an account?{" "}
        <Link href={`/login?next=/invite/${encodeURIComponent(token)}`} className="hover:text-foreground underline">
          Sign in
        </Link>
      </p>
    </CenteredCard>
  );
}
