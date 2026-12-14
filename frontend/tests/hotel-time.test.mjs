import assert from "node:assert/strict";
import test from "node:test";

import {
  createHotelFormatters,
  estimateServerTime,
  formatDirtyElapsed,
  formatRelativeAge,
  getArrivalTiming,
  isPreferenceCurrent,
} from "../src/lib/hotel-time.ts";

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
