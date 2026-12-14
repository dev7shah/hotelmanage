const MINUTE = 60_000;
const HOUR = 60 * MINUTE;

export interface ClockAnchor {
  serverTime: number;
  receivedAt: number;
}

export function estimateServerTime(anchor: ClockAnchor | null | undefined, wallTime: number): number {
  return anchor ? anchor.serverTime + Math.max(0, wallTime - anchor.receivedAt) : wallTime;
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

export function getArrivalTiming(expectedAt: string | null, isDirty: boolean, now: number) {
  if (!expectedAt) return null;
  const remaining = Date.parse(expectedAt) - now;
  if (!Number.isFinite(remaining)) return null;
  if (remaining === 0 && isDirty) {
    return { label: "Room prep due now", urgency: "overdue" } as const;
  }
  if (remaining < 0 && isDirty) {
    const minutes = Math.floor(-remaining / MINUTE);
    return {
      label: `Room prep overdue ${minutes ? formatMinutes(minutes) : "<1m"}`,
      urgency: "overdue",
    } as const;
  }
  if (remaining <= 0) return null;

  const minutes = remaining < MINUTE ? "<1m" : formatMinutes(Math.ceil(remaining / MINUTE));
  if (isDirty && remaining <= HOUR) {
    return { label: `Room prep due in ${minutes}`, urgency: "soon" } as const;
  }
  return { label: `Check-in opens in ${minutes}`, urgency: "scheduled" } as const;
}

export function isPreferenceCurrent(validUntil: string | null, now: number): boolean {
  return validUntil === null || Date.parse(validUntil) > now;
}
