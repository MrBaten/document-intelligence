import { type Draft, buildPatch, draftErrors, emptyLine, rebaseDraft, toDraft } from "@/lib/draft";
import { makeInvoice } from "./helpers";

const base = makeInvoice();

function edited(fields: Partial<Draft["fields"]>): Draft {
  const draft = toDraft(base);
  return { ...draft, fields: { ...draft.fields, ...fields } };
}

describe("buildPatch", () => {
  it("is empty for an untouched invoice, although amounts are shown formatted", () => {
    expect(toDraft(base).fields.total).toBe("1,440.50");
    expect(buildPatch(base, toDraft(base))).toBeNull();
  });

  it("ignores edits that mean the same value", () => {
    expect(buildPatch(base, edited({ total: "1440.500", supplier_name: " Hartwell Paper " }))).toBeNull();
  });

  it("sends only changed fields, with the version", () => {
    expect(buildPatch(base, edited({ total: "1,441", currency: "eur" }))).toEqual({
      version: 3,
      total: "1441",
      currency: "EUR",
    });
  });

  it("sends null for a cleared field", () => {
    expect(buildPatch(base, edited({ invoice_date: "", tax: " " }))).toEqual({
      version: 3,
      invoice_date: null,
      tax: null,
    });
  });

  it("sends every line when one changes and leaves blank lines out", () => {
    const draft = toDraft(base);
    draft.lines[1]!.amount = "210";
    draft.lines.push(emptyLine());
    expect(buildPatch(base, draft)).toEqual({
      version: 3,
      line_items: [base.line_items[0], { ...base.line_items[1], amount: "210" }],
    });
  });

  it("does not count an added blank line as a change", () => {
    const draft = toDraft(base);
    draft.lines.push(emptyLine());
    expect(buildPatch(base, draft)).toBeNull();
  });

  it("sends an empty list when all lines are removed", () => {
    expect(buildPatch(base, { ...toDraft(base), lines: [] })).toEqual({ version: 3, line_items: [] });
  });

  it("sends a confirmed field although its value is unchanged", () => {
    expect(buildPatch(base, { ...toDraft(base), confirmed: ["supplier_name"] })).toEqual({
      version: 3,
      supplier_name: "Hartwell Paper",
    });
  });
});

describe("draftErrors", () => {
  it("reports values the API would refuse", () => {
    const draft = edited({ total: "1.440,50", currency: "£", invoice_number: "9".repeat(129) });
    draft.lines[0]!.quantity = "ten";
    expect(Object.keys(draftErrors(draft)).sort()).toEqual(
      ["currency", "invoice_number", "total", `${draft.lines[0]!.key}.quantity`].sort(),
    );
  });

  it("accepts empty fields", () => {
    expect(draftErrors(edited({ total: "", currency: "" }))).toEqual({});
  });
});

describe("rebaseDraft", () => {
  it("keeps the user's edits and takes everything else from the latest version", () => {
    const latest = makeInvoice({ version: 4, customer_name: "Northgate Group", tax: "250" });
    const { draft, conflicts } = rebaseDraft(base, edited({ total: "1450" }), latest);
    expect(conflicts).toEqual([]);
    expect(buildPatch(latest, draft)).toEqual({ version: 4, total: "1450" });
    expect(draft.fields.customer_name).toBe("Northgate Group");
  });

  it("reports a field that both people changed and keeps the user's value", () => {
    const latest = makeInvoice({ version: 4, total: "1500" });
    const { draft, conflicts } = rebaseDraft(base, edited({ total: "1450" }), latest);
    expect(draft.fields.total).toBe("1450");
    expect(conflicts).toEqual([{ field: "total", latest: "1500" }]);
  });

  it("reports no conflict when both people made the same change", () => {
    const latest = makeInvoice({ version: 4, total: "1450" });
    const { draft, conflicts } = rebaseDraft(base, edited({ total: "1,450.00" }), latest);
    expect(conflicts).toEqual([]);
    expect(buildPatch(latest, draft)).toBeNull();
  });

  it("treats line items as one value", () => {
    const draft = toDraft(base);
    draft.lines.pop();
    const latest = makeInvoice({ version: 4, line_items: [] });
    const rebased = rebaseDraft(base, draft, latest);
    expect(rebased.draft.lines).toHaveLength(1);
    expect(rebased.conflicts).toEqual([{ field: "line_items", latest: "0 lines" }]);
  });

  it("drops a confirmation when the confirmed value has changed since", () => {
    const draft: Draft = { ...toDraft(base), confirmed: ["supplier_name", "currency"] };
    const latest = makeInvoice({ version: 4, supplier_name: "Someone Else Ltd" });
    expect(rebaseDraft(base, draft, latest).draft.confirmed).toEqual(["currency"]);
  });
});
