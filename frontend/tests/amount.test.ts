import { canonicalAmount, formatAmount, formatQuantity, subtractAmounts, sumAmounts } from "@/lib/amount";

describe("formatAmount", () => {
  it.each([
    ["1240.5", "1,240.50"],
    ["0", "0.00"],
    ["-1000000", "-1,000,000.00"],
    ["12.3456", "12.3456"],
    ["99999999999999.9999", "99,999,999,999,999.9999"],
  ])("formats %s without rounding", (value, expected) => {
    expect(formatAmount(value)).toBe(expected);
  });

  it("uses the number of decimals of the currency", () => {
    expect(formatAmount("4737", "JPY")).toBe("4,737");
    expect(formatAmount("4737.5", "JPY")).toBe("4,737.5");
    expect(formatAmount("1.5", "KWD")).toBe("1.500");
    expect(formatAmount("1.5", "ZZZ")).toBe("1.50");
    expect(formatAmount("1.5", "£")).toBe("1.50");
  });

  it("shows text that is not an amount as it is", () => {
    expect(formatAmount("n/a")).toBe("n/a");
  });
});

describe("canonicalAmount", () => {
  it.each([
    ["1,240.50", "1240.5"],
    [" 007.10 ", "7.1"],
    ["−5", "-5"],
    ["-0.00", "0"],
  ])("reads %s", (text, expected) => {
    expect(canonicalAmount(text)).toBe(expected);
  });

  it.each(["1.240,50", "12,40", "1e5", "£10", "", "1.23456", "123456789012345"])(
    "refuses %s instead of guessing",
    (text) => {
      expect(canonicalAmount(text)).toBeNull();
    },
  );
});

it("does not pad quantities", () => {
  expect(formatQuantity("1250")).toBe("1,250");
  expect(formatQuantity("2.50")).toBe("2.5");
});

it("adds and subtracts beyond the precision of a float", () => {
  expect(sumAmounts(["0.1", "0.2"])).toBe("0.3");
  expect(sumAmounts(["99999999999999.9999", "-0.9999"])).toBe("99999999999999");
  expect(sumAmounts(["1", "abc"])).toBeNull();
  expect(subtractAmounts("10.05", "12")).toBe("-1.95");
});
