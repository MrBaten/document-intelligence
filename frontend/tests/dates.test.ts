import { formatDate, formatDuration } from "@/lib/dates";

const originalZone = process.env.TZ;
afterEach(() => {
  process.env.TZ = originalZone;
});

it.each(["America/Los_Angeles", "UTC", "Pacific/Kiritimati"])(
  "shows the same calendar day in %s",
  (zone) => {
    process.env.TZ = zone;
    expect(formatDate("2026-01-01")).toBe("1 Jan 2026");
    expect(formatDate("2026-12-31")).toBe("31 Dec 2026");
  },
);

it("leaves other text unchanged", () => {
  expect(formatDate("03/04/2026")).toBe("03/04/2026");
});

it("never shows 60 seconds", () => {
  expect(formatDuration(119_800)).toBe("2 min 0 s");
  expect(formatDuration(850)).toBe("850 ms");
});
