// API client for Scanvas backend
const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

// Get stored auth token
export const getAuthToken = () => {
  if (typeof window !== "undefined") {
    return localStorage.getItem("scanvas-auth-token");
  }
  return null;
};

// Store auth token
export const setAuthToken = (token: string) => {
  if (typeof window !== "undefined") {
    localStorage.setItem("scanvas-auth-token", token);
  }
};

// Clear auth token
export const clearAuthToken = () => {
  if (typeof window !== "undefined") {
    localStorage.removeItem("scanvas-auth-token");
  }
};

export type StoredUser = {
  username: string;
  email?: string;
  role?: string;
  fullName?: string;
};

export const getStoredUser = (): StoredUser | null => {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem("scanvas-user");
    return raw ? (JSON.parse(raw) as StoredUser) : null;
  } catch {
    return null;
  }
};

export const setStoredUser = (user: StoredUser) => {
  if (typeof window !== "undefined") {
    localStorage.setItem("scanvas-user", JSON.stringify(user));
  }
};

export const clearStoredUser = () => {
  if (typeof window !== "undefined") {
    localStorage.removeItem("scanvas-user");
  }
};

// Forget the session on this device.
export const logout = () => {
  clearAuthToken();
  clearStoredUser();
};

// The token was rejected (expired, or signed with an old key): drop it and
// send the user to log in again. A 401 from /login itself is just a wrong
// password and is shown on the form instead.
function handleUnauthorized(endpoint: string, status: number) {
  if (status !== 401 || endpoint === "/login" || typeof window === "undefined") return;
  logout();
  if (window.location.pathname.startsWith("/app")) {
    window.location.assign("/login");
  }
}

type ValidationIssue = { type?: string; loc?: (string | number)[]; msg?: string; ctx?: Record<string, unknown> };

const FIELD_NAMES: Record<string, string> = {
  username: "Username",
  email: "Email",
  password: "Password",
  full_name: "Full name",
  target: "Target",
  interval_minutes: "Interval",
  scan_type: "Scan type",
};

// One readable sentence for a FastAPI validation issue. Never includes the
// value that was sent: for a password, that would print the password.
function describeIssue(issue: ValidationIssue): string {
  const key = String(issue.loc?.[issue.loc.length - 1] ?? "");
  const field = FIELD_NAMES[key] ?? (key ? key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : "Input");
  const ctx = issue.ctx ?? {};
  switch (issue.type) {
    case "string_too_short":
      return `${field} must be at least ${ctx.min_length} characters.`;
    case "string_too_long":
      return `${field} must be at most ${ctx.max_length} characters.`;
    case "string_pattern_mismatch":
      return `${field} contains characters that aren't allowed.`;
    case "missing":
      return `${field} is required.`;
    case "extra_forbidden":
      return `${field} can't be set here.`;
    default:
      return `${field}: ${issue.msg ?? "invalid value"}.`;
  }
}

// Turn an API error body into a message fit to show a user.
export function errorMessage(body: unknown, fallback = "Something went wrong. Please try again."): string {
  if (typeof body === "string" && body) return body;
  if (body && typeof body === "object") {
    const { detail, message } = body as { detail?: unknown; message?: unknown };
    if (typeof detail === "string" && detail) return detail;
    if (Array.isArray(detail) && detail.length) {
      return [...new Set(detail.map((issue) => describeIssue(issue as ValidationIssue)))].join(" ");
    }
    if (typeof message === "string" && message) return message;
  }
  return fallback;
}

// Generic fetch wrapper
async function apiCall(
  endpoint: string,
  options: RequestInit & { data?: any } = {}
) {
  const { data, ...fetchOptions } = options;
  const token = getAuthToken();

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((fetchOptions.headers as Record<string, string>) || {}),
  };

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...fetchOptions,
    headers,
    body: data ? JSON.stringify(data) : fetchOptions.body,
  });

  if (!response.ok) {
    handleUnauthorized(endpoint, response.status);
    const error = await response.json().catch(() => ({}));
    throw new Error(errorMessage(error));
  }

  return response.json();
}

async function rawFetch(endpoint: string, options: RequestInit = {}) {
  const token = getAuthToken();
  const headers: Record<string, string> = {
    ...((options.headers as Record<string, string>) || {}),
  };

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    handleUnauthorized(endpoint, response.status);
    const error = await response.json().catch(() => ({}));
    throw new Error(errorMessage(error));
  }

  return response;
}

// Auth API
export const authAPI = {
  register: (
    username: string,
    email: string,
    password: string,
    fullName?: string,
  ) =>
    apiCall("/register", {
      method: "POST",
      data: {
        username,
        email,
        password,
        full_name: fullName,
      },
    }),

  login: (username: string, password: string) => {
    const formData = new FormData();
    formData.append("username", username);
    formData.append("password", password);
    formData.append("grant_type", "password");

    return fetch(`${API_BASE_URL}/login`, {
      method: "POST",
      body: formData,
    }).then(async (res) => {
      if (!res.ok) {
        const error = await res.json().catch(() => ({}));
        throw new Error(errorMessage(error, "Login failed"));
      }
      return res.json();
    });
  },

  me: () => apiCall("/me"),
};

