"use client";

import { useState } from "react";
import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  Bell,
  Check,
  Mail,
  MessageSquare,
  Pencil,
  Send,
  Trash2,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import {
  api,
  type ChannelType,
  type NotificationChannel,
  type NotificationEventType,
  type NotificationPreference,
} from "@/lib/api";
import { AppShell } from "@/components/layout/AppShell";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState } from "@/components/shared/EmptyState";
import { InlineError } from "@/components/shared/InlineError";
import { mutationErrorMessage, queryErrorMessage } from "@/lib/api-errors";

const EVENT_LABELS: Record<NotificationEventType, string> = {
  "scan.completed": "Scan completed",
  "scan.failed": "Scan failed",
  "compliance.score_changed": "Compliance score changed",
};

const ALL_EVENTS: NotificationEventType[] = [
  "scan.completed",
  "scan.failed",
  "compliance.score_changed",
];

export function NotificationsView() {
  const [adding, setAdding] = useState(false);

  const { data: channels, isLoading, isError, error } = useQuery({
    queryKey: ["notification-channels"],
    queryFn: api.notifications.listChannels,
  });

  return (
    <AppShell>
      <PageHeader
        title="Notifications"
        actions={
          <button
            onClick={() => setAdding(true)}
            className="inline-flex items-center gap-1.5 rounded bg-foreground px-3 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80"
          >
            Add channel
          </button>
        }
      />

      <main className="flex-1">
        <div className="mx-auto max-w-3xl space-y-6 px-8 py-8">
          {adding && (
            <ChannelForm
              initial={null}
              onCancel={() => setAdding(false)}
              onSaved={() => setAdding(false)}
            />
          )}

          {isLoading && <SkeletonChannel />}
          {isError && (
            <EmptyState
              icon={Bell}
              title="Couldn't load notification channels"
              description={queryErrorMessage(error, { resource: "notification channels" })}
            />
          )}
          {channels && channels.length === 0 && !adding && (
            <EmptyState
              icon={Bell}
              title="No notification channels"
              description="Add a Slack webhook or an email address to start receiving scan alerts."
              action={
                <button
                  onClick={() => setAdding(true)}
                  className="inline-flex items-center rounded bg-foreground px-3 py-1.5 text-xs font-semibold text-background hover:opacity-80"
                >
                  Add your first channel
                </button>
              }
            />
          )}
          {channels && channels.map((c) => (
            <ChannelCard key={c.id} channel={c} />
          ))}
        </div>
      </main>
    </AppShell>
  );
}


// ---------------------------------------------------------------------------
// Channel card — collapsed view + per-event preference toggles
// ---------------------------------------------------------------------------
function ChannelCard({ channel }: { channel: NotificationChannel }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [testStatus, setTestStatus] = useState<"idle" | "ok" | "error">("idle");
  const [testError, setTestError] = useState<string | null>(null);

  const [actionError, setActionError] = useState<string | null>(null);

  const testM = useMutation({
    mutationFn: () => api.notifications.testChannel(channel.id),
    onMutate: () => {
      setTestStatus("idle");
      setTestError(null);
    },
    onSuccess: () => setTestStatus("ok"),
    onError: (err) => {
      setTestStatus("error");
      setTestError(mutationErrorMessage(err, { action: "test channel" }));
    },
  });

  const deleteM = useMutation({
    mutationFn: () => api.notifications.deleteChannel(channel.id),
    onMutate: () => setActionError(null),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["notification-channels"] }),
    onError: (err) => setActionError(mutationErrorMessage(err, {
      action: "remove channel",
    })),
  });

  const Icon = channel.channel_type === "slack" ? MessageSquare : Mail;
  const target =
    channel.channel_type === "slack"
      ? (channel.config.webhook_url as string | undefined) ?? "(no webhook)"
      : (channel.config.to_address as string | undefined) ?? "(no address)";

  if (editing) {
    return (
      <ChannelForm
        initial={channel}
        onCancel={() => setEditing(false)}
        onSaved={() => setEditing(false)}
      />
    );
  }

  return (
    <div className="rounded-lg border border-border bg-card p-5">
      <div className="mb-4 flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <Icon className="h-4 w-4 mt-0.5 text-muted-foreground" />
          <div>
            <p className="text-sm font-semibold text-foreground">
              {channel.name}
            </p>
            <p className="mt-0.5 break-all font-mono text-[11px] text-muted-foreground">
              {target}
            </p>
          </div>
        </div>
        <span
          className={cn(
            "inline-flex items-center rounded px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide",
            channel.is_enabled
              ? "text-grade-a bg-grade-a-surface"
              : "text-muted-foreground bg-secondary",
          )}
        >
          {channel.is_enabled ? "Enabled" : "Disabled"}
        </span>
      </div>

      <PreferenceList channel={channel} />

      <div className="mt-4 flex items-center gap-2 border-t border-border pt-3">
        <button
          onClick={() => testM.mutate()}
          disabled={testM.isPending}
          className="inline-flex items-center gap-1.5 rounded border border-border bg-background px-3 py-1.5 text-xs font-semibold text-foreground transition-colors hover:bg-secondary disabled:opacity-50"
        >
          <Send className="h-3 w-3" />
          {testM.isPending
            ? "Sending…"
            : testStatus === "ok"
            ? "Sent ✓"
            : "Test"}
        </button>
        <button
          onClick={() => setEditing(true)}
          className="inline-flex items-center gap-1.5 rounded border border-border bg-background px-3 py-1.5 text-xs font-semibold text-foreground transition-colors hover:bg-secondary"
        >
          <Pencil className="h-3 w-3" />
          Edit
        </button>
        <button
          onClick={() => {
            if (window.confirm(`Remove channel "${channel.name}"?`)) deleteM.mutate();
          }}
          className="ml-auto inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-semibold text-destructive transition-colors hover:bg-destructive/5"
        >
          <Trash2 className="h-3 w-3" />
          Remove
        </button>
      </div>

      <InlineError
        message={testStatus === "error" ? testError : null}
        className="mt-3"
      />
      <InlineError message={actionError} className="mt-3" />
    </div>
  );
}


