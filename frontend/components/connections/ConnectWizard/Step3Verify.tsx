"use client";

import { useState } from "react";
import { ChevronDown, ChevronUp, Loader2 } from "lucide-react";
import { api } from "@/lib/api";

const ARN_RE = /^arn:aws:iam::\d{12}:role\/[\w+=,.@/-]+$/;

type WizardData = {
  connectionId: string;
  externalId: string;
};

type Props = {
  data: WizardData;
  onVerified: () => void;
  onBack: () => void;
  onCancel: () => void;
};

function classifyError(raw: string, externalId: string): string {
  if (raw.includes("does not match")) {
    return `Role ARN format is invalid. Should look like arn:aws:iam::123456789012:role/YourRoleName`;
  }
  if (raw.includes("AccessDenied") || raw.includes("not authorized") || raw.includes("Role assumption failed")) {
    return `We couldn't assume that role. Make sure the CloudFormation stack deployed successfully and the External ID matches: ${externalId}`;
  }
  if (raw.includes("NoSuchEntity") || raw.includes("not found") || raw.includes("does not exist")) {
    return `We couldn't find that role. Did the CloudFormation deployment complete?`;
  }
  return raw;
}

export function Step3Verify({ data, onVerified, onBack, onCancel }: Props) {
  const [roleArn, setRoleArn] = useState("");
  const [isVerifying, setIsVerifying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showHelp, setShowHelp] = useState(false);

  const arnError =
    roleArn.length > 0 && !ARN_RE.test(roleArn)
      ? "That doesn't look like a valid IAM role ARN. Should look like arn:aws:iam::123456789012:role/RoleName"
      : null;
  const canVerify = ARN_RE.test(roleArn) && !isVerifying;

  async function handleVerify(e: React.FormEvent) {
    e.preventDefault();
    if (!canVerify) return;
    setIsVerifying(true);
    setError(null);
    try {
      await api.connections.verify(data.connectionId, { role_arn: roleArn });
      onVerified();
    } catch (err) {
      const raw = err instanceof Error ? err.message : "Verification failed.";
      setError(classifyError(raw, data.externalId));
    } finally {
      setIsVerifying(false);
    }
  }

  return (
    <form onSubmit={handleVerify}>
      {/* Body */}
      <div className="space-y-5">
        <div>
          <h2 className="text-sm font-semibold text-foreground">
            Paste the Role ARN from your CloudFormation stack outputs
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">
            After CloudFormation deployment completes (typically 30–60 seconds), copy
            the Role ARN from the stack&apos;s Outputs tab and paste it below.
          </p>
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-semibold text-foreground">
            Role ARN <span className="text-destructive">*</span>
          </label>
          <input
            type="text"
            value={roleArn}
            onChange={(e) => setRoleArn(e.target.value.trim())}
            placeholder="arn:aws:iam::123456789012:role/DPDPScoutScanner"
            disabled={isVerifying}
            className="h-8 w-full rounded border border-border bg-background px-3 font-mono text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring disabled:opacity-50"
          />
          {arnError && !isVerifying && (
            <p className="mt-1 text-xs text-destructive">{arnError}</p>
          )}
        </div>

        {/* Expandable help */}
        <div>
          <button
            type="button"
            onClick={() => setShowHelp((v) => !v)}
            className="inline-flex items-center gap-1 text-xs text-muted-foreground underline underline-offset-2 transition-colors hover:text-foreground"
          >
            {showHelp ? (
              <ChevronUp className="h-3 w-3" />
            ) : (
              <ChevronDown className="h-3 w-3" />
            )}
            How do I find the Role ARN?
          </button>
          {showHelp && (
            <div className="mt-2 rounded border border-border bg-secondary/40 px-4 py-3 space-y-1.5 text-xs text-muted-foreground">
              <p>
                1. Open the{" "}
                <strong className="text-foreground">CloudFormation console</strong> in
                your AWS account.
              </p>
              <p>
                2. Select the{" "}
                <strong className="text-foreground">dpdp-scout-connection</strong>{" "}
                stack.
              </p>
              <p>
                3. Click the <strong className="text-foreground">Outputs</strong> tab.
              </p>
              <p>
                4. Copy the value of{" "}
                <strong className="font-mono text-foreground">RoleArn</strong>.
              </p>
            </div>
          )}
        </div>

        {isVerifying && (
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            Verifying with AWS — this takes a few seconds&hellip;
          </div>
        )}

        {error && !isVerifying && (
          <p className="rounded border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
            {error}
          </p>
        )}
      </div>

      {/* Footer */}
      <div className="mt-8 flex items-center justify-between border-t border-border pt-4">
        <button
          type="button"
          onClick={onBack}
          disabled={isVerifying}
          className="text-xs font-medium text-muted-foreground transition-colors hover:text-foreground disabled:opacity-40"
        >
          Back
        </button>
        <button
          type="submit"
          disabled={!canVerify}
          className="inline-flex items-center gap-1.5 rounded bg-foreground px-4 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80 disabled:opacity-40"
        >
          {isVerifying && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          Verify connection
        </button>
      </div>
    </form>
  );
}
