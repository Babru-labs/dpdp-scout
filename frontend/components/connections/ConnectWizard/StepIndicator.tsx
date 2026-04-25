import { cn } from "@/lib/utils";

const STEPS = [
  { n: 1, label: "Name" },
  { n: 2, label: "Deploy" },
  { n: 3, label: "Verify" },
  { n: 4, label: "Done" },
] as const;

export function StepIndicator({ current }: { current: 1 | 2 | 3 | 4 }) {
  return (
    <div className="flex items-center gap-0">
      {STEPS.map(({ n, label }, i) => {
        const done = n < current;
        const active = n === current;
        return (
          <div key={n} className="flex items-center">
            {/* Connector line */}
            {i > 0 && (
              <div
                className={cn(
                  "h-px w-8",
                  done || active ? "bg-foreground" : "bg-border"
                )}
              />
            )}
            <div className="flex flex-col items-center gap-1">
              <div
                className={cn(
                  "flex h-5 w-5 items-center justify-center rounded-full text-[10px] font-semibold",
                  active && "bg-foreground text-background",
                  done && "bg-foreground text-background",
                  !active && !done && "border border-border text-muted-foreground"
                )}
              >
                {n}
              </div>
              <span
                className={cn(
                  "text-[10px] font-medium uppercase tracking-widest",
                  active ? "text-foreground" : "text-muted-foreground"
                )}
              >
                {label}
              </span>
            </div>
          </div>
        );
      })}
    </div>
  );
}
