import { Loader2 } from "lucide-react";
import { useLang } from "../../lib/i18n";
import { cn } from "../../lib/cn";

export function Spinner({
  className,
  size = 16,
}: {
  className?: string;
  size?: number;
}) {
  return (
    <Loader2
      className={cn("animate-spin shrink-0 text-[var(--color-accent-text)]", className)}
      size={size}
      aria-hidden
    />
  );
}

/** While a page or a large part of one loads. */
export function PageSpinner({ className }: { className?: string }) {
  const { t } = useLang();
  return (
    <div
      role="status"
      className={cn("flex items-center justify-center py-20", className)}
    >
      <Spinner size={22} />
      <span className="sr-only">{t("common.loading")}</span>
    </div>
  );
}
