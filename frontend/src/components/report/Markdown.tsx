import {
  createContext,
  memo,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import ReactMarkdown, { type Components, type Options } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import { remarkCitations } from "../../lib/citations";
import { hasMath, parseBlocks, type Block } from "../../lib/markdown";
import { cn } from "../../lib/cn";
import { CiteRef } from "./citations";

type RehypePlugins = NonNullable<Options["rehypePlugins"]>;
type RemarkPlugins = NonNullable<Options["remarkPlugins"]>;

const REMARK: RemarkPlugins = [remarkGfm, remarkMath, remarkCitations];
const NO_REHYPE: RehypePlugins = [];

// KaTeX is most of the size of this part of the app and few reports need it.
let katex: Promise<RehypePlugins> | undefined;
function loadKatex(): Promise<RehypePlugins> {
  katex ??= Promise.all([
    import("rehype-katex"),
    import("katex/dist/katex.min.css"),
  ]).then(
    ([m]): RehypePlugins => [[m.default, { throwOnError: false }]],
    (e: unknown) => {
      katex = undefined;
      throw e;
    },
  );
  return katex;
}

/** The plugins to use; formulas show as TeX until KaTeX has arrived. */
function useKatex(needed: boolean): RehypePlugins {
  const [plugins, setPlugins] = useState(NO_REHYPE);
  useEffect(() => {
    if (!needed) return;
    let active = true;
    loadKatex()
      .then((p) => active && setPlugins(p))
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [needed]);
  return plugins;
}

const HEADING = {
  h1: "mb-4 mt-10 scroll-mt-4 text-[1.7rem] font-bold leading-tight tracking-tight",
  h2: "mb-3 mt-10 scroll-mt-4 text-[1.3rem] font-semibold leading-snug tracking-tight",
  h3: "mb-2 mt-7 scroll-mt-4 text-[1.08rem] font-semibold leading-snug",
  h4: "mb-2 mt-6 scroll-mt-4 text-base font-semibold",
} as const;

function headings(id?: string): Components {
  const make = (Tag: keyof typeof HEADING) =>
    function Heading({ children }: { children?: ReactNode }) {
      return (
        <Tag id={id} className={HEADING[Tag]}>
          {children}
        </Tag>
      );
    };
  return { h1: make("h1"), h2: make("h2"), h3: make("h3"), h4: make("h4") };
}

const InLink = createContext(false);

function ExternalLink({
  href,
  children,
}: {
  href?: string;
  children?: ReactNode;
}) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      className="text-[var(--color-accent-text)] underline decoration-[color-mix(in_srgb,currentColor_45%,transparent)] underline-offset-2 hover:decoration-current"
    >
      <InLink value={true}>{children}</InLink>
    </a>
  );
}

/**
 * Only images that need no other server are shown. A hostile page can make the
 * model write an image whose address carries text of the report, and the browser
 * would send it off without a click. Such an image becomes a link.
 */
function Image({ src, alt }: { src?: string; alt?: string }) {
  const inLink = useContext(InLink);
  const url =
    src && URL.canParse(src, location.href)
      ? new URL(src, location.href)
      : null;
  if (!url) return alt;
  // react-markdown has already removed data: and blob: addresses.
  if (url.origin === location.origin)
    return (
      <img src={src} alt={alt ?? ""} loading="lazy" className="max-w-full" />
    );
  const label = alt?.trim() || url.host;
  return inLink ? label : <ExternalLink href={url.href}>{label}</ExternalLink>;
}

const COMPONENTS: Components = {
  ...headings(),
  p: ({ children }) => <p className="my-4">{children}</p>,
  ul: ({ children }) => (
    <ul className="my-4 list-disc space-y-1.5 pl-5 marker:text-[var(--color-faint)] [&_ol]:my-1.5 [&_ul]:my-1.5">
      {children}
    </ul>
  ),
  ol: ({ children, start }) => (
    <ol
      start={start}
      className="my-4 list-decimal space-y-1.5 pl-6 marker:text-[var(--color-muted)] [&_ol]:my-1.5 [&_ul]:my-1.5"
    >
      {children}
    </ol>
  ),
  li: ({ children }) => <li className="pl-1 [&>p]:my-1.5">{children}</li>,
  a: ({ href, children }) => (
    <ExternalLink href={href}>{children}</ExternalLink>
  ),
  blockquote: ({ children }) => (
    <blockquote className="my-4 border-l-2 border-[var(--color-border-strong)] pl-4 text-[var(--color-muted)]">
      {children}
    </blockquote>
  ),
  code: ({ children, className }) => (
    <code
      className={cn(
        "rounded bg-[var(--color-elevated)] px-1 py-0.5 font-mono text-[0.85em]",
        className,
      )}
    >
      {children}
    </code>
  ),
  // Blocks that scroll sideways take the focus, for scrolling with the keys.
  pre: ({ children }) => (
    <pre
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      className="scrollbar-thin my-4 overflow-x-auto rounded-[var(--radius)] border border-[var(--color-border)] bg-[var(--color-surface-2)] p-3 text-[13px] leading-relaxed [&>code]:bg-transparent [&>code]:p-0 [&>code]:text-[1em]"
    >
      {children}
    </pre>
  ),
  table: ({ children }) => (
    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
    <div tabIndex={0} className="scrollbar-thin my-5 overflow-x-auto">
      <table className="w-full border-collapse text-[0.9rem] leading-normal">
        {children}
      </table>
    </div>
  ),
  th: ({ children, style }) => (
    <th
      style={style}
      className="border-b border-[var(--color-border-strong)] px-2.5 py-2 text-left font-semibold"
    >
      {children}
    </th>
  ),
  td: ({ children, style }) => (
    <td
      style={style}
      className="min-w-24 border-b border-[var(--color-border)] px-2.5 py-2 align-top"
    >
      {children}
    </td>
  ),
  hr: () => <hr className="my-8 border-[var(--color-border)]" />,
  img: ({ src, alt }) => <Image src={src} alt={alt} />,
};
// Not an HTML element, so the types do not know it; see remarkCitations.
(COMPONENTS as Record<string, unknown>)["cite-ref"] = CiteRef;

/** Memoised: while a report streams in, only its last block is parsed again. */
const MarkdownBlock = memo(function MarkdownBlock({
  text,
  headingId,
  rehype,
}: {
  text: string;
  headingId?: string;
  rehype: RehypePlugins;
}) {
  const components = useMemo<Components>(
    () => (headingId ? { ...COMPONENTS, ...headings(headingId) } : COMPONENTS),
    [headingId],
  );
  return (
    <ReactMarkdown
      remarkPlugins={REMARK}
      rehypePlugins={rehype}
      components={components}
    >
      {text}
    </ReactMarkdown>
  );
});

export function MarkdownBlocks({ blocks }: { blocks: Block[] }) {
  const rehype = useKatex(blocks.some((b) => hasMath(b.text)));
  return blocks.map((b, i) => (
    <div key={i}>
      <MarkdownBlock text={b.text} headingId={b.heading?.id} rehype={rehype} />
    </div>
  ));
}

/** Short Markdown: summaries and answers. */
export function Markdown({
  text,
  className,
}: {
  text: string;
  className?: string;
}) {
  const blocks = useMemo(() => parseBlocks(text), [text]);
  return (
    <div className={cn("report-prose", className)}>
      <MarkdownBlocks blocks={blocks} />
    </div>
  );
}
