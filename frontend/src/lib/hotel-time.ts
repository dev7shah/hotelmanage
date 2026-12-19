const MINUTE = 60_000;
const HOUR = 60 * MINUTE;

export interface ClockAnchor {
  serverTime: number;
  receivedAt: number;
}

export function estimateServerTime(anchor: ClockAnchor | null | undefined, wallTime: number): number {
  return anchor ? anchor.serverTime + Math.max(0, wallTime - anchor.receivedAt) : wallTime;
}

export function getBoardTime(liveNow: number, demoNow: number | null): number {
  return demoNow ?? liveNow;
}

export function createHotelFormatters(timeZone: string) {
  return {
    time: new Intl.DateTimeFormat("en-GB", {
      timeZone,
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }),
    date: new Intl.DateTimeFormat("en-US", {
      timeZone,
      weekday: "short",
      month: "short",
      day: "numeric",
    }),
    day: new Intl.DateTimeFormat("en-US", {
      timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }),
  };
}

export function createHotelDateTimeInput(timeZone: string) {
  const formatter = new Intl.DateTimeFormat("en-GB", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });

  function format(instant: number): string {
    const { year, month, day, hour, minute } = Object.fromEntries(
      formatter.formatToParts(instant).map(({ type, value }) => [type, value]),
    );
    return `${year.padStart(4, "0")}-${month}-${day}T${hour}:${minute}`;
  }

  function parse(value: string): number | null {
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return null;
    const naive = Date.parse(`${value}:00Z`);
    if (!Number.isFinite(naive)) return null;

    // Probe both sides of a clock change. Repeated minutes use the earlier occurrence.
    for (const probe of [naive - 24 * HOUR, naive + 24 * HOUR]) {
      const localAsUtc = Date.parse(`${format(probe)}:00Z`);
      const candidate = naive - (localAsUtc - probe);
      if (Number.isFinite(candidate) && format(candidate) === value) return candidate;
    }
    return null;
  }

  return { format, parse };
}

type ArrivalRoom = {
  number: string;
  next_arrival_at: string | null;
  is_arriving_today: boolean;
  arrival_label: string | null;
};

export function getDemoArrival<T extends ArrivalRoom>(
  room: T,
  now: number,
  hotel: ReturnType<typeof createHotelFormatters>,
): T {
  if (!room.next_arrival_at) return room;
  const arrival = Date.parse(room.next_arrival_at);
  const isToday = hotel.day.format(arrival) === hotel.day.format(now);
  return {
    ...room,
    is_arriving_today: isToday,
    arrival_label: `Check-in ${isToday ? "today" : hotel.date.format(arrival)} at ${hotel.time.format(arrival)}`,
  };
}

export function sortDemoArrivals<T extends ArrivalRoom>(rooms: T[], now: number): T[] {
  const priority = (room: T) => {
    const arrival = room.next_arrival_at ? Date.parse(room.next_arrival_at) : Infinity;
    return room.is_arriving_today || arrival >= now ? arrival : Infinity;
  };
  return [...rooms].sort(
    (a, b) =>
      Number(b.is_arriving_today) - Number(a.is_arriving_today) ||
      priority(a) - priority(b) ||
      a.number.localeCompare(b.number),
  );
}

export function getDemoHotelHours(localTime: string, checkout: string, checkin: string): string {
  return `Daily checkout deadline ${checkout}${localTime >= checkout ? " (reached)" : ""} · ` +
    (localTime >= checkin ? `Check-in open since ${checkin}` : `Check-in opens at ${checkin}`);
}

function formatMinutes(minutes: number): string {
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  const remainder = minutes % 60;
  if (hours < 24) return remainder ? `${hours}h ${remainder}m` : `${hours}h`;
  const days = Math.floor(hours / 24);
  return hours % 24 ? `${days}d ${hours % 24}h` : `${days}d`;
}

export function formatDirtyElapsed(createdAt: string, now: number): string {
  const minutes = Math.max(0, Math.floor((now - Date.parse(createdAt)) / MINUTE));
  return minutes ? `Dirty for ${formatMinutes(minutes)}` : "Dirty for <1m";
}

export function formatRelativeAge(timestamp: string | number, now: number): string {
  const instant = typeof timestamp === "number" ? timestamp : Date.parse(timestamp);
  const minutes = Math.max(0, Math.floor((now - instant) / MINUTE));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

export function getDueTiming(remaining: number) {
  if (remaining === 0) return { label: "Due now", urgency: "overdue" } as const;
  if (remaining < 0) {
    const minutes = Math.floor(-remaining / MINUTE);
    return {
      label: `Overdue ${minutes ? formatMinutes(minutes) : "<1m"}`,
      urgency: "overdue",
    } as const;
  }
  if (remaining > HOUR) return null;
  const minutes = remaining < MINUTE ? "<1m" : formatMinutes(Math.ceil(remaining / MINUTE));
  return { label: `Due in ${minutes}`, urgency: "soon" } as const;
}

export function getArrivalTiming(expectedAt: string | null, isDirty: boolean, now: number) {
  if (!expectedAt) return null;
  const remaining = Date.parse(expectedAt) - now;
  if (!Number.isFinite(remaining) || (!isDirty && remaining <= 0)) return null;
  const timing = isDirty ? getDueTiming(remaining) : null;
  if (timing) {
    return { label: `Room prep ${timing.label.toLowerCase()}`, urgency: timing.urgency };
  }
  const minutes = remaining < MINUTE ? "<1m" : formatMinutes(Math.ceil(remaining / MINUTE));
  return { label: `Check-in opens in ${minutes}`, urgency: "scheduled" } as const;
}

export function isPreferenceCurrent(validUntil: string | null, now: number): boolean {
  return validUntil === null || Date.parse(validUntil) > now;
}
