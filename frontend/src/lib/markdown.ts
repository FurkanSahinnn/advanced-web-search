// Text-level preparation of report Markdown. Pure functions.
import { parseMarker, splitCitations } from "./citations";

/**
 * Rewrites the TeX delimiters models emit, \[ … \] and \( … \), to the dollar
 * form remark-math knows, and keeps prices ("$5 and $10") from becoming math.
 * Code is left alone, also while it is still being streamed.
 */
export function normalizeMath(src: string): string {
  return src
    .split(/(```[\s\S]*?```|```[\s\S]*$|`[^`\n]+`|`[^`\n]*$)/g)
    .map((seg) => {
      if (!seg || seg.startsWith("`")) return seg;
      return seg
        .replace(
          // "$10^{-8}$" is math although it starts with a digit.
          /(?<![\\$])\$(\d[^$\n]*?[\\^_{][^$\n]*?)\$(?!\d)|(?<![\\$])\$(?=\d)/g,
          (m, math) => (math === undefined ? "\\$" : m),
        )
        .replace(/\\\[([\s\S]+?)\\\]/g, (_, x: string) =>
          // "\[1\]" is an escaped citation, not an equation.
          parseMarker(x) ? `[${x.trim()}]` : `\n\n$$\n${x.trim()}\n$$\n\n`,
        )
        .replace(/\\\(([\s\S]+?)\\\)/g, (_, x: string) => `$${x.trim()}$`);
    })
    .join("");
}

export function hasMath(markdown: string): boolean {
  return /(?<!\\)\$/.test(markdown);
}

/**
 * Cuts Markdown into parts that can be parsed on their own: at headings and at
 * blank lines before a plain paragraph. A streaming report then only parses its
 * last part again.
 */
export function splitBlocks(markdown: string): string[] {
  const blocks: string[] = [];
  let current: string[] = [];
  let fence: string | null = null;
  let math = false;
  let afterBlank = false;

  const flush = () => {
    const text = current.join("\n").trimEnd();
    if (text.trim()) blocks.push(text);
    current = [];
  };

  for (const line of markdown.split("\n")) {
    const opening = /^\s{0,3}(`{3,}|~{3,})/.exec(line)?.[1];
    if (fence) {
      current.push(line);
      if (opening?.[0] === fence[0] && opening.length >= fence.length)
        fence = null;
      afterBlank = false;
      continue;
    }
    if (math) {
      current.push(line);
      if (line.includes("$$")) math = false;
      afterBlank = false;
      continue;
    }
    if (!line.trim()) {
      current.push(line);
      afterBlank = true;
      continue;
    }
    const isHeading = /^ {0,3}#{1,6}(\s|$)/.test(line);
    // An indented line or a list item may continue the list above it.
    const isOwnBlock = !/^(\s|[-*+]\s|\d+[.)]\s)/.test(line);
    if (isHeading || (afterBlank && isOwnBlock)) flush();
    current.push(line);
    if (opening) fence = opening;
    else if ((line.match(/\$\$/g)?.length ?? 0) % 2 === 1) math = true;
    afterBlank = false;
  }
  flush();
  return blocks;
}

export interface Heading {
  id: string;
  level: number;
  text: string;
}

/** The heading a block from `splitBlocks` starts with, as plain text. */
function headingOf(block: string): Omit<Heading, "id"> | null {
  const m = /^ {0,3}(#{1,6})\s+(.+?)(?:\s+#+)?\s*(?:\n|$)/.exec(block);
  if (!m) return null;
  const text = splitCitations(m[2])
    .map((seg) => (seg.type === "text" ? seg.value : ""))
    .join("")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/(\*\*|__|~~|`)/g, "")
    .replace(/(^|\s)[*_](\S[^*_]*\S|\S)[*_](?=\s|$|[.,;:!?])/g, "$1$2")
    .replace(/\s+/g, " ")
    .trim();
  return text ? { level: m[1].length, text } : null;
}

export interface Block {
  text: string;
  heading: Heading | null;
}

/** The blocks of a report, headings with ids that are unique in it. */
export function parseBlocks(markdown: string): Block[] {
  const used = new Map<string, number>();
  return splitBlocks(normalizeMath(markdown)).map((text) => {
    const found = headingOf(text);
    if (!found) return { text, heading: null };
    const slug =
      found.text
        .toLowerCase()
        .replace(/[^\p{L}\p{N}]+/gu, "-")
        .replace(/^-|-$/g, "") || "section";
    const n = (used.get(slug) ?? 0) + 1;
    used.set(slug, n);
    return {
      text,
      heading: { ...found, id: `report-${slug}${n > 1 ? `-${n}` : ""}` },
    };
  });
}

/** What a table of contents lists: the two highest levels below the title. */
export function tocOf(blocks: Block[]): Heading[] {
  const all = blocks.flatMap((b) => b.heading ?? []);
  const titled = all.filter((h) => h.level === 1).length === 1;
  const rest = titled ? all.filter((h) => h.level > 1) : all;
  const top = Math.min(...rest.map((h) => h.level));
  return rest.filter((h) => h.level <= top + 1);
}
