"use client";

import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Clock, Pause, Play, Pencil, Trash2 } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  api,
  type Schedule,
  type ScheduleCadence,
} from "@/lib/api";
import { mutationErrorMessage } from "@/lib/api-errors";
import { InlineError } from "@/components/shared/InlineError";

type Props = {
  connectionId: string;
  schedule: Schedule | null;
  /** True when the connection has no role_arn — disables the "Add schedule" CTA. */
  disabled?: boolean;
};

const CADENCE_LABELS: Record<ScheduleCadence, string> = {
  daily: "Daily",
  weekly: "Weekly",
  monthly: "Monthly",
};

const WEEKDAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function summarizeSchedule(s: Schedule): string {
  const time = `${String(s.hour_utc).padStart(2, "0")}:00 UTC`;
  if (s.cadence === "daily") return `Daily at ${time}`;
  if (s.cadence === "weekly" && s.day_of_week !== null) {
    return `Weekly on ${WEEKDAY_LABELS[s.day_of_week]} at ${time}`;
  }
  if (s.cadence === "monthly" && s.day_of_month !== null) {
    return `Monthly on day ${s.day_of_month} at ${time}`;
  }
  return CADENCE_LABELS[s.cadence];
}

function formatLocalEquivalent(hourUtc: number): string {
  // Build a Date for today at hour_utc and let the browser format it locally.
  const d = new Date();
  d.setUTCHours(hourUtc, 0, 0, 0);
  return d.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    timeZoneName: "short",
  });
}

function formatRelative(iso: string | null): string {
  if (!iso) return "—";
  const diff = new Date(iso).getTime() - Date.now();
  const abs = Math.abs(diff);
  const mins = Math.round(abs / 60000);
  if (mins < 60) {
    return diff < 0 ? `${mins}m ago` : `in ${mins}m`;
  }
  const hrs = Math.round(mins / 60);
  if (hrs < 48) {
    return diff < 0 ? `${hrs}h ago` : `in ${hrs}h`;
  }
  const days = Math.round(hrs / 24);
  return diff < 0 ? `${days}d ago` : `in ${days}d`;
}