// Assets API
export const assetsAPI = {
  getAll: (status?: string, os?: string, vendor?: string, ip?: string) => {
    const params = new URLSearchParams();
    if (status) params.append("status", status);
    if (os) params.append("os", os);
    if (vendor) params.append("vendor", vendor);
    if (ip) params.append("ip", ip);
    
    const query = params.toString();
    return apiCall(`/assets${query ? "?" + query : ""}`);
  },

  search: (keyword: string) =>
    apiCall(`/assets/search/${encodeURIComponent(keyword)}`),

  getById: (id: string) =>
    apiCall(`/assets/${id}`),

  getPorts: (assetId: string) =>
    apiCall(`/assets/${assetId}/ports`),

  // Admin only. Also deletes the asset's ports and vulnerabilities.
  remove: (id: number | string) =>
    apiCall(`/assets/${id}`, { method: "DELETE" }),

  summary: () =>
    apiCall("/assets-summary"),

  networkSummary: () =>
    apiCall("/network-summary"),
};

// Dashboard analytics API
export const dashboardAPI = {
  summary: () => apiCall("/dashboard/summary"),
  vendors: () => apiCall("/dashboard/vendors"),
  operatingSystems: () => apiCall("/dashboard/operating-systems"),
  assetSeverityDistribution: () => apiCall("/dashboard/asset-severity-distribution"),
  priorityAssets: () => apiCall("/dashboard/priority-assets"),
  vulnerabilityTrends: () => apiCall("/dashboard/vulnerability-trends"),
  topVulnerabilities: () => apiCall("/dashboard/top-vulnerabilities"),
};

// AI exploit prediction API: the model's probability (0-1) that a CVE is
// exploited in the wild, trained on CISA's Known Exploited Vulnerabilities catalog.
export type PredictedVulnerability = {
  id: number;
  cve: string;
  severity: string | null;
  cvss: number | null;
  epss: number | null;
  epss_percentile: number | null;
  known_exploited: boolean;
  kev_date_added: string | null;
  cwe_id: string | null;
  product: string | null;
  version: string | null;
  description: string | null;
  asset_id: number | null;
  // null: outside the model's scope (published before 2016, no CVSS v3 vector,
  // or stored before vectors were recorded: rescan to fill them in)
  predicted_exploitation: number | null;
};

export type PredictedAsset = {
  asset_id: number;
  hostname: string | null;
  ip_address: string | null;
  highest_predicted_exploitation: number | null;
  most_likely_exploited_cve: string | null;
  vulnerability_count: number;
  known_exploited_count: number;
};

export type PredictionSummary = {
  vulnerabilities: number;
  vulnerabilities_predicted: number;
  vulnerabilities_not_predicted: number;
  known_exploited: number;
  expected_exploited: number;
  assets_with_vulnerabilities: number;
};

export const exploitPredictionAPI = {
  summary: (): Promise<PredictionSummary> => apiCall("/ai/exploit-prediction/summary"),
  vulnerabilities: (limit = 5000): Promise<PredictedVulnerability[]> =>
    apiCall(`/ai/exploit-prediction/vulnerabilities?limit=${limit}`),
  assets: (limit = 10): Promise<PredictedAsset[]> =>
    apiCall(`/ai/exploit-prediction/assets?limit=${limit}`),
  modelInfo: () => apiCall("/ai/exploit-prediction/model-info"),
};

// Scan API
export const SCAN_TYPES = ["quick", "standard", "aggressive", "stealth", "udp"] as const;

export const scanAPI = {
  start: (target: string, scanType: string = "standard") =>
    rawFetch(`/scan/${encodeURIComponent(target)}?scan_type=${encodeURIComponent(scanType)}`, {
      method: "POST",
    }),

  getHistory: () =>
    apiCall("/scan-history"),

  getStatus: (scanId: string) =>
    apiCall(`/scan-status/${scanId}`),
};

// Scheduled scans API
export const scheduledScansAPI = {
  create: (target: string, intervalMinutes: number, scanType: string = "standard") =>
    apiCall(
      `/scheduled-scans/?target=${encodeURIComponent(target)}&interval_minutes=${intervalMinutes}&scan_type=${encodeURIComponent(scanType)}`,
      { method: "POST" },
    ),

  list: () => apiCall("/scheduled-scans/"),

  remove: (id: number) => apiCall(`/scheduled-scans/${id}`, { method: "DELETE" }),
};

// Global search API (assets + vulnerabilities)
export type SearchAsset = {
  id: number;
  ip_address: string;
  hostname?: string | null;
  os?: string | null;
  vendor?: string | null;
  highest_severity?: string | null;
};

export type SearchVulnerability = {
  id: number;
  asset_id?: number | null;
  cve_id?: string | null;
  product?: string | null;
  version?: string | null;
  severity?: string | null;
  cvss_score?: number | null;
};

export type SearchResults = {
  assets: SearchAsset[];
  vulnerabilities: SearchVulnerability[];
};

export const searchAPI = {
  query: (q: string, limit = 5, signal?: AbortSignal): Promise<SearchResults> =>
    apiCall(`/search?q=${encodeURIComponent(q)}&limit=${limit}`, { signal }),
};

// Reports API
export const reportsAPI = {
  exportJSON: () =>
    rawFetch("/reports/json"),

  exportCSV: () =>
    rawFetch("/reports/csv"),

  exportPDF: () =>
    rawFetch("/reports/pdf"),

  exportVulnerabilitiesPDF: () =>
    rawFetch("/reports/vulnerabilities/pdf"),

  exportVulnerabilitiesCSV: () =>
    rawFetch("/reports/vulnerabilities/csv"),

  exportVulnerabilitiesJSON: () =>
    rawFetch("/reports/vulnerabilities/json"),
};

// Save a downloaded report as a file in the browser, using the server's
// suggested filename when it gives one.
export async function saveResponseAsFile(response: Response, fallbackName: string) {
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = downloadFilename(response, fallbackName);
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

// Filename the server suggested in Content-Disposition, if any.
export const downloadFilename = (response: Response, fallback: string) => {
  const header = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(header);
  return match?.[1] ?? fallback;
};

