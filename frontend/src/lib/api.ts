import type {
  ApprovalDecision,
  AskAnswer,
  CliId,
  CliProviderStatus,
  CliProviderUpdate,
  CliTestRequest,
  CreateProjectResponse,
  CreateRepoSearchResponse,
  EstimateQuery,
  ExportFormat,
  HealthResponse,
  McpInfo,
  ProjectCreate,
  ProjectDetail,
  ProbeResult,
  ProjectOut,
  RepoCollectionOut,
  RepoFilters,
  RepoSearchCreate,
  RepoSearchDetail,
  RepoSearchOut,
  ReportOut,
  ResumeRequest,
  RunOut,
  SetKeyResult,
  SettingsOut,
  SettingsUpdate,
  SourceOut,
  TestLLMResult,
  UsageEstimate,
  VaultResult,
  VersionCheck,
  VersionInfo,
} from "./types";

// Same origin in production; Vite proxies "/api" to the backend in dev.
const BASE = "";

class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

interface ValidationIssue {
  loc?: (string | number)[];
  msg?: string;
}

/**
 * Readable text for an error body. FastAPI sends `detail` as a string for
 * HTTPException but as a list of issues for a 422.
 */
export function formatErrorBody(body: unknown): string | null {
  if (typeof body === "string") return body.trim() || null;
  if (Array.isArray(body)) {
    const lines = (body as (ValidationIssue | string)[])
      .map((issue) => {
        if (typeof issue === "string") return issue;
        // The first segment only says where the value travelled ("body").
        const field = (issue?.loc ?? []).slice(1).join(".");
        const msg = (issue?.msg ?? "").replace(/^Value error, /, "");
        return field && msg ? `${field}: ${msg}` : msg || field;
      })
      .filter(Boolean);
    return lines.length > 0 ? lines.join("; ") : null;
  }
  if (body && typeof body === "object") {
    const { detail, message, error } = body as Record<string, unknown>;
    return formatErrorBody(detail ?? message ?? error);
  }
  return null;
}

async function errorFrom(res: Response): Promise<ApiError> {
  let message: string | null = null;
  try {
    message = formatErrorBody(await res.json());
  } catch {
    /* non-JSON error body */
  }
  return new ApiError(
    res.status,
    message ?? (`${res.status} ${res.statusText}`).trim(),
  );
}

