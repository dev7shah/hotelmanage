import { AlertCircle, CheckSquare, MessageSquareWarning, User } from "lucide-react";

import { StatusBadge } from "@/components/ui/badge";
import { RoomArrivalTag } from "@/features/rooms/RoomArrivalTag";
import { formatDirtyElapsed, isPreferenceCurrent } from "@/lib/hotel-time";
import { cn } from "@/lib/utils";
import type { RoomSummary } from "@/types/api";

interface RoomCardProps {
  room: RoomSummary;
  now: number;
  onSelect: (room: RoomSummary) => void;
  showStatusBadge?: boolean;
}

export function RoomCard({ room, now, onSelect, showStatusBadge = false }: RoomCardProps) {
  const serviceTasks = room.pending_tasks.filter((t) => t.type !== "turnover_cleaning");
  const isDirtyUnassigned = room.status === "dirty" && !room.assigned_cleaner;
  const activeNotes = room.active_notes.filter((note) => isPreferenceCurrent(note.valid_until, now));

  return (
    <button
      type="button"
      onClick={() => onSelect(room)}
      data-testid={`room-card-${room.number}`}
      className={cn(
        "group w-full rounded-xl border border-[#E6E4DE] bg-white p-3.5 text-left transition-colors",
        "hover:border-[#C8C4BA] active:bg-[#FAF9F7]",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-zinc-900",
      )}
    >
      {/* Top row: room number, room type, arrival/status */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="tabular-nums text-[15px] font-semibold tracking-tight text-zinc-900">
              Room {room.number}
            </span>
            {showStatusBadge ? <StatusBadge status={room.status} /> : null}
          </div>
          <p className="mt-0.5 text-xs text-zinc-500">{room.room_type}</p>
        </div>

        <RoomArrivalTag room={room} now={now} />
      </div>

      {/* Operational details */}
      <div className="mt-3 space-y-2">
        {room.status === "dirty" ? (
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <User
              className={cn("h-3.5 w-3.5 shrink-0", isDirtyUnassigned ? "text-amber-700" : "text-zinc-500")}
            />
            {room.assigned_cleaner ? (
              <span className="font-medium text-zinc-800">{room.assigned_cleaner.name}</span>
            ) : (
              <span className="font-medium text-amber-800">No cleaner assigned</span>
            )}
            {room.active_turnover_task ? (
              <time
                dateTime={room.active_turnover_task.created_at}
                className="ml-auto tabular-nums text-[11px] text-zinc-500"
              >
                {formatDirtyElapsed(room.active_turnover_task.created_at, now)}
              </time>
            ) : null}
          </div>
        ) : null}

        {serviceTasks.length > 0 ? (
          <div className="space-y-1">
            {serviceTasks.slice(0, 2).map((task) => (
              <div
                key={task.id}
                className="flex items-center justify-between gap-2 rounded-lg bg-[#FAF9F7] px-2.5 py-1.5 text-xs text-zinc-700"
              >
                <span className="flex min-w-0 items-center gap-1.5 truncate">
                  <CheckSquare className="h-3.5 w-3.5 shrink-0 text-zinc-400" />
                  <span className="truncate">
                    {task.quantity ? `${task.quantity}x ` : ""}
                    {task.description}
                  </span>
                </span>
                {task.assigned_cleaner_name ? (
                  <span className="shrink-0 text-[11px] text-zinc-500">
                    {task.assigned_cleaner_name.split(" ")[0]}
                  </span>
                ) : null}
              </div>
            ))}
            {serviceTasks.length > 2 ? (
              <p className="px-1 text-[11px] text-zinc-500">+{serviceTasks.length - 2} more tasks</p>
            ) : null}
          </div>
        ) : null}

        {activeNotes.length > 0 ? (
          <div className="space-y-1">
            {activeNotes.map((note) => (
              <div
                key={note.id}
                className="flex items-start gap-1.5 rounded-lg border border-[#EDE9DF] bg-[#FAF8F3] px-2.5 py-1.5 text-xs text-zinc-700"
              >
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
                <span className="min-w-0 [overflow-wrap:anywhere] leading-snug">{note.content}</span>
              </div>
            ))}
          </div>
        ) : null}

        {room.unresolved_request_count > 0 ? (
          <div className="flex items-center gap-1.5 text-xs font-medium text-amber-800">
            <MessageSquareWarning className="h-3.5 w-3.5 shrink-0" />
            <span>
              {room.unresolved_request_count}{" "}
              {room.unresolved_request_count === 1 ? "request" : "requests"} awaiting review
            </span>
          </div>
        ) : null}
      </div>
    </button>
  );
}
