const PLAIN = /^-?\d+(\.\d+)?$/;
const GROUPED = /^-?\d{1,3}(,\d{3})+(\.\d+)?$/;
const SCALE = 4;
const MAX_WHOLE_DIGITS = 14;

/**
 * Shortest plain form of an amount: no grouping, no padding zeros.
 * Returns null when the text is not an amount the API can store.
 */
export function canonicalAmount(input: string): string | null {
  const text = input.trim().replace(/^[−–]/, "-");
  if (!PLAIN.test(text) && !GROUPED.test(text)) return null;
  const negative = text.startsWith("-");
  const [rawWhole = "", rawFraction = ""] = text.replace(/[-,]/g, "").split(".");
  const whole = rawWhole.replace(/^0+(?=\d)/, "");
  const fraction = rawFraction.replace(/0+$/, "");
  if (whole.length > MAX_WHOLE_DIGITS || fraction.length > SCALE) return null;
  const magnitude = fraction ? `${whole}.${fraction}` : whole;
  return negative && magnitude !== "0" ? `-${magnitude}` : magnitude;
}

function group(value: string, minimumDecimals: number): string | null {
  const canonical = canonicalAmount(value);
  if (canonical === null) return null;
  const negative = canonical.startsWith("-");
  const [whole = "", fraction = ""] = canonical.replace("-", "").split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+$)/g, ",");
  const decimals = fraction.padEnd(minimumDecimals, "0");
  return `${negative ? "-" : ""}${grouped}${decimals ? `.${decimals}` : ""}`;
}

/** Yen has no decimals and dinars have three; two is right when the currency is not known. */
function currencyDecimals(currency: string | null): number {
  if (!currency || !/^[A-Za-z]{3}$/.test(currency)) return 2;
  const format = new Intl.NumberFormat("en", { style: "currency", currency });
  return format.resolvedOptions().minimumFractionDigits ?? 2;
}

/** Text that is not an amount is returned unchanged, so nothing is hidden from the user. */
export function formatAmount(value: string, currency: string | null = null): string {
  return group(value, currencyDecimals(currency)) ?? value;
}

export function formatQuantity(value: string): string {
  return group(value, 0) ?? value;
}

function toUnits(value: string): bigint | null {
  const canonical = canonicalAmount(value);
  if (canonical === null) return null;
  const negative = canonical.startsWith("-");
  const [whole = "0", fraction = ""] = canonical.replace("-", "").split(".");
  const units = BigInt(whole + fraction.padEnd(SCALE, "0"));
  return negative ? -units : units;
}

function fromUnits(units: bigint): string {
  const digits = (units < 0n ? -units : units).toString().padStart(SCALE + 1, "0");
  const text = `${digits.slice(0, -SCALE)}.${digits.slice(-SCALE)}`;
  return canonicalAmount(units < 0n ? `-${text}` : text) ?? text;
}

/** Null when any value is not an amount. */
export function sumAmounts(values: string[]): string | null {
  let total = 0n;
  for (const value of values) {
    const units = toUnits(value);
    if (units === null) return null;
    total += units;
  }
  return fromUnits(total);
}

export function subtractAmounts(left: string, right: string): string | null {
  const a = toUnits(left);
  const b = toUnits(right);
  return a === null || b === null ? null : fromUnits(a - b);
}
