const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/+$/, "");

let memoryCsrfToken = "";

export function setCsrfToken(token?: string) {
  if (token) {
    memoryCsrfToken = token;
  }
}

function readCsrfCookie(): string {
  if (typeof document === "undefined") return memoryCsrfToken;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith("intellideploy_csrf="));
  if (match) {
    return decodeURIComponent(match.split("=").slice(1).join("="));
  }
  return memoryCsrfToken;
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = readCsrfCookie();
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      headers,
      credentials: "include",
      cache: "no-store",
    });
  } catch {
    throw new Error(`Cannot reach the IntelliDeploy API at ${API_URL || "this site's /api endpoint"}.`);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }

  if (!response.ok) {
    const detail =
      parsed && typeof parsed === "object" && "detail" in parsed
        ? String((parsed as { detail: unknown }).detail)
        : `Request failed (${response.status})`;
    throw new Error(detail);
  }

  if (parsed === null) {
    throw new Error("The IntelliDeploy API returned an unexpected response.");
  }

  return parsed as T;
}

export function getApiBaseUrl(): string {
  return API_URL;
}
