import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { api } from "../lib/api";
import { errorText } from "../lib/errors";
import { useLang } from "../lib/i18n";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Spinner } from "../components/ui/spinner";
import { Notice } from "../components/ui/notice";
import { NoModelBanner } from "../components/NoModelBanner";
import { FilterField, RepoHeader } from "../components/RepoHeader";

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
    <div className="mx-auto max-w-3xl px-4 py-7 sm:py-10">
      <RepoHeader
        title={t("trending.title")}
        description={t("trending.subtitle")}
      />

      <NoModelBanner className="mb-4" />

      <div className="rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
        <div className="grid grid-cols-2 gap-2">
          <FilterField label={t("repo.programmingLanguage")}>
            <Input
              placeholder="Python"
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
            />
          </FilterField>
          <FilterField label={t("repo.minStars")}>
            <Input
              type="number"
              min={0}
              placeholder="0"
              value={minStars}
              onChange={(e) => setMinStars(e.target.value)}
            />
          </FilterField>
        </div>
        <div className="mt-3 flex justify-end">
          <Button onClick={load} disabled={loading}>
            {loading ? (
              <Spinner size={16} className="text-current!" />
            ) : (
              <ArrowRight size={16} aria-hidden />
            )}
            {t("trending.show")}
          </Button>
        </div>
        {error && (
          <Notice tone="danger" className="mt-3" title={t("home.startFailed")}>
            {error}
          </Notice>
        )}
      </div>
    </div>
  );
}
