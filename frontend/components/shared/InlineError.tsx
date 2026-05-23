import { AlertCircle } from "lucide-react";
import { cn } from "@/lib/utils";

type Props = {
  message: string | null | undefined;
  className?: string;
};

/**
 * Standard inline error display: AlertCircle + text-sm destructive +
 * role="alert" so screen readers announce the failure. Renders
 * nothing when `message` is empty/null/undefined so call sites can
 * use it without conditional wrapping:
 *
 *   const [error, setError] = useState<string | null>(null);
 *   ...
 *   <InlineError message={error} />
 *
 * The `role="alert"` is the load-bearing accessibility hook — pair
 * it with copy from `lib/api-errors.ts` so screen-reader users hear
 * the same translated message visual users see.
 *
 * Established by ExportButton (PR #21); generalized here so the
 * ~25 ad-hoc inline destructive paragraphs across the app can
 * collapse to one consistent component.
 */
export function InlineError({ message, className }: Props) {
  if (!message) return null;
  return (
    <p
      role="alert"
      className={cn(
        "flex items-start gap-1.5 text-sm text-destructive",
        className,
      )}
    >
      <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{message}</span>
    </p>
  );
}
