"use client";

import { useState } from "react";
import { Check, Copy, Download, ExternalLink } from "lucide-react";
import { api } from "@/lib/api";

type WizardData = {
  name: string;
  region: string;
  connectionId: string;
  externalId: string;
  launchStackUrl: string | null;
  cloudformationUrl: string;
};

type Props = {
  data: WizardData;
  onContinue: () => void;
  onBack: () => void;
};

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  async function handleCopy() {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }
  return (
    <button
      onClick={handleCopy}
      aria-label={copied ? "Copied" : "Copy to clipboard"}
      title="Copy to clipboard"
      className="ml-2 shrink-0 text-muted-foreground transition-colors hover:text-foreground"
    >
      {copied ? (
        <Check className="h-3.5 w-3.5 text-grade-a" />
      ) : (
        <Copy className="h-3.5 w-3.5" />
      )}
    </button>
  );
}

export function Step2Deploy({ data, onContinue, onBack }: Props) {
  function handleDownload() {
    const url = api.connections.cloudformationUrl(data.connectionId);
    const a = document.createElement("a");
    a.href = url;
    a.download = `dpdp-scout-connection-${data.connectionId}.yaml`;
    a.click();
  }

  return (
    <div>
      {/* Body */}
      <div className="space-y-5">
        <div>
          <h2 className="text-sm font-semibold text-foreground">
            Deploy CloudFormation in your AWS account
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">
            We&apos;ve prepared a CloudFormation stack that creates a read-only IAM role
            in your AWS account. We never see your AWS credentials — we use this role
            to scan.
          </p>
        </div>

        <div className="flex gap-3">
          {data.launchStackUrl ? (
            <a
              href={data.launchStackUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded bg-foreground px-4 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              Launch in AWS Console
            </a>
          ) : (
            <button
              disabled
              title="Launch Stack URL not configured — deploy manually using the YAML download."
              className="inline-flex items-center gap-1.5 rounded bg-foreground px-4 py-1.5 text-xs font-semibold text-background opacity-40 cursor-not-allowed"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              Launch in AWS Console
            </button>
          )}
          <button
            onClick={handleDownload}
            className="inline-flex items-center gap-1.5 rounded border border-border bg-background px-4 py-1.5 text-xs font-semibold text-foreground transition-colors hover:bg-secondary"
          >
            <Download className="h-3.5 w-3.5" />
            Download YAML
          </button>
        </div>

        {!data.launchStackUrl && (
          <p className="text-xs text-muted-foreground">
            One-click launch is not configured. Download the YAML and deploy it
            manually via the AWS CloudFormation console.
          </p>
        )}

        {/* Copy fields */}
        <div className="rounded-lg border border-border bg-secondary/40 px-4 py-3 space-y-3">
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-widest text-muted-foreground mb-1">
              Connection ID
            </p>
            <div className="flex items-center">
              <span className="font-mono text-xs text-foreground break-all">
                {data.connectionId}
              </span>
              <CopyButton text={data.connectionId} />
            </div>
          </div>
          <div className="border-t border-border pt-3">
            <p className="text-[10px] font-semibold uppercase tracking-widest text-muted-foreground mb-1">
              External ID
            </p>
            <div className="flex items-center">
              <span className="font-mono text-xs text-foreground break-all">
                {data.externalId}
              </span>
              <CopyButton text={data.externalId} />
            </div>
          </div>
        </div>

        <p className="text-xs text-muted-foreground">
          You&apos;ll need the External ID if deploying the CloudFormation stack manually.
        </p>
      </div>

      {/* Footer */}
      <div className="mt-8 flex items-center justify-between border-t border-border pt-4">
        <button
          type="button"
          onClick={onBack}
          className="text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
        >
          Back
        </button>
        <button
          onClick={onContinue}
          className="rounded bg-foreground px-4 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80"
        >
          Continue
        </button>
      </div>
    </div>
  );
}