async function request<T>(
  path: string,
  init?: RequestInit & { json?: unknown },
): Promise<T> {
  const { json, headers, ...rest } = init ?? {};
  const opts: RequestInit = {
    ...rest,
    headers: {
      Accept: "application/json",
      ...(json !== undefined ? { "Content-Type": "application/json" } : {}),
      ...(headers ?? {}),
    },
  };
  if (json !== undefined) opts.body = JSON.stringify(json);

  const res = await fetch(`${BASE}${path}`, opts);
  if (!res.ok) throw await errorFrom(res);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),

  getSettings: () => request<SettingsOut>("/api/settings"),
  patchSettings: (body: SettingsUpdate) =>
    request<SettingsOut>("/api/settings", { method: "PATCH", json: body }),
  testLlm: (opts?: { role?: string; model?: string }) =>
    request<TestLLMResult>("/api/settings/test-llm", {
      method: "POST",
      json: opts ?? {},
    }),

  // --- Encrypted API-key vault + provider key management ---
  vaultSetup: (master_password: string) =>
    request<VaultResult>("/api/settings/vault/setup", {
      method: "POST",
      json: { master_password },
    }),
  vaultUnlock: (master_password: string) =>
    request<VaultResult>("/api/settings/vault/unlock", {
      method: "POST",
      json: { master_password },
    }),
  vaultLock: () =>
    request<{ ok: boolean }>("/api/settings/vault/lock", { method: "POST" }),
  vaultChangePassword: (old_password: string, new_password: string) =>
    request<VaultResult>("/api/settings/vault/change-password", {
      method: "POST",
      json: { old_password, new_password },
    }),
  vaultReset: () =>
    request<{ ok: boolean }>("/api/settings/vault/reset", {
      method: "POST",
      json: { confirm: true },
    }),

  setProviderKey: (provider: string, key: string, verify = true) =>
    request<SetKeyResult>("/api/settings/provider-key", {
      method: "PUT",
      json: { provider, key, verify },
    }),
  deleteProviderKey: (provider: string) =>
    request<VaultResult>(
      `/api/settings/provider-key/${encodeURIComponent(provider)}`,
      { method: "DELETE" },
    ),
  validateKey: (provider: string, key: string) =>
    request<ProbeResult>("/api/settings/validate-key", {
      method: "POST",
      json: { provider, key },
    }),
  testEndpoint: (base_url: string, model: string, api_key?: string) =>
    request<ProbeResult>("/api/settings/test-endpoint", {
      method: "POST",
      json: { base_url, model, ...(api_key ? { api_key } : {}) },
    }),

  // --- Agent CLIs on the machine that runs the server ---
  getCliProviders: () =>
    request<CliProviderStatus[]>("/api/settings/cli-providers"),
  refreshCliProvider: (id: CliId) =>
    request<CliProviderStatus>(`/api/settings/cli-providers/${id}/refresh`, {
      method: "POST",
    }),
  patchCliProvider: (id: CliId, body: CliProviderUpdate) =>
    request<CliProviderStatus>(`/api/settings/cli-providers/${id}`, {
      method: "PATCH",
      json: body,
    }),
  testCliProvider: (id: CliId, body: CliTestRequest) =>
    request<ProbeResult>(`/api/settings/cli-providers/${id}/test`, {
      method: "POST",
      json: body,
    }),

  listProjects: () => request<ProjectOut[]>("/api/projects"),
  createProject: (query: string, opts?: Omit<ProjectCreate, "query">) =>
    request<CreateProjectResponse>("/api/projects", {
      method: "POST",
      json: { query, ...(opts ?? {}) } satisfies ProjectCreate,
    }),
  getProject: (id: number | string) =>
    request<ProjectDetail>(`/api/projects/${id}`),
  deleteProject: (id: number | string) =>
    request<{ ok: boolean }>(`/api/projects/${id}`, { method: "DELETE" }),

  getRun: (runId: number | string) => request<RunOut>(`/api/runs/${runId}`),
  getSources: (runId: number | string, keptOnly = false) =>
    request<SourceOut[]>(
      `/api/runs/${runId}/sources?kept_only=${keptOnly ? "true" : "false"}`,
    ),
  getReport: (runId: number | string) =>
    request<ReportOut | null>(`/api/runs/${runId}/report`),
  getReports: (runId: number | string) =>
    request<ReportOut[]>(`/api/runs/${runId}/reports`),
  approve: (runId: number | string, decision: ApprovalDecision) =>
    request<{ ok: boolean }>(`/api/runs/${runId}/approve`, {
      method: "POST",
      json: decision,
    }),
  resume: (runId: number | string, body: ResumeRequest = {}) =>
    request<RunOut>(`/api/runs/${runId}/resume`, {
      method: "POST",
      json: body,
    }),
  cancel: (runId: number | string) =>
    request<{ ok: boolean }>(`/api/runs/${runId}/cancel`, { method: "POST" }),

  /** Lets another model judge the claims of a finished run again. */
  secondOpinion: (runId: number, model: string) =>
    request<{ status: string }>(`/api/runs/${runId}/second-opinion`, {
      method: "POST",
      json: { model },
    }),

  // --- Missing (404) on an older backend ---
  estimate: ({ depth, languages, secondOpinion, runId }: EstimateQuery) => {
    const p = new URLSearchParams({
      depth,
      languages: String(languages),
      second_opinion: String(secondOpinion),
    });
    if (runId !== undefined) p.set("run_id", String(runId));
    return request<UsageEstimate>(`/api/estimate?${p}`);
  },
  mcp: () => request<McpInfo>("/api/settings/mcp"),
  version: () => request<VersionInfo>("/api/version"),
  checkVersion: () =>
    request<VersionCheck>("/api/version/check", { method: "POST" }),

  // Ask-the-Report: a grounded follow-up answered only from this run's sources.
  askReport: (runId: number | string, question: string, language?: string) =>
    request<AskAnswer>(`/api/runs/${runId}/ask`, {
      method: "POST",
      json: { question, ...(language ? { language } : {}) },
    }),

  // Download URL for a run's export (Markdown/BibTeX/RIS/CSL-JSON/HTML).
  // `lang` selects which language's report to export (doc formats only;
  // reference formats are language-independent and ignore it).
  exportUrl: (
    runId: number,
    format: ExportFormat,
    keptOnly = true,
    lang?: string,
  ): string =>
    `${BASE}/api/runs/${runId}/export?format=${format}&kept_only=${keptOnly ? "true" : "false"}${
      lang ? `&lang=${encodeURIComponent(lang)}` : ""
    }`,

  // Fetch a single source's citation (BibTeX/RIS) as plain text.
  citeSource: async (
    sourceId: number,
    format: "bibtex" | "ris",
  ): Promise<string> => {
    const res = await fetch(
      `${BASE}/api/sources/${sourceId}/cite?format=${format}`,
      { headers: { Accept: "text/plain" } },
    );
    if (!res.ok) throw await errorFrom(res);
    return res.text();
  },

  // --- GitHub repo discovery ---
  createRepoSearch: (body: RepoSearchCreate) =>
    request<CreateRepoSearchResponse>("/api/repo/searches", {
      method: "POST",
      json: body,
    }),
  getTrending: (opts?: {
    language?: string;
    min_stars?: number;
    ui_language?: string;
  }) => {
    const p = new URLSearchParams();
    if (opts?.language) p.set("language", opts.language);
    if (opts?.min_stars != null) p.set("min_stars", String(opts.min_stars));
    if (opts?.ui_language) p.set("ui_language", opts.ui_language);
    const qs = p.toString();
    return request<CreateRepoSearchResponse>(
      `/api/repo/trending${qs ? `?${qs}` : ""}`,
      { method: "POST" },
    );
  },
  listRepoSearches: () => request<RepoSearchOut[]>("/api/repo/searches"),
  getRepoSearch: (id: number | string) =>
    request<RepoSearchDetail>(`/api/repo/searches/${id}`),
  deleteRepoSearch: (id: number | string) =>
    request<{ ok: boolean }>(`/api/repo/searches/${id}`, { method: "DELETE" }),
  /** Run a failed search again, optionally with another model backend. */
  resumeRepoSearch: (id: number | string, body: ResumeRequest = {}) =>
    request<RepoSearchOut>(`/api/repo/searches/${id}/resume`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  cancelRepoSearch: (id: number | string) =>
    request<{ ok: boolean }>(`/api/repo/searches/${id}/cancel`, {
      method: "POST",
    }),
  askRepo: (
    id: number | string,
    question: string,
    opts?: { full_name?: string; language?: string },
  ) =>
    request<AskAnswer>(`/api/repo/searches/${id}/ask`, {
      method: "POST",
      json: { question, ...(opts ?? {}) },
    }),
  getRepoAsks: (id: number | string, fullName?: string) =>
    request<AskAnswer[]>(
      `/api/repo/searches/${id}/asks${
        fullName ? `?full_name=${encodeURIComponent(fullName)}` : ""
      }`,
    ),

  // Collections
  listRepoCollections: () =>
    request<RepoCollectionOut[]>("/api/repo/collections"),
  createRepoCollection: (name: string) =>
    request<{ collection: RepoCollectionOut }>("/api/repo/collections", {
      method: "POST",
      json: { name },
    }),
  getRepoCollection: (id: number | string) =>
    request<RepoCollectionOut>(`/api/repo/collections/${id}`),
  deleteRepoCollection: (id: number | string) =>
    request<{ ok: boolean }>(`/api/repo/collections/${id}`, {
      method: "DELETE",
    }),
  addRepoCollectionItem: (
    id: number | string,
    item: { full_name: string; url?: string; note?: string },
  ) =>
    request<{ collection: RepoCollectionOut }>(
      `/api/repo/collections/${id}/items`,
      { method: "POST", json: item },
    ),
  deleteRepoCollectionItem: (id: number | string, itemId: number | string) =>
    request<{ ok: boolean }>(`/api/repo/collections/${id}/items/${itemId}`, {
      method: "DELETE",
    }),
};

