import assert from "node:assert/strict";
import test from "node:test";

import {
  createHotelFormatters,
  createHotelDateTimeInput,
  estimateServerTime,
  formatDirtyElapsed,
  formatRelativeAge,
  getArrivalTiming,
  getBoardTime,
  getDemoArrival,
  getDemoHotelHours,
  getDueTiming,
  isPreferenceCurrent,
  sortDemoArrivals,
} from "../src/lib/hotel-time.ts";

test("task badges switch from scheduled to due soon, due now and overdue", () => {
  assert.equal(getDueTiming(3_600_001), null);
  assert.deepEqual(getDueTiming(3_600_000), { label: "Due in 1h", urgency: "soon" });
  assert.deepEqual(getDueTiming(0), { label: "Due now", urgency: "overdue" });
  assert.deepEqual(getDueTiming(-1), { label: "Overdue <1m", urgency: "overdue" });
  assert.equal(getDueTiming(-80 * 60_000).label, "Overdue 1h 20m");
});

test("holds demo time independently and returns to the latest live clock", () => {
  const live = Date.parse("2027-01-10T13:30:00Z");
  const demo = Date.parse("2027-01-10T16:00:00Z");
  assert.equal(getBoardTime(live, null), live);
  assert.equal(getBoardTime(live, demo), demo);
  assert.equal(getBoardTime(live + 60_000, demo), demo);
  assert.equal(getBoardTime(live + 60_000, null), live + 60_000);
});

test("reads the picker in London time including daylight-saving gaps and repeated times", () => {
  const input = createHotelDateTimeInput("Europe/London");
  assert.equal(input.parse("2027-01-10T15:00"), Date.parse("2027-01-10T15:00Z"));
  assert.equal(input.parse("2027-07-10T15:00"), Date.parse("2027-07-10T14:00Z"));
  assert.equal(input.format(Date.parse("2027-07-10T23:00Z")), "2027-07-11T00:00");
  assert.equal(input.parse("2027-03-28T01:30"), null);
  assert.equal(input.parse("2027-10-31T01:30"), Date.parse("2027-10-31T00:30Z"));
  assert.equal(input.parse("2027-02-29T15:00"), null);
});

test("reorders upcoming rooms at the simulated hotel midnight without changing their statuses", () => {
  const hotel = createHotelFormatters("Europe/London");
  const room = (number, next_arrival_at) => ({
    number, next_arrival_at, status: "dirty", is_arriving_today: false, arrival_label: null,
  });
  const rooms = [
    room("103", "2027-07-10T14:00Z"),
    room("108", "2027-07-11T14:00Z"),
    room("104", "2027-07-11T14:00Z"),
    room("102", null),
  ];
  const before = Date.parse("2027-07-10T22:30Z");
  const after = before + 30 * 60_000;
  const at = (now) => sortDemoArrivals(rooms.map((r) => getDemoArrival(r, now, hotel)), now);
  assert.deepEqual(at(before).map((r) => r.number), ["103", "104", "108", "102"]);
  assert.deepEqual(at(after).map((r) => r.number), ["104", "108", "102", "103"]);
  assert.equal(at(after)[0].arrival_label, "Check-in today at 15:00");
  assert.ok(at(after).every((r) => r.status === "dirty"));
  assert.ok(rooms.every((r) => !r.is_arriving_today));
  assert.equal(isPreferenceCurrent("2027-07-10T23:00Z", before), true);
  assert.equal(isPreferenceCurrent("2027-07-10T23:00Z", after), false);
});

test("shows the daily checkout and check-in windows without a room-level departure claim", () => {
  assert.match(getDemoHotelHours("10:59", "11:00", "15:00"), /11:00 · Check-in opens at 15:00/);
  assert.match(getDemoHotelHours("11:00", "11:00", "15:00"), /11:00 \(reached\)/);
  assert.match(getDemoHotelHours("15:00", "11:00", "15:00"), /Check-in open since 15:00/);
});

