import { vi } from "vitest";
import { ApiError } from "@/lib/api";
import { redirectIfSignedOut, safeReturnPath } from "@/lib/session";

it.each([
  ["/invoices/1?page=2", "/invoices/1?page=2"],
  ["//evil.example", "/dashboard"],
  ["/\\evil.example", "/dashboard"],
  ["/\t/evil.example", "/dashboard"],
  ["https://evil.example", "/dashboard"],
  ["/login?next=/login", "/dashboard"],
  [null, "/dashboard"],
])("returns from %s to %s", (next, expected) => {
  expect(safeReturnPath(next)).toBe(expected);
});

it("redirects on 401 only, and keeps the query string", () => {
  window.history.replaceState(null, "", "/search?q=a%26b");
  const replace = vi.fn();
  redirectIfSignedOut(new ApiError(403, "No."), replace);
  redirectIfSignedOut(new Error("offline"), replace);
  expect(replace).not.toHaveBeenCalled();
  redirectIfSignedOut(new ApiError(401, "Sign in."), replace);
  expect(replace).toHaveBeenCalledWith(`/login?next=${encodeURIComponent("/search?q=a%26b")}`);
});

it("stays on the login page after a wrong password", () => {
  window.history.replaceState(null, "", "/login");
  const replace = vi.fn();
  redirectIfSignedOut(new ApiError(401, "Wrong."), replace);
  expect(replace).not.toHaveBeenCalled();
});
