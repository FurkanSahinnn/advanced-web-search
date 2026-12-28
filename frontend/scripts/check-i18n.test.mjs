import { expect, it } from "vitest";
import { backendKeys, check, scan } from "./check-i18n.mjs";

const dict = (tr, en = tr) => [
  ["dict.ts", `messages({ tr: ${JSON.stringify(tr)}, en: ${JSON.stringify(en)} })`],
];

it("finds missing, unused and mismatched keys", () => {
  const code = [
    [
      "a.tsx",
      `t("a.used"); t(x ? "a.used" : "a.gone"); t(\`b.\${x}.hint\`); t(\`c.\${x}\`); const k = { labelKey: "a.indirect" };`,
    ],
  ];
  const problems = check(
    dict(
      { "a.used": "Bir {n}", "a.indirect": "x", "b.one.hint": "x", "a.idle": "x" },
      { "a.used": "One", "a.indirect": "x", "b.one.hint": "x", "a.idle": "x" },
    ),
    code,
  );
  expect(problems).toEqual([
    'dict.ts: "a.used" has different {placeholders} in tr and en',
    'dict.ts: "a.idle" is not used',
    'a.tsx:1: no such key: "a.gone"',
    "a.tsx:1: no such key: /^c\\.[\\w-]+$/",
  ]);
});

it("finds text written into JSX, but not names, examples and symbols", () => {
  const { hardcoded } = scan(
    "a.tsx",
    `const a = <p title="Close it">Hello {name} · {ok ? "Saved" : t("x.y")}</p>;
     const b = <p className="flex" title={t("x.y")}>GitHub · 12 % → {t("x.y")}</p>;
     const c = <input placeholder="http://localhost:1/v1" />;
     // i18n-ignore: a quote
     const d = <p>Lorem ipsum</p>;`,
  );
  expect(hardcoded.map((h) => h.text)).toEqual(["Close it", "Hello", "Saved"]);
});

it("asks for a text for every step and error kind of the backend", () => {
  const keys = backendKeys([
    ["n.py", 'emit("node_started", run_id,\n     node="gap_analyzer", message="x")\nwarn("budget", "...")'],
    ["e.py", 'ErrorKind = Literal[\n    "auth", "server",\n]\n'],
  ]);
  expect([...keys.keys()]).toEqual([
    "node.gap_analyzer",
    "event.start.gap_analyzer",
    "llmError.budget",
    "llmError.auth",
    "llmError.server",
  ]);
  expect(check(dict({}), [], new Map([["node.x", "n.py"]]))).toEqual([
    'n.py: no text for "node.x"',
  ]);
});
