import { ApiError } from "./api";

/** Only paths inside this site are accepted, so a crafted link cannot send the user elsewhere. */
export function safeReturnPath(next: string | null): string {
  if (!next || !/^\/(?![/\\])/.test(next) || /[\t\r\n]/.test(next)) return "/documents";
  return next.startsWith("/login") ? "/documents" : next;
}

export function loginPath(current: string): string {
  return `/login?next=${encodeURIComponent(current)}`;
}

/** Sends the user to the login page when the session has ended. */
export function redirectIfSignedOut(error: unknown, replace: (path: string) => void): void {
  if (!(error instanceof ApiError) || error.status !== 401) return;
  const { pathname, search } = window.location;
  if (pathname !== "/login") replace(loginPath(pathname + search));
}