test("advances from the server time without treating clock ticks as successful syncs", () => {
  const serverTime = Date.parse("2027-01-11T05:00:00Z");
  const receivedAt = Date.parse("2027-01-11T07:00:00Z");
  const anchor = { serverTime, receivedAt };
  assert.equal(estimateServerTime(anchor, receivedAt - 500), serverTime);
  const now = estimateServerTime(anchor, receivedAt + 120_000);
  assert.equal(now, serverTime + 120_000);
  assert.equal(formatRelativeAge(anchor.serverTime, now), "2m ago");
});

test("uses the scheduled check-in opening for the room prep countdown", () => {
  const arrival = "2027-01-10T15:00:00Z";
  assert.deepEqual(getArrivalTiming(arrival, true, Date.parse("2027-01-10T13:59:59Z")), {
    label: "Check-in opens in 1h 1m", urgency: "scheduled",
  });
  assert.deepEqual(getArrivalTiming(arrival, true, Date.parse("2027-01-10T14:00:00Z")), {
    label: "Room prep due in 1h", urgency: "soon",
  });
  assert.deepEqual(getArrivalTiming(arrival, true, Date.parse("2027-01-10T14:59:30Z")), {
    label: "Room prep due in <1m", urgency: "soon",
  });
  assert.equal(getArrivalTiming(arrival, false, Date.parse("2027-01-10T14:59:30Z")).urgency, "scheduled");
  assert.equal(getArrivalTiming(null, true, Date.parse(arrival)), null);
});

test("dirty rooms remain visibly overdue after the hotel date changes", () => {
  const arrival = "2027-01-10T23:55:00Z";
  const due = Date.parse(arrival);
  assert.deepEqual(getArrivalTiming(arrival, true, due), {
    label: "Room prep due now", urgency: "overdue",
  });
  assert.deepEqual(getArrivalTiming(arrival, true, due + 1), {
    label: "Room prep overdue <1m", urgency: "overdue",
  });
  assert.deepEqual(getArrivalTiming(arrival, true, Date.parse("2027-01-11T00:10:00Z")), {
    label: "Room prep overdue 15m", urgency: "overdue",
  });
  assert.equal(getArrivalTiming(arrival, false, due + 1), null);
});

test("converts midnight and the calendar day in the configured hotel timezone", () => {
  const hotel = createHotelFormatters("Asia/Kolkata");
  const newYear = Date.parse("2026-12-31T18:30:00Z");
  assert.equal(hotel.day.format(newYear - 1), "12/31/2026");
  assert.equal(hotel.day.format(newYear), "01/01/2027");
  assert.equal(hotel.time.format(newYear), "00:00");
  assert.equal(hotel.date.format(newYear), "Fri, Jan 1");
});

test("display time follows DST while countdowns measure real elapsed time", () => {
  const hotel = createHotelFormatters("Europe/London");
  const before = Date.parse("2026-03-29T00:59:00Z");
  const arrival = "2026-03-29T01:00:00Z";
  assert.equal(hotel.time.format(before), "00:59");
  assert.equal(hotel.time.format(Date.parse(arrival)), "02:00");
  assert.equal(hotel.day.format(before), hotel.day.format(Date.parse(arrival)));
  assert.equal(getArrivalTiming(arrival, true, before).label, "Room prep due in 1m");
  assert.equal(hotel.time.format(Date.parse("2026-10-25T00:59:00Z")), "01:59");
  assert.equal(hotel.time.format(Date.parse("2026-10-25T01:00:00Z")), "01:00");
});

test("ages turnover and request timestamps and expires notes at the recorded instant", () => {
  const stamp = "2027-01-11T05:00:00Z";
  const instant = Date.parse(stamp);
  assert.equal(formatDirtyElapsed(stamp, instant), "Dirty for <1m");
  assert.equal(formatDirtyElapsed(stamp, instant + 5_100_000), "Dirty for 1h 25m");
  assert.equal(formatRelativeAge(stamp, instant), "just now");
  assert.equal(formatRelativeAge(stamp, instant + 60_000), "1m ago");
  assert.equal(isPreferenceCurrent(stamp, instant - 1), true);
  assert.equal(isPreferenceCurrent(stamp, instant), false);
  assert.equal(isPreferenceCurrent(null, instant), true);
});
