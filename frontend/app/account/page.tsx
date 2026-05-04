"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/components/auth/AuthProvider";
import { RequireAuth } from "@/components/auth/RequireAuth";

function AccountInner() {
  const { user, refetch } = useAuth();
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [savingName, setSavingName] = useState(false);
  const [savingPassword, setSavingPassword] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    setName(user?.name ?? "");
  }, [user]);

  async function saveName(e: React.FormEvent) {
    e.preventDefault();
    setMessage(null);
    setSavingName(true);
    try {
      await api.auth.updateMe({ name });
      await refetch();
      setMessage("Name updated.");
    } catch {
      setMessage("Failed to update name.");
    } finally {
      setSavingName(false);
    }
  }

  async function savePassword(e: React.FormEvent) {
    e.preventDefault();
    setMessage(null);
    setSavingPassword(true);
    try {
      await api.auth.updateMe({ password });
      setPassword("");
      setMessage("Password updated.");
    } catch {
      setMessage("Failed to update password.");
    } finally {
      setSavingPassword(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6 p-6">
      <h1 className="text-xl font-semibold text-foreground">Account</h1>
      {message && <p className="text-xs text-foreground">{message}</p>}

      <section className="space-y-3 rounded-lg border border-border bg-card p-5">
        <div>
          <p className="text-xs font-medium text-muted-foreground">Email</p>
          <p className="text-sm text-foreground">{user?.email}</p>
        </div>
        <form onSubmit={saveName} className="space-y-3">
          <div>
            <label htmlFor="name" className="block text-xs font-medium text-foreground">Name</label>
            <input
              id="name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-1 w-full rounded border border-border bg-background px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={savingName}
            className="rounded bg-foreground px-4 py-1.5 text-xs font-semibold text-background hover:opacity-80 disabled:opacity-50"
          >
            {savingName ? "Saving..." : "Save"}
          </button>
        </form>
      </section>

      <section className="space-y-3 rounded-lg border border-border bg-card p-5">
        <h2 className="text-sm font-semibold text-foreground">Change password</h2>
        <form onSubmit={savePassword} className="space-y-3">
          <div>
            <label htmlFor="new_password" className="block text-xs font-medium text-foreground">New password</label>
            <input
              id="new_password"
              type="password"
              minLength={8}
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded border border-border bg-background px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={savingPassword || !password}
            className="rounded bg-foreground px-4 py-1.5 text-xs font-semibold text-background hover:opacity-80 disabled:opacity-50"
          >
            {savingPassword ? "Saving..." : "Update password"}
          </button>
        </form>
      </section>
    </div>
  );
}

export default function AccountPage() {
  return (
    <RequireAuth>
      <AccountInner />
    </RequireAuth>
  );
}
