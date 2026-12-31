import { highlightPhrase, highlightTerms } from "@/lib/highlight";

const marked = (segments: { text: string; match: boolean }[]) =>
  segments.filter((segment) => segment.match).map((segment) => segment.text);

it("marks query words without changing the text", () => {
  const text = "Total (GBP) 10.00 total";
  const segments = highlightTerms(text, "total (GBP)");
  expect(marked(segments)).toEqual(["Total", "(GBP)", "total"]);
  expect(segments.map((segment) => segment.text).join("")).toBe(text);
});

it("finds evidence across line breaks and repeated spaces", () => {
  expect(marked(highlightPhrase("TOTAL\nDUE    10.00", "Total due 10.00"))).toEqual([
    "TOTAL\nDUE    10.00",
  ]);
  expect(marked(highlightPhrase("text", null))).toEqual([]);
});
