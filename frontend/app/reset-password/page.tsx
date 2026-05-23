"use client";

import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { ApiError, api } from "@/lib/api";
import { authErrorMessage } from "@/lib/api-errors";

function ResetPasswordInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const token = searchParams.get("token") || "";

  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (password !== confirm) {
      setError("Passwords don't match.");
      return;
    }
    setSubmitting(true);
    try {
      await api.auth.resetPassword(token, password);
      setSuccess(true);
      setTimeout(() => router.replace("/login"), 1500);
    } catch (err) {
      // 400/401/422 here means the token is invalid or expired — show
      // token-specific copy. For network/server errors, defer to the
      // shared authErrorMessage helper so the message stays consistent
      // with login/signup.
      if (
        err instanceof ApiError &&
        (err.status === 400 || err.status === 401 || err.status === 422)
      ) {
        setError("Reset failed. The link may be expired — request a new one.");
      } else {
        setError(authErrorMessage(err));
      }
    } finally {
      setSubmitting(false);
    }
  }

  if (!token) {
    return (
      <p className="text-sm text-destructive">
        Missing reset token. <Link href="/forgot-password" className="underline">Request a new link</Link>.
      </p>
    );
  }

  if (success) {
    return (
      <p className="text-sm text-foreground">
        Password updated. Redirecting to sign in...
      </p>
    );
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <div>
        <label htmlFor="password" className="block text-xs font-medium text-foreground">New password</label>
        <input
          id="password"
          type="password"
          required
          minLength={8}
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className="mt-1 w-full rounded border border-border bg-background px-3 py-2 text-sm"
        />
      </div>
      <div>
        <label htmlFor="confirm" className="block text-xs font-medium text-foreground">Confirm password</label>
        <input
          id="confirm"
          type="password"
          required
          minLength={8}
          autoComplete="new-password"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          className="mt-1 w-full rounded border border-border bg-background px-3 py-2 text-sm"
        />
      </div>
      {error && <p className="text-xs text-destructive">{error}</p>}
      <button
        type="submit"
        disabled={submitting}
        className="w-full rounded bg-foreground px-4 py-2 text-sm font-semibold text-background hover:opacity-80 disabled:opacity-50"
      >
        {submitting ? "Updating..." : "Update password"}
      </button>
    </form>
  );
}

export default function ResetPasswordPage() {
  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-sm space-y-6 rounded-lg border border-border bg-card p-6 shadow-sm">
        <div>
          <h1 className="text-xl font-semibold text-foreground">Set a new password</h1>
        </div>
        <Suspense fallback={<p className="text-sm text-muted-foreground">Loading...</p>}>
          <ResetPasswordInner />
        </Suspense>
      </div>
    </div>
  );
}
