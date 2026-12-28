// Finds dictionary problems the type checker cannot see: keys nothing uses,
// keys that do not exist, translations whose {placeholders} differ, and text
// written straight into JSX. Run with `pnpm check:i18n`.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import ts from "typescript";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

// Names, units and formats that read the same in every language.
const SAME_EVERYWHERE = new Set(
  `Advanced Web Search GitHub Ollama OpenAI Anthropic Claude Code Codex OpenCode
   MCP API JSON BibTeX RIS CSV Markdown HTML PDF TR EN AI LLM SSE DOI ID GB ms`.split(
    /\s+/,
  ),
);
// Attributes whose value a person reads or hears.
const TEXT_ATTRS = new Set([
  "alt",
  "title",
  "label",
  "hint",
  "description",
  "placeholder",
  "aria-label",
  "aria-description",
  "aria-roledescription",
  "aria-valuetext",
]);
const KEY = /^[a-z][A-Za-z0-9]*(\.[\w-]+)+$/;

function filesIn(dir, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const file = path.join(dir, e.name);
    if (e.isDirectory()) filesIn(file, out);
    else if (/\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name))
      out.push(file);
  }
  return out;
}

const parse = (file, text) =>
  ts.createSourceFile(
    file,
    text,
    ts.ScriptTarget.Latest,
    true,
    file.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
  );

/** key -> {tr, en} of every `messages({tr, en})` module. */
export function readDictionary(sources) {
  const dict = new Map();
  for (const [file, text] of sources) {
    const visit = (n) => {
      if (
        ts.isPropertyAssignment(n) &&
        ["tr", "en"].includes(n.name.getText()) &&
        ts.isObjectLiteralExpression(n.initializer)
      ) {
        const lang = n.name.getText();
        for (const p of n.initializer.properties) {
          if (!ts.isPropertyAssignment(p) || !ts.isStringLiteralLike(p.name))
            continue;
          const entry = dict.get(p.name.text) ?? { file };
          entry[lang] = p.initializer.text ?? "";
          dict.set(p.name.text, entry);
        }
        return;
      }
      ts.forEachChild(n, visit);
    };
    visit(parse(file, text));
  }
  return dict;
}

const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** `a.${x}.b` as a pattern; null when too little of it is fixed to mean a key. */
function templatePattern(node) {
  if (!/^[a-z]\w*\.|^$/.test(node.head.text)) return null;
  const body = node.templateSpans
    .map((s) => `[\\w-]+${escape(s.literal.text)}`)
    .join("");
  if (!node.head.text) return null;
  return new RegExp(`^${escape(node.head.text)}${body}$`);
}

function isWords(text) {
  // Example values: URLs, paths, model names, key prefixes.
  if (/^\S*[/_\d]\S*$/.test(text.trim())) return false;
  const words = text.match(/\p{L}{2,}/gu) ?? [];
  return words.some((w) => !SAME_EVERYWHERE.has(w));
}

