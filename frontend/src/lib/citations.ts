// Citation markers in report text: [1], [1, 2], [1-3] and runs like [1][2].
// Pure functions; the only place that knows the grammar.

const NUMBER = String.raw`\d{1,3}`;
const PART = String.raw`${NUMBER}(?:\s*[-–—]\s*${NUMBER})?`;
// Three digits at most, so that a year such as [2023] stays text.
const MARKER = String.raw`\[\s*(${PART}(?:\s*[,;]\s*${PART})*)\s*\]`;

/** A range longer than this is not a citation, whatever it looks like. */
const MAX_RANGE = 30;

export type CitationSegment =
  | { type: "text"; value: string }
  | { type: "cite"; numbers: number[]; raw: string };

/** The numbers inside one pair of brackets ("1, 3-5"), or null. */
export function parseMarker(inner: string): number[] | null {
  const numbers: number[] = [];
  for (const part of inner.split(/[,;]/)) {
    const m = /^\s*(\d{1,3})(?:\s*[-–—]\s*(\d{1,3}))?\s*$/.exec(part);
    if (!m) return null;
    const from = Number(m[1]);
    const to = m[2] === undefined ? from : Number(m[2]);
    if (from < 1 || to < from || to - from >= MAX_RANGE) return null;
    for (let n = from; n <= to; n++) if (!numbers.includes(n)) numbers.push(n);
  }
  return numbers;
}

/**
 * Splits plain text (no code, no math) at its citation markers. Neighbouring
 * markers become one segment. With `isKnown`, a marker none of whose numbers
 * is known stays text.
 */
export function splitCitations(
  text: string,
  isKnown: (n: number) => boolean = () => true,
): CitationSegment[] {
  const out: CitationSegment[] = [];
  const pushText = (value: string) => {
    if (!value) return;
    const last = out[out.length - 1];
    if (last?.type === "text") last.value += value;
    else out.push({ type: "text", value });
  };
  let at = 0;
  for (const m of text.matchAll(new RegExp(MARKER, "g"))) {
    const numbers = parseMarker(m[1])?.filter(isKnown);
    if (!numbers?.length) continue;
    pushText(text.slice(at, m.index));
    at = m.index + m[0].length;
    const last = out[out.length - 1];
    if (last?.type === "cite") {
      last.raw += m[0];
      for (const n of numbers)
        if (!last.numbers.includes(n)) last.numbers.push(n);
    } else out.push({ type: "cite", numbers, raw: m[0] });
  }
  pushText(text.slice(at));
  return out;
}

// Closed code and math first, then what is still open while the text streams in.
const LITERAL = new RegExp(
  [
    "(?:^|\\n)[ \\t]*(`{3,}|~{3,})[\\s\\S]*?(?:\\n[ \\t]*\\1[^\\n]*|$)",
    "(`+)(?!`)[^`][\\s\\S]*?\\2(?!`)",
    "`[^`\\n]*$",
    "\\$\\$[\\s\\S]*?(?:\\$\\$|$)",
    "(?<![\\\\$])\\$(?![\\s$\\d])[^$\\n]*?(?<![\\s\\\\])\\$(?!\\d)",
  ].join("|"),
  "g",
);

/** Every cited number in a Markdown text; code and math do not count. */
export function citedNumbers(markdown: string): Set<number> {
  const found = new Set<number>();
  for (const seg of splitCitations(markdown.replace(LITERAL, "\u0000")))
    if (seg.type === "cite") seg.numbers.forEach((n) => found.add(n));
  return found;
}

/**
 * Which numbers cite which source, for the numbers that appear in `texts`.
 * `sourceOf` resolves a number; unknown ones are left out.
 */
export function citedSources(
  texts: (string | null | undefined)[],
  sourceOf: (n: number) => number | undefined,
): Map<number, number[]> {
  const out = new Map<number, number[]>();
  const numbers = new Set<number>();
  for (const text of texts)
    if (text) citedNumbers(text).forEach((n) => numbers.add(n));
  for (const n of [...numbers].sort((a, b) => a - b)) {
    const id = sourceOf(n);
    if (id !== undefined) out.set(id, [...(out.get(id) ?? []), n]);
  }
  return out;
}

// ----- remark plugin -----

interface MdNode {
  type: string;
  value?: string;
  children?: MdNode[];
  identifier?: string;
  referenceType?: string;
  data?: Record<string, unknown>;
}

function citeNode(numbers: number[]): MdNode {
  return {
    type: "citation",
    children: [],
    data: { hName: "cite-ref", hProperties: { numbers: numbers.join(",") } },
  };
}

function plainText(node: MdNode): string {
  return node.value ?? (node.children ?? []).map(plainText).join("");
}

/** "[1]" that Markdown took for a link because the text defines "[1]: https://…". */
function referenceNumbers(node: MdNode): number[] | null {
  if (node.type !== "linkReference") return null;
  const label = parseMarker(plainText(node));
  if (!label) return null;
  const target =
    node.referenceType === "full" ? parseMarker(node.identifier ?? "") : [];
  return target && [...new Set([...label, ...target])];
}

/**
 * Turns citation markers into <cite-ref numbers="1,2"> elements, at any depth
 * and never inside code, math or links. Give react-markdown a "cite-ref"
 * component to render them.
 */
export function remarkCitations(
  options: { isKnown?: (n: number) => boolean } = {},
) {
  const { isKnown } = options;
  const visit = (node: MdNode) => {
    if (!node.children || node.type === "link") return;
    node.children = node.children.flatMap((child): MdNode[] => {
      if (child.type === "text" && child.value !== undefined)
        return splitCitations(child.value, isKnown).map((seg) =>
          seg.type === "text"
            ? { type: "text", value: seg.value }
            : citeNode(seg.numbers),
        );
      const numbers = referenceNumbers(child)?.filter(isKnown ?? (() => true));
      if (numbers?.length) return [citeNode(numbers)];
      visit(child);
      return [child];
    });
  };
  // unified types trees as unknown shapes; this one is mdast.
  return (tree: unknown) => visit(tree as MdNode);
}
