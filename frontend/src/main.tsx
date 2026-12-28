import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import "katex/dist/katex.min.css";
import "./index.css";
import { Nav } from "./components/Nav";
import { SettingsProvider } from "./lib/settings-store";
import { Home } from "./pages/Home";
import { Research } from "./pages/Research";
import { Settings } from "./pages/Settings";
import { About } from "./pages/About";
import { RepoSearch } from "./pages/RepoSearch";
import { RepoResults } from "./pages/RepoResults";
import { RepoTrending } from "./pages/RepoTrending";
import { RepoCollections } from "./pages/RepoCollections";

function App() {
  return (
    <BrowserRouter>
      <div className="min-h-screen bg-[var(--color-bg)] text-[var(--color-fg)]">
        <Nav />
        <main>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/research/:projectId" element={<Research />} />
            <Route path="/repos" element={<RepoSearch />} />
            <Route path="/repos/trending" element={<RepoTrending />} />
            <Route path="/repos/collections" element={<RepoCollections />} />
            <Route path="/repos/:searchId" element={<RepoResults />} />
            <Route path="/settings/:section?" element={<Settings />} />
            <Route path="/about" element={<About />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <SettingsProvider>
      <App />
    </SettingsProvider>
  </StrictMode>,
);