/** What one source file uses and what it hardcodes. */
export function scan(file, text) {
  const sf = parse(file, text);
  const found = { literals: new Set(), patterns: [], calls: [], hardcoded: [] };
  const lines = text.split("\n");
  const at = (n) => sf.getLineAndCharacterOfPosition(n.getStart(sf)).line;
  const ignored = (line) =>
    [lines[line], lines[line - 1]].some((l) => l?.includes("i18n-ignore"));
  const report = (n, value) => {
    const line = at(n);
    if (isWords(value) && !ignored(line))
      found.hardcoded.push({
        file,
        line: line + 1,
        text: value.trim().replace(/\s+/g, " ").slice(0, 80),
      });
  };
  // Strings an expression can evaluate to, e.g. both sides of `x ? "a" : "b"`.
  const results = (n, visit) => {
    if (ts.isParenthesizedExpression(n)) results(n.expression, visit);
    else if (ts.isConditionalExpression(n)) {
      results(n.whenTrue, visit);
      results(n.whenFalse, visit);
    } else if (
      ts.isBinaryExpression(n) &&
      /^(&&|\|\||\?\?|\+)$/.test(n.operatorToken.getText(sf))
    ) {
      if (n.operatorToken.getText(sf) !== "&&") results(n.left, visit);
      results(n.right, visit);
    } else if (ts.isStringLiteralLike(n)) visit(n, n.text);
    else if (ts.isTemplateExpression(n))
      visit(
        n,
        [n.head.text, ...n.templateSpans.map((s) => s.literal.text)].join(" "),
        templatePattern(n),
      );
  };
  const visit = (n) => {
    if (ts.isStringLiteralLike(n)) found.literals.add(n.text);
    if (ts.isTemplateExpression(n)) {
      const p = templatePattern(n);
      if (p) found.patterns.push(p);
    }
    if (
      ts.isCallExpression(n) &&
      n.expression.getText(sf) === "t" &&
      n.arguments[0]
    )
      results(n.arguments[0], (node, value, pattern) =>
        found.calls.push({ file, line: at(node) + 1, key: value, pattern }),
      );
    if (ts.isJsxText(n)) report(n, n.text);
    if (ts.isJsxExpression(n) && n.expression && !ts.isJsxAttribute(n.parent))
      results(n.expression, report);
    if (ts.isJsxAttribute(n) && TEXT_ATTRS.has(n.name.getText(sf))) {
      const v = n.initializer;
      if (v && ts.isStringLiteral(v)) report(v, v.text);
      else if (v && ts.isJsxExpression(v) && v.expression)
        results(v.expression, report);
    }
    ts.forEachChild(n, visit);
  };
  visit(sf);
  return found;
}

const params = (text) =>
  [...new Set((text ?? "").match(/\{\w+\}/g) ?? [])].sort().join(" ");

/** All problems, as lines ready to print. */
export function check(dictSources, codeSources) {
  const dict = readDictionary(dictSources);
  const scans = codeSources.map(([file, text]) => scan(file, text));
  const literals = new Set(scans.flatMap((s) => [...s.literals]));
  const patterns = scans.flatMap((s) => s.patterns);
  const problems = [];

  for (const [key, { file, tr, en }] of dict) {
    if (tr === undefined || en === undefined)
      problems.push(`${file}: "${key}" is missing in ${tr === undefined ? "tr" : "en"}`);
    else if (params(tr) !== params(en))
      problems.push(`${file}: "${key}" has different {placeholders} in tr and en`);
    if (!literals.has(key) && !patterns.some((p) => p.test(key)))
      problems.push(`${file}: "${key}" is not used`);
  }
  for (const { calls, hardcoded } of scans) {
    for (const { file, line, key, pattern } of calls) {
      const known = pattern
        ? [...dict.keys()].some((k) => pattern.test(k))
        : dict.has(key);
      if (!known && (pattern || KEY.test(key)))
        problems.push(`${file}:${line}: no such key: ${pattern ?? `"${key}"`}`);
    }
    for (const { file, line, text } of hardcoded)
      problems.push(`${file}:${line}: text outside the dictionary: "${text}"`);
  }
  return problems;
}

function main() {
  const src = path.join(ROOT, "src");
  const read = (f) => [path.relative(ROOT, f), fs.readFileSync(f, "utf8")];
  const isDict = (f) => f.includes(`${path.sep}lib${path.sep}i18n${path.sep}`);
  const files = filesIn(src);
  const problems = check(
    files.filter(isDict).map(read),
    files.filter((f) => !isDict(f) || f.endsWith("index.ts")).map(read),
  );
  for (const p of problems) console.log(p);
  console.log(
    problems.length ? `\n${problems.length} i18n problems` : "i18n: no problems",
  );
  process.exitCode = problems.length ? 1 : 0;
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) main();