export { ApiError };

export function streamUrl(runId: number | string): string {
  return `${BASE}/api/runs/${runId}/stream`;
}

export function repoStreamUrl(searchId: number | string): string {
  return `${BASE}/api/repo/searches/${searchId}/stream`;
}

export function repoExportUrl(
  searchId: number | string,
  format: "markdown" | "csv" = "markdown",
): string {
  return `${BASE}/api/repo/searches/${searchId}/export?format=${format}`;
}

export function repoCollectionExportUrl(
  collectionId: number | string,
  format: "markdown" | "csv" = "markdown",
): string {
  return `${BASE}/api/repo/collections/${collectionId}/export?format=${format}`;
}

/** Reusable filter helper used to strip empty repo-filter fields before POST. */
export function cleanRepoFilters(filters: RepoFilters): RepoFilters {
  const out: RepoFilters = {};
  if (filters.language?.trim()) out.language = filters.language.trim();
  if (filters.min_stars != null && filters.min_stars > 0)
    out.min_stars = filters.min_stars;
  if (filters.license?.trim()) out.license = filters.license.trim();
  if (filters.pushed_after?.trim()) out.pushed_after = filters.pushed_after;
  if (filters.topics?.length) out.topics = filters.topics;
  if (filters.hide_forks != null) out.hide_forks = filters.hide_forks;
  if (filters.hide_archived != null) out.hide_archived = filters.hide_archived;
  return out;
}