// ---------------------------------------------------------------------------
// Main entry — picks card or empty-state
// ---------------------------------------------------------------------------
export function ScheduleSection({ connectionId, schedule, disabled }: Props) {
  const [editing, setEditing] = useState(false);

  return (
    <div>
      <div className="mb-4 flex items-center gap-2">
        <h2 className="text-sm font-semibold text-foreground">Scheduled scans</h2>
      </div>

      {schedule ? (
        editing ? (
          <ScheduleForm
            connectionId={connectionId}
            initial={schedule}
            onDone={() => setEditing(false)}
          />
        ) : (
          <ScheduleCard
            connectionId={connectionId}
            schedule={schedule}
            onEdit={() => setEditing(true)}
          />
        )
      ) : editing ? (
        <ScheduleForm
          connectionId={connectionId}
          initial={null}
          onDone={() => setEditing(false)}
        />
      ) : (
        <EmptySchedule onAdd={() => setEditing(true)} disabled={!!disabled} />
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Empty / CTA
// ---------------------------------------------------------------------------
function EmptySchedule({ onAdd, disabled }: { onAdd: () => void; disabled: boolean }) {
  return (
    <div className="flex items-center justify-between rounded-lg border border-dashed border-border bg-card px-5 py-4">
      <div className="flex items-center gap-3">
        <Clock className="h-4 w-4 text-muted-foreground" />
        <div>
          <p className="text-sm text-foreground">No schedule set</p>
          <p className="text-xs text-muted-foreground">
            {disabled
              ? "Verify the connection first to schedule recurring scans."
              : "Set up a daily, weekly, or monthly scan."}
          </p>
        </div>
      </div>
      <button
        onClick={onAdd}
        disabled={disabled}
        className={cn(
          "inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-semibold transition-opacity",
          disabled
            ? "cursor-not-allowed bg-secondary text-muted-foreground opacity-50"
            : "bg-foreground text-background hover:opacity-80",
        )}
      >
        Add schedule
      </button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Display card
// ---------------------------------------------------------------------------
function ScheduleCard({
  connectionId,
  schedule,
  onEdit,
}: {
  connectionId: string;
  schedule: Schedule;
  onEdit: () => void;
}) {
  const queryClient = useQueryClient();
  const [actionError, setActionError] = useState<string | null>(null);

  const pauseM = useMutation({
    mutationFn: () =>
      schedule.paused
        ? api.schedules.resume(connectionId)
        : api.schedules.pause(connectionId),
    onMutate: () => setActionError(null),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["connection", connectionId] }),
    onError: (err) => setActionError(mutationErrorMessage(err, {
      action: schedule.paused ? "resume schedule" : "pause schedule",
    })),
  });

  const deleteM = useMutation({
    mutationFn: () => api.schedules.delete(connectionId),
    onMutate: () => setActionError(null),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["connection", connectionId] }),
    onError: (err) => setActionError(mutationErrorMessage(err, {
      action: "remove schedule",
    })),
  });

  function handleDelete() {
    if (!window.confirm("Remove this schedule? Past scans are kept.")) return;
    deleteM.mutate();
  }

  return (
    <div className="rounded-lg border border-border bg-card p-5">
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-foreground">
            {summarizeSchedule(schedule)}
          </p>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Local equivalent: {formatLocalEquivalent(schedule.hour_utc)}
          </p>
        </div>
        <span
          className={cn(
            "inline-flex items-center rounded px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide",
            schedule.paused
              ? "text-muted-foreground bg-secondary"
              : "text-grade-a bg-grade-a-surface",
          )}
        >
          {schedule.paused ? "Paused" : "Active"}
        </span>
      </div>

      <InlineError message={actionError} className="mb-3" />

      <div className="mb-4 grid grid-cols-3 gap-x-6 gap-y-3 border-y border-border py-3">
        <Field label="Sample size">
          <span className="font-mono text-xs">{schedule.sample_size} rows</span>
        </Field>
        <Field label="Last run">
          <span className="text-xs">{formatRelative(schedule.last_run_at)}</span>
        </Field>
        <Field label="Next run">
          <span className="text-xs">
            {schedule.paused ? "Paused" : formatRelative(schedule.next_run_at)}
          </span>
        </Field>
      </div>

      <div className="flex items-center gap-2">
        <button
          onClick={() => pauseM.mutate()}
          disabled={pauseM.isPending}
          className="inline-flex items-center gap-1.5 rounded border border-border bg-background px-3 py-1.5 text-xs font-semibold text-foreground transition-colors hover:bg-secondary disabled:opacity-50"
        >
          {schedule.paused ? (
            <>
              <Play className="h-3 w-3" />
              Resume
            </>
          ) : (
            <>
              <Pause className="h-3 w-3" />
              Pause
            </>
          )}
        </button>
        <button
          onClick={onEdit}
          className="inline-flex items-center gap-1.5 rounded border border-border bg-background px-3 py-1.5 text-xs font-semibold text-foreground transition-colors hover:bg-secondary"
        >
          <Pencil className="h-3 w-3" />
          Edit
        </button>
        <button
          onClick={handleDelete}
          disabled={deleteM.isPending}
          className="ml-auto inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-semibold text-destructive transition-colors hover:bg-destructive/5 disabled:opacity-40"
        >
          <Trash2 className="h-3 w-3" />
          Remove
        </button>
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="mb-0.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
        {label}
      </p>
      <div>{children}</div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Form (create + edit)
// ---------------------------------------------------------------------------
function ScheduleForm({
  connectionId,
  initial,
  onDone,
}: {
  connectionId: string;
  initial: Schedule | null;
  onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const [cadence, setCadence] = useState<ScheduleCadence>(
    initial?.cadence ?? "daily",
  );
  const [hourUtc, setHourUtc] = useState<number>(initial?.hour_utc ?? 2);
  const [dayOfWeek, setDayOfWeek] = useState<number>(initial?.day_of_week ?? 0);
  const [dayOfMonth, setDayOfMonth] = useState<number>(initial?.day_of_month ?? 1);
  const [sampleSize, setSampleSize] = useState<number>(initial?.sample_size ?? 20);
  const [error, setError] = useState<string | null>(null);

  const saveM = useMutation({
    mutationFn: () => {
      const payload = {
        cadence,
        hour_utc: hourUtc,
        day_of_week: cadence === "weekly" ? dayOfWeek : null,
        day_of_month: cadence === "monthly" ? dayOfMonth : null,
        sample_size: sampleSize,
      };
      // POST replaces if one exists (server-side soft-deletes the old) —
      // simpler than tracking create-vs-update from the UI side.
      return api.schedules.create(connectionId, payload);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["connection", connectionId] });
      onDone();
    },
    onError: (err) =>
      setError(mutationErrorMessage(err, { action: "save schedule" })),
  });

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        saveM.mutate();
      }}
      className="space-y-4 rounded-lg border border-border bg-card p-5"
    >
      <div className="grid grid-cols-2 gap-4">
        <FieldLabel htmlFor="cadence" label="Cadence">
          <select
            id="cadence"
            value={cadence}
            onChange={(e) => setCadence(e.target.value as ScheduleCadence)}
            className="w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
          >
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="monthly">Monthly</option>
          </select>
        </FieldLabel>

        <FieldLabel htmlFor="hour_utc" label="Hour (UTC)">
          <select
            id="hour_utc"
            value={hourUtc}
            onChange={(e) => setHourUtc(Number(e.target.value))}
            className="w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
          >
            {Array.from({ length: 24 }, (_, i) => (
              <option key={i} value={i}>
                {String(i).padStart(2, "0")}:00 UTC
              </option>
            ))}
          </select>
          <p className="mt-1 text-[11px] text-muted-foreground">
            Local: {formatLocalEquivalent(hourUtc)}
          </p>
          <p className="text-[11px] text-muted-foreground">
            Schedules fire within ~1 minute of the selected hour.
          </p>
        </FieldLabel>

        {cadence === "weekly" && (
          <FieldLabel htmlFor="day_of_week" label="Day of week">
            <select
              id="day_of_week"
              value={dayOfWeek}
              onChange={(e) => setDayOfWeek(Number(e.target.value))}
              className="w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
            >
              {WEEKDAY_LABELS.map((label, i) => (
                <option key={i} value={i}>
                  {label}
                </option>
              ))}
            </select>
          </FieldLabel>
        )}

        {cadence === "monthly" && (
          <FieldLabel htmlFor="day_of_month" label="Day of month (1–28)">
            <select
              id="day_of_month"
              value={dayOfMonth}
              onChange={(e) => setDayOfMonth(Number(e.target.value))}
              className="w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
            >
              {Array.from({ length: 28 }, (_, i) => (
                <option key={i + 1} value={i + 1}>
                  Day {i + 1}
                </option>
              ))}
            </select>
            <p className="mt-1 text-[11px] text-muted-foreground">
              Capped at 28 — Feb safe.
            </p>
          </FieldLabel>
        )}

        <FieldLabel htmlFor="sample_size" label="Sample size (rows)">
          <input
            id="sample_size"
            type="number"
            min={1}
            max={1000}
            value={sampleSize}
            onChange={(e) => setSampleSize(Number(e.target.value))}
            className="w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
          />
        </FieldLabel>
      </div>

      <InlineError message={error} />

      <div className="flex items-center justify-end gap-2">
        <button
          type="button"
          onClick={onDone}
          className="rounded border border-border bg-background px-3 py-1.5 text-xs font-semibold text-foreground transition-colors hover:bg-secondary"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={saveM.isPending}
          className="rounded bg-foreground px-3 py-1.5 text-xs font-semibold text-background transition-opacity hover:opacity-80 disabled:opacity-50"
        >
          {saveM.isPending ? "Saving…" : "Save schedule"}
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
