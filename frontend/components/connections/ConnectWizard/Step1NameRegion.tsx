"use client";

import { useState } from "react";
import { Loader2 } from "lucide-react";
import { api } from "@/lib/api";

const REGIONS = [
  { value: "ap-south-1",    label: "ap-south-1 — Mumbai" },
  { value: "ap-south-2",    label: "ap-south-2 — Hyderabad" },
  { value: "ap-southeast-1",label: "ap-southeast-1 — Singapore" },
  { value: "ap-southeast-2",label: "ap-southeast-2 — Sydney" },
  { value: "ap-northeast-1",label: "ap-northeast-1 — Tokyo" },
  { value: "us-east-1",     label: "us-east-1 — N. Virginia" },
  { value: "us-east-2",     label: "us-east-2 — Ohio" },
  { value: "us-west-2",     label: "us-west-2 — Oregon" },
  { value: "eu-west-1",     label: "eu-west-1 — Ireland" },
  { value: "eu-central-1",  label: "eu-central-1 — Frankfurt" },
];

type CompletionData = {
  name: string;
  region: string;
  connectionId: string;
  externalId: string;
  launchStackUrl: string | null;
  cloudformationUrl: string;
};

type Props = {
  initialName: string;
  initialRegion: string;
  alreadyCreated: boolean;
  onComplete: (data: CompletionData) => void;
  onCancel: () => void;
};

export function Step1NameRegion({
  initialName,
  initialRegion,
  alreadyCreated,
  onComplete,
  onCancel,
}: Props) {
  const [name, setName] = useState(initialName);
  const [region, setRegion] = useState(initialRegion);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const nameError =
    name.length > 0 && name.length < 2
      ? "Name must be at least 2 characters."
      : name.length > 60
      ? "Name must be 60 characters or fewer."
      : null;
  const canSubmit = name.trim().length >= 2 && !nameError && !isLoading;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!canSubmit) return;

    if (alreadyCreated) {
      // Already created — just advance with whatever data is in the form
      // (name/region edits are local-only in this MVP)
      return;
    }

    setIsLoading(true);
    setError(null);
    try {
      const result = await api.connections.create({
        name: name.trim(),
        region,
      });
      onComplete({
        name: name.trim(),
        region,
        connectionId: result.connection_id,
        externalId: result.external_id,
        launchStackUrl: result.launch_stack_url,
        cloudformationUrl: result.cloudformation_url,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create connection.");
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit}>
      {/* Body */}
      <div className="space-y-5">
        <div>
          <h2 className="text-sm font-semibold text-foreground">
            Name your connection
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Choose a descriptive label so you can identify this AWS account later.
          </p>
        </div>

        <div className="space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-semibold text-foreground">
              Connection name <span className="text-destructive">*</span>
            </label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Production AWS"
              disabled={isLoading}
              maxLength={60}
              className="h-8 w-full rounded border border-border bg-background px-3 text-sm text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring disabled:opacity-50"
            />
            {nameError && (
              <p className="mt-1 text-xs text-destructive">{nameError}</p>
            )}
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-semibold text-foreground">
              AWS region
            </label>
            <select
              value={region}
              onChange={(e) => setRegion(e.target.value)}
              disabled={isLoading}
              className="h-8 w-full rounded border border-border bg-background px-3 text-sm text-foreground focus:outline-none focus:ring-1 focus:ring-ring disabled:opacity-50"
            >
              {REGIONS.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        {error && (
          <p className="rounded border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
            {error}
          </p>
        )}
      </div>

      {/* Footer */}
      <div className="mt-8 flex items-center justify-between border-t border-border pt-4">
        <button
          type="button"
          onClick={onCancel}
          className="text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={!canSubmit}
          className="inline-flex items-center gap-1.5 rounded bg-foreground px-4 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80 disabled:opacity-40"
        >
          {isLoading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          Continue
        </button>
      </div>
    </form>
  );
}
