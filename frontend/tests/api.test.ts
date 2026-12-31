import { errorMessage, queryString } from "@/lib/api";

it("reads the detail of an error in both forms the API uses", () => {
  expect(errorMessage(409, { detail: "Still processing." })).toBe("Still processing.");
  const invalid = { detail: [{ loc: ["body", "currency"], msg: "Bad pattern" }] };
  expect(errorMessage(422, invalid)).toBe("currency: Bad pattern");
  expect(errorMessage(502, undefined)).toContain("502");
});

it("leaves empty filters out of the query and escapes the rest", () => {
  expect(queryString({ q: "a&b", status: "", offset: 0, limit: undefined })).toBe(
    "?q=a%26b&offset=0",
  );
  expect(queryString({ q: null })).toBe("");
});
