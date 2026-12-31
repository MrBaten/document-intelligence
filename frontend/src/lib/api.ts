export const API_BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

interface ValidationDetail {
  loc?: (string | number)[];
  msg?: string;
}

/** Turns the `detail` of an error response into one readable message. */
export function errorMessage(status: number, body: unknown): string {
  const detail =
    body !== null && typeof body === "object" && "detail" in body ? body.detail : undefined;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return (detail as ValidationDetail[])
      .map(({ loc = [], msg = "Invalid value" }) => {
        const field = loc.filter((part) => !["body", "query", "path"].includes(String(part)));
        return field.length > 0 ? `${field.join(".")}: ${msg}` : msg;
      })
      .join("; ");
  }
  if (status === 0) return "No connection to the server. Check the network and try again.";
  if (status === 404) return "Not found. It may have been deleted.";
  if (status === 413) return "The upload is too large.";
  if (status === 429) return "Too many requests. Try again shortly.";
  return `The server could not complete the request (${status}).`;
}

export function parseJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  let text: string;
  try {
    response = await fetch(API_BASE + path, init);
    text = await response.text();
  } catch (error) {
    if (init.signal?.aborted) throw error;
    throw new ApiError(0, errorMessage(0, undefined));
  }
  const body = parseJson(text);
  if (!response.ok) throw new ApiError(response.status, errorMessage(response.status, body));
  return body as T;
}

export function sendJson<T>(method: "POST" | "PATCH", path: string, body: unknown): Promise<T> {
  return api<T>(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

type QueryValue = string | number | boolean | null | undefined;

/** Builds `?a=b`, leaving out empty values. */
export function queryString(values: Record<string, QueryValue>): string {
  const params = new URLSearchParams();
  for (const [name, value] of Object.entries(values)) {
    if (value !== null && value !== undefined && value !== "") params.set(name, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}
