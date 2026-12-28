import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { RefreshCw, TrendingUp } from "lucide-react";
import { api } from "../lib/api";
import { errorText } from "../lib/errors";
import { useLang } from "../lib/i18n";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Spinner } from "../components/ui/spinner";
import { NoModelBanner } from "../components/NoModelBanner";

export function RepoTrending() {
  const { t, lang } = useLang();
  const nav = useNavigate();
  const [language, setLanguage] = useState("");
  const [minStars, setMinStars] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    if (loading) return;
    setLoading(true);
    setError(null);
    try {
      const { search } = await api.getTrending({
        language: language.trim() || undefined,
        min_stars: minStars ? Number(minStars) : undefined,
        ui_language: lang,
      });
      nav(`/repos/${search.id}`);
    } catch (e) {
      setError(errorText(e, t));
      setLoading(false);
    }
  };

  return (
    <div className="mx-auto max-w-[720px] px-4 py-10">
      <div className="mb-6 flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[var(--color-accent-soft)] text-[var(--color-accent)]">
          <TrendingUp size={22} />
        </div>
        <div>
          <h1 className="text-xl font-bold tracking-tight text-[var(--color-fg)]">
            {t("trending.title")}
          </h1>
          <p className="text-sm text-[var(--color-muted)]">
            {t("trending.subtitle")}
          </p>
        </div>
      </div>

      <NoModelBanner className="mb-4" />

      <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
        <div className="grid grid-cols-2 gap-2">
          <Input
            aria-label={t("repo.programmingLanguage")}
            placeholder={t("repo.programmingLanguage")}
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
          />
          <Input
            type="number"
            min={0}
            aria-label={t("repo.minStars")}
            placeholder={t("repo.minStars")}
            value={minStars}
            onChange={(e) => setMinStars(e.target.value)}
          />
        </div>
        <div className="mt-3 flex justify-end">
          <Button onClick={load} disabled={loading}>
            {loading ? <Spinner size={16} /> : <RefreshCw size={16} />}
            {t("trending.refresh")}
          </Button>
        </div>
        {error && (
          <p className="mt-2 text-xs text-[var(--color-danger)]">{error}</p>
        )}
      </div>
    </div>
  );
}
