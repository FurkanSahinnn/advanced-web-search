import { expect, test as base, type Page } from "@playwright/test";

interface Logged {
  method: string;
  path: string;
  body: Record<string, unknown>;
}

/** Changes the mock backend and returns the requests it has received. */
const mock = async (page: Page, state: object = {}): Promise<Logged[]> => {
  const res = await page.request.post("/__state", { data: state });
  return ((await res.json()) as { log: Logged[] }).log;
};

const test = base.extend<{ problems: string[] }>({
  // Every test fails on anything the browser complains about.
  problems: [
    async ({ page }, use) => {
      const problems: string[] = [];
      page.on("console", (m) => {
        if (m.type() === "error") problems.push(m.text());
      });
      page.on("pageerror", (e) => problems.push(e.message));
      await mock(page, { reset: true });
      await use(problems);
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

const QUESTION = "Does coffee help you live longer?";
const CLAUDE = { kind: "cli", provider: "claude", model: null, effort: null };

async function ask(page: Page) {
  await page.getByLabel("Your research question").fill(QUESTION);
  await page.getByRole("button", { name: "Research", exact: true }).click();
}

test("first run: pick a CLI, research, hit the limit, resume, read the report", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Claude Code: Use it" }).click();
  await ask(page);

  await page.waitForURL("**/research/7");
  await expect(page.getByRole("heading", { name: QUESTION })).toBeVisible();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("tab", { name: "Report" }).click();
  // Written twice (before and after the limit), shown once.
  await expect(page.getByText("Large trials found")).toHaveCount(1);
  await expect(
    page.getByText(/Stomach and bowel complaints were/),
  ).toBeVisible();
  await expect(page.getByText(/^(Done|Completed)$/).first()).toBeVisible();

  // The finished run looks the same after a reload.
  await page.reload();
  await page.getByRole("tab", { name: "Report" }).click();
  await expect(page.getByText("Large trials found")).toHaveCount(1);

  const log = await mock(page);
  expect(log.find((l) => l.path === "/api/settings")?.body).toEqual({
    active_llm: CLAUDE,
  });
  expect(log.find((l) => l.path === "/api/projects")?.body).toMatchObject({
    query: QUESTION,
    depth: "quick",
  });
});

test("a plan is approved before the research goes on", async ({ page }) => {
  await mock(page, { pause: null, require_approval: true, active_llm: CLAUDE });
  await page.goto("/");
  await ask(page);
  await page.getByRole("button", { name: /Approve/ }).click();
  await page.getByRole("tab", { name: "Report" }).click();
  await expect(page.getByText("Large trials found")).toBeVisible();
});

test("settings are saved and survive a reload", async ({ page }) => {
  await page.goto("/settings/research");
  await page.getByText("Deep", { exact: true }).click();
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Saved", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("radio", { name: "Deep" })).toBeChecked();
  expect((await mock(page)).at(-1)?.body).toEqual({ depth: "deep" });
});

test("the language can be switched and is remembered", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Turkish" }).first().click();
  await expect(page.getByLabel("Araştırma sorunuz")).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "tr");
  await page.reload();
  await expect(page.getByLabel("Araştırma sorunuz")).toBeVisible();
});

test("scope and a second opinion travel with the research", async ({
  page,
}) => {
  await mock(page, { active_llm: CLAUDE, pause: null });
  await page.goto("/");
  await expect(page.getByText("About 12–20 model calls")).toBeVisible();
  await page.getByRole("button", { name: "Search scope" }).click();
  await page.getByText("Academic only", { exact: true }).click();
  await page.getByText("More options").click();
  await page.getByText("Get a second opinion").click();
  await page.getByLabel("Your research question").fill(QUESTION);
  // The click that starts the research also ends this entry.
  await page.getByLabel("Only these sites").fill("https://www.nih.gov/news");
  await page.getByRole("button", { name: "Research", exact: true }).click();

  await page.waitForURL("**/research/7");
  await expect(page.getByText("Only nih.gov")).toBeVisible();
  await page.getByRole("tab", { name: "Report" }).click();
  await expect(
    page.getByText("This report cites a retracted paper"),
  ).toBeVisible();
  await page.getByRole("button", { name: "Show the claims" }).click();
  const claims = page.getByRole("dialog").getByRole("listitem");
  await expect(claims.first()).toContainText(
    "GLP-1 drugs reduce hospital stays",
  );

  const sent = (await mock(page)).find((l) => l.path === "/api/projects");
  expect(sent?.body).toMatchObject({
    scope: { kinds: ["academic"], include_domains: ["nih.gov"] },
    // Not by the company whose model wrote the report.
    second_opinion: { enabled: true, model: "cli/codex/default" },
  });
});

test("another model can be asked about a finished report", async ({ page }) => {
  await mock(page, { active_llm: CLAUDE, finished: {}, pace: 400 });
  await page.goto("/research/7");
  await page.getByRole("tab", { name: "Report" }).click();
  await page.getByRole("button", { name: "Get a second opinion" }).click();
  await page.getByRole("button", { name: "Start the check" }).click();
  await expect(page.getByText("is checking the claims")).toBeVisible();
  // Opening the report again in the meantime does not make the run look unfinished.
  await page.reload();
  await page.getByRole("tab", { name: "Report" }).click();
  await expect(page.getByText("is checking the claims")).toBeVisible();
  await expect(page.getByText("Completed", { exact: true })).toBeVisible();
  await expect(
    page.getByText("The models disagree on 1 of 5 checked claims"),
  ).toBeVisible();
});

test("a backend without the newer endpoints hides their features", async ({
  page,
  problems,
}) => {
  await mock(page, { active_llm: CLAUDE, phase2: false, finished: {} });
  await page.goto("/");
  await expect(page.getByLabel("Your research question")).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expect(page.getByText("Search scope")).toHaveCount(0);
  await expect(page.getByText("Get a second opinion")).toHaveCount(0);
  await expect(page.getByText("model calls")).toHaveCount(0);
  await page.goto("/settings/sources");
  await expect(page.getByRole("link", { name: "Usage" })).toBeVisible();
  await expect(page.getByRole("link", { name: "MCP" })).toHaveCount(0);
  // The browser itself logs every 404.
  expect(problems.filter((p) => !p.includes("404"))).toEqual([]);
  problems.length = 0;
});
