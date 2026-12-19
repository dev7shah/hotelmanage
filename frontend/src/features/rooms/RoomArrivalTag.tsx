import { Clock } from "lucide-react";

import { Tag } from "@/components/ui/badge";
import { getArrivalTiming } from "@/lib/hotel-time";
import type { RoomStatus } from "@/types/api";

interface RoomArrivalLike {
  status: RoomStatus;
  next_arrival_at: string | null;
  is_arriving_today: boolean;
  arrival_label: string | null;
}

export function RoomArrivalTag({ room, now }: { room: RoomArrivalLike; now: number }) {
  const timing = getArrivalTiming(room.next_arrival_at, room.status === "dirty", now);
  if (!room.next_arrival_at) return null;
  const label =
    timing?.label ?? (room.status === "ready" && room.is_arriving_today ? "Check-in open" : null);
  if (!label) return null;

  let tone: "red" | "amber" | "slate" | "neutral" = room.is_arriving_today ? "slate" : "neutral";
  if (timing?.urgency === "soon") tone = "amber";
  if (timing?.urgency === "overdue") tone = "red";

  return (
    <Tag tone={tone} className="tabular-nums">
      <Clock className="h-3 w-3 shrink-0" aria-hidden="true" />
      <time dateTime={room.next_arrival_at} title={room.arrival_label ?? undefined}>
        {label}
      </time>
    </Tag>
  );
}
