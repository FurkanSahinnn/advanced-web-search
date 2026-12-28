import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Nav, TabBar } from "./components/Nav";
import { PageSpinner } from "./components/ui/spinner";
import { Toaster } from "./components/ui/toast";
import { useLang } from "./lib/i18n";
import { Home } from "./pages/Home";

const Research = lazy(() =>
  import("./pages/Research").then((m) => ({ default: m.Research })),
);
const Settings = lazy(() =>
  import("./pages/Settings").then((m) => ({ default: m.Settings })),
);
const About = lazy(() =>
  import("./pages/About").then((m) => ({ default: m.About })),
);
const RepoSearch = lazy(() =>
  import("./pages/RepoSearch").then((m) => ({ default: m.RepoSearch })),
);
const RepoResults = lazy(() =>
  import("./pages/RepoResults").then((m) => ({ default: m.RepoResults })),
);
const RepoTrending = lazy(() =>
  import("./pages/RepoTrending").then((m) => ({ default: m.RepoTrending })),
);
const RepoCollections = lazy(() =>
  import("./pages/RepoCollections").then((m) => ({
    default: m.RepoCollections,
  })),
);

export function App() {
  const { t } = useLang();
  const { pathname } = useLocation();
  return (
    <div className="min-h-dvh bg-[var(--color-bg)] pb-[var(--tabbar-h)] text-[var(--color-fg)]">
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-[var(--color-elevated)] px-3 py-2 text-sm focus:not-sr-only focus:fixed focus:left-3 focus:top-2.5"
      >
        {t("nav.skip")}
      </a>
      <Nav />
      <main id="main" tabIndex={-1} className="outline-none">
        <ErrorBoundary resetKey={pathname}>
          <Suspense fallback={<PageSpinner />}>
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/research/:projectId" element={<ResearchPage />} />
              <Route path="/repos" element={<RepoSearch />} />
              <Route path="/repos/trending" element={<RepoTrending />} />
              <Route path="/repos/collections" element={<RepoCollections />} />
              <Route path="/repos/:searchId" element={<RepoResults />} />
              <Route path="/settings/:section?" element={<Settings />} />
              <Route path="/about" element={<About />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </ErrorBoundary>
      </main>
      <TabBar />
      <Toaster />
    </div>
  );
}

/** One project per mount, so no state leaks from the one before. */
function ResearchPage() {
  const { pathname } = useLocation();
  return <Research key={pathname} />;
}
