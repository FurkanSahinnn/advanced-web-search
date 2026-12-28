import { Component, type ErrorInfo, type ReactNode } from "react";
import { useLang } from "../lib/i18n";
import { Button } from "./ui/button";
import { Notice } from "./ui/notice";

/**
 * Keeps a crash inside one part of the page. `resetKey` clears the error when it
 * changes, e.g. on navigation.
 */
export class ErrorBoundary extends Component<
  { children: ReactNode; resetKey?: unknown },
  { error: Error | null }
> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: unknown) {
    return { error: error instanceof Error ? error : new Error(String(error)) };
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error(error, info.componentStack);
  }

  componentDidUpdate(prev: { resetKey?: unknown }) {
    if (this.state.error && prev.resetKey !== this.props.resetKey)
      this.setState({ error: null });
  }

  render() {
    return this.state.error ? (
      <Crash error={this.state.error} />
    ) : (
      this.props.children
    );
  }
}

function Crash({ error }: { error: Error }) {
  const { t } = useLang();
  return (
    <div className="mx-auto w-full max-w-lg px-4 py-12">
      <Notice
        tone="danger"
        title={t("crash.title")}
        action={
          <Button
            size="sm"
            variant="secondary"
            onClick={() => window.location.reload()}
          >
            {t("crash.reload")}
          </Button>
        }
      >
        {t("crash.body")}
        <span className="mt-1 block font-mono text-[11px]">{error.message}</span>
      </Notice>
    </div>
  );
}