function PreferenceList({ channel }: { channel: NotificationChannel }) {
  const queryClient = useQueryClient();
  const [prefError, setPrefError] = useState<string | null>(null);

  const upsertM = useMutation({
    mutationFn: ({
      eventType, body,
    }: { eventType: NotificationEventType; body: { is_enabled: boolean; config: Record<string, unknown> } }) =>
      api.notifications.upsertPreference(channel.id, eventType, body),
    onMutate: () => setPrefError(null),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["notification-channels"] }),
    onError: (err) => setPrefError(mutationErrorMessage(err, {
      action: "update notification preference",
    })),
  });

  function getPref(et: NotificationEventType): NotificationPreference | undefined {
    return channel.preferences.find((p) => p.event_type === et);
  }

  return (
    <div className="space-y-2">
      <InlineError message={prefError} />
      {ALL_EVENTS.map((et) => {
        const pref = getPref(et);
        const enabled = pref?.is_enabled ?? false;
        const threshold =
          (pref?.config?.threshold as number | undefined) ?? null;
        return (
          <div
            key={et}
            className="flex items-center justify-between gap-3 rounded border border-border px-3 py-2"
          >
            <div className="flex items-center gap-3">
              <input
                id={`${channel.id}-${et}`}
                type="checkbox"
                checked={enabled}
                onChange={(e) =>
                  upsertM.mutate({
                    eventType: et,
                    body: {
                      is_enabled: e.target.checked,
                      config: pref?.config ?? {},
                    },
                  })
                }
                className="h-4 w-4 cursor-pointer"
              />
              <label
                htmlFor={`${channel.id}-${et}`}
                className="cursor-pointer text-xs text-foreground"
              >
                {EVENT_LABELS[et]}
              </label>
            </div>
            {et === "compliance.score_changed" && enabled && (
              <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                <span>Threshold (pts):</span>
                <input
                  type="number"
                  min={1}
                  max={100}
                  defaultValue={threshold ?? 5}
                  onBlur={(e) =>
                    upsertM.mutate({
                      eventType: et,
                      body: {
                        is_enabled: true,
                        config: { threshold: Number(e.target.value) },
                      },
                    })
                  }
                  className="w-16 rounded border border-border bg-background px-1.5 py-0.5 text-xs"
                  aria-label="Score change threshold"
                />
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}


function SkeletonChannel() {
  return (
    <div className="rounded-lg border border-border bg-card p-5">
      <div className="h-4 w-40 rounded bg-secondary animate-pulse" />
      <div className="mt-2 h-3 w-64 rounded bg-secondary animate-pulse" />
      <div className="mt-5 space-y-2">
        {[1, 2, 3].map((i) => (
          <div key={i} className="h-9 rounded border border-border bg-secondary/40 animate-pulse" />
        ))}
      </div>
    </div>
  );
}


// ---------------------------------------------------------------------------
// Add / edit form
// ---------------------------------------------------------------------------
function ChannelForm({
  initial,
  onCancel,
  onSaved,
}: {
  initial: NotificationChannel | null;
  onCancel: () => void;
  onSaved: () => void;
}) {
  const queryClient = useQueryClient();
  const [name, setName] = useState(initial?.name ?? "");
  const [type, setType] = useState<ChannelType>(
    initial?.channel_type ?? "slack",
  );
  const [webhookUrl, setWebhookUrl] = useState<string>(
    (initial?.config?.webhook_url as string | undefined) ?? "",
  );
  const [toAddress, setToAddress] = useState<string>(
    (initial?.config?.to_address as string | undefined) ?? "",
  );
  const [error, setError] = useState<string | null>(null);

  const saveM = useMutation({
    mutationFn: () => {
      const config =
        type === "slack"
          ? { webhook_url: webhookUrl }
          : { to_address: toAddress };
      if (initial) {
        return api.notifications.updateChannel(initial.id, { name, config });
      }
      return api.notifications.createChannel({
        name,
        channel_type: type,
        config,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["notification-channels"] });
      onSaved();
    },
    onError: (err) =>
      setError(mutationErrorMessage(err, {
        action: initial ? "update channel" : "create channel",
      })),
  });

  const isEdit = initial !== null;
  const slackHelpUrl = "https://api.slack.com/messaging/webhooks";

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        saveM.mutate();
      }}
      className="space-y-4 rounded-lg border border-border bg-card p-5"
    >
      <h3 className="text-sm font-semibold text-foreground">
        {isEdit ? `Edit ${initial.name}` : "Add notification channel"}
      </h3>

      <div className="grid grid-cols-2 gap-4">
        <FieldLabel htmlFor="ch-name" label="Name">
          <input
            id="ch-name"
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
            maxLength={128}
            className="w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
          />
        </FieldLabel>

        {!isEdit && (
          <FieldLabel htmlFor="ch-type" label="Type">
            <select
              id="ch-type"
              value={type}
              onChange={(e) => setType(e.target.value as ChannelType)}
              className="w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
            >
              <option value="slack">Slack</option>
              <option value="email">Email</option>
            </select>
          </FieldLabel>
        )}
      </div>

      {type === "slack" ? (
        <FieldLabel htmlFor="ch-webhook" label="Slack webhook URL">
          <input
            id="ch-webhook"
            type="url"
            value={webhookUrl}
            onChange={(e) => setWebhookUrl(e.target.value)}
            required
            placeholder="https://hooks.slack.com/services/T.../B.../..."
            className="w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
          />
          <p className="mt-1 text-[11px] text-muted-foreground">
            Create an incoming webhook in your Slack workspace, then paste the
            URL here.{" "}
            <a
              href={slackHelpUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="underline hover:no-underline"
            >
              How
            </a>
            .
          </p>
        </FieldLabel>
      ) : (
        <FieldLabel htmlFor="ch-email" label="Email address">
          <input
            id="ch-email"
            type="email"
            value={toAddress}
            onChange={(e) => setToAddress(e.target.value)}
            required
            placeholder="oncall@example.com"
            className="w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
          />
          <p className="mt-1 text-[11px] text-muted-foreground">
            Sent from the configured Resend sender. In dev without an API key
            the message is logged to the worker stderr (StubSender).
          </p>
          <p className="text-[11px] text-muted-foreground">
            Use a real domain like <code>example.com</code> for testing — RFC
            reserves <code>.test</code> and <code>.local</code> and the
            validator will reject them.
          </p>
        </FieldLabel>
      )}

      <InlineError message={error} />

      <div className="flex items-center justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="rounded border border-border bg-background px-3 py-1.5 text-xs font-semibold text-foreground transition-colors hover:bg-secondary"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={saveM.isPending}
          className="rounded bg-foreground px-3 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80 disabled:opacity-50"
        >
          {saveM.isPending ? "Saving…" : isEdit ? "Save changes" : "Create channel"}
        </button>
      </div>
    </form>
  );
}


function FieldLabel({
  htmlFor,
  label,
  children,
}: {
  htmlFor: string;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <label
        htmlFor={htmlFor}
        className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wide text-muted-foreground"
      >
        {label}
      </label>
      {children}
    </div>
  );
}
