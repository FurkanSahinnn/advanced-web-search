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
  const { t } = useLang();
  return (
    <Loader2
      className={cn("animate-spin text-[var(--color-accent)]", className)}
      size={size}
      role="img"
      aria-label={t("common.loading")}
    />
  );
}
