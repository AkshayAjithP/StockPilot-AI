export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  retryAfterSeconds?: number;

  constructor(message: string, status: number, retryAfterSeconds?: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

function parseRetryAfter(headerValue: string | null): number | undefined {
  if (!headerValue) {
    return undefined;
  }
  const trimmed = headerValue.trim();
  if (/^\d+$/.test(trimmed)) {
    const seconds = Number.parseInt(trimmed, 10);
    return Number.isFinite(seconds) && seconds > 0 ? seconds : undefined;
  }
  const targetMs = Date.parse(trimmed);
  if (!Number.isNaN(targetMs)) {
    const seconds = Math.ceil((targetMs - Date.now()) / 1000);
    return seconds > 0 ? seconds : undefined;
  }
  return undefined;
}

let inMemoryCsrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  inMemoryCsrfToken = token;
}

export function getCsrfToken(): string | null {
  if (inMemoryCsrfToken) {
    return inMemoryCsrfToken;
  }
  const match = document.cookie.match(/(?:^|;\s*)stockpilot_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : null;
}

interface RequestOptions extends RequestInit {
  includeCsrf?: boolean;
  idempotencyKey?: string;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { includeCsrf = false, idempotencyKey, headers, ...rest } = options;

  const requestHeaders = new Headers(headers);
  if (rest.body && !requestHeaders.has("Content-Type")) {
    requestHeaders.set("Content-Type", "application/json");
  }
  if (includeCsrf) {
    const token = getCsrfToken();
    if (token) {
      requestHeaders.set("X-CSRF-Token", token);
    }
  }
  if (idempotencyKey && idempotencyKey.trim()) {
    requestHeaders.set("Idempotency-Key", idempotencyKey.trim());
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...rest,
      headers: requestHeaders,
      credentials: "include",
    });
  } catch {
    throw new ApiError("Unable to reach the server. Please verify the backend is running and try again.", 0);
  }

  if (!response.ok) {
    let message = "An unexpected error occurred. Please try again.";
    try {
      const data = (await response.json()) as { detail?: unknown };
      if (typeof data.detail === "string") {
        message = data.detail;
      } else if (Array.isArray(data.detail) && data.detail.length > 0) {
        const first = data.detail[0] as { msg?: string };
        if (first?.msg) {
          message = first.msg;
        }
      }
    } catch {
      if (response.status >= 500) {
        message = "The server encountered an error. Please try again shortly.";
      }
    }
    const retryAfterSeconds = parseRetryAfter(response.headers.get("Retry-After"));
    throw new ApiError(message, response.status, retryAfterSeconds);
  }

  return (await response.json()) as T;
}
