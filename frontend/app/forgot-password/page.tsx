"use client";

import { useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { authErrorMessage } from "@/lib/auth-errors";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await api.auth.forgotPassword(email);
      // Server returns 202 even if the email isn't registered (no user enumeration).
      setSubmitted(true);
    } catch (err) {
      setError(authErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-sm space-y-6 rounded-lg border border-border bg-card p-6 shadow-sm">
        <div>
          <h1 className="text-xl font-semibold text-foreground">Forgot password</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            We'll email you a reset link.
          </p>
        </div>
        {submitted ? (
          <p className="text-sm text-foreground">
            If an account exists for <strong>{email}</strong>, a reset link is on its way.
            Check your inbox (and the spam folder).
          </p>
        ) : (
          <form onSubmit={onSubmit} className="space-y-4">
            <div>
              <label htmlFor="email" className="block text-xs font-medium text-foreground">Email</label>
              <input
                id="email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1 w-full rounded border border-border bg-background px-3 py-2 text-sm"
              />
            </div>
            {error && <p className="text-xs text-destructive">{error}</p>}
            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded bg-foreground px-4 py-2 text-sm font-semibold text-background hover:opacity-80 disabled:opacity-50"
            >
              {submitting ? "Sending..." : "Send reset link"}
            </button>
          </form>
        )}
        <div className="text-xs text-muted-foreground">
          <Link href="/login" className="hover:text-foreground">Back to sign in</Link>
        </div>
      </div>
    </div>
  );
}
