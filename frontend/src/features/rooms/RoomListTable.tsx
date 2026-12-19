import { Ban, MessageSquare, Sparkles, UserX } from "lucide-react";

import { PriorityBadge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { RoomArrivalTag } from "@/features/rooms/RoomArrivalTag";
import type { RoomListItem } from "@/types/api";

interface RoomListTableProps {
  items: RoomListItem[];
  total: number;
  limit: number;
  offset: number;
  now: number;
  onPageChange: (nextOffset: number) => void;
  onSelectRoom: (room: RoomListItem) => void;
}

export function RoomListTable({
  items,
  total,
  limit,
  offset,
  now,
  onPageChange,
  onSelectRoom,
}: RoomListTableProps) {
  const start = total === 0 ? 0 : offset + 1;
  const end = Math.min(offset + items.length, total);

  return (
    <div className="space-y-3">
      {/* Desktop Table */}
      <div className="hidden overflow-hidden rounded-xl border border-[#E6E4DE] bg-white md:block">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-[#E6E4DE] bg-[#FAF9F7] text-[11px] font-semibold uppercase tracking-wide text-zinc-500">
                <th className="px-3.5 py-2.5">Room</th>
                <th className="px-3 py-2.5">Floor</th>
                <th className="px-3 py-2.5">Type</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5">Assigned Cleaner</th>
                <th className="px-3 py-2.5">Expected Arrival</th>
                <th className="px-3 py-2.5">Pending Tasks</th>
                <th className="px-3.5 py-2.5">Priority</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#EFECE6]">
              {items.map((room) => (
                <tr
                  key={room.id}
                  onClick={() => onSelectRoom(room)}
                  className="cursor-pointer transition-colors hover:bg-[#FAF9F7]"
                >
                  <td className="px-3.5 py-2.5">
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        aria-label={`Room ${room.number}`}
                        className="text-sm font-semibold tabular-nums text-zinc-900 hover:underline"
                      >
                        {room.number}
                      </button>
                      {room.has_skip_cleaning ? (
                        <span title="Skip cleaning note">
                          <Ban className="h-3.5 w-3.5 text-rose-700" aria-hidden="true" />
                        </span>
                      ) : room.has_guest_preferences ? (
                        <span title="Guest preference">
                          <Sparkles className="h-3.5 w-3.5 text-purple-700" aria-hidden="true" />
                        </span>
                      ) : null}
                      {room.has_pending_guest_request ? (
                        <span title="Pending guest request">
                          <MessageSquare className="h-3.5 w-3.5 text-sky-700" aria-hidden="true" />
                        </span>
                      ) : null}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 tabular-nums text-zinc-600">Fl {room.floor}</td>
                  <td className="px-3 py-2.5 text-zinc-700">{room.room_type}</td>
                  <td className="px-3 py-2.5">
                    <StatusBadge status={room.status} />
                  </td>
                  <td className="px-3 py-2.5">
                    {room.assigned_cleaner_name ? (
                      <span className="font-medium text-zinc-800">{room.assigned_cleaner_name}</span>
                    ) : room.has_unassigned_cleaning ? (
                      <span className="inline-flex items-center gap-1 font-medium text-amber-800">
                        <UserX className="h-3.5 w-3.5" aria-hidden="true" />
                        Unassigned
                      </span>
                    ) : (
                      <span className="text-zinc-400">—</span>
                    )}
                  </td>
                  <td className="px-3 py-2.5">
                    {room.next_arrival_at ? (
                      <RoomArrivalTag room={room} now={now} />
                    ) : (
                      <span className="text-zinc-400">—</span>
                    )}
                  </td>
                  <td className="px-3 py-2.5 tabular-nums">
                    {room.pending_task_count > 0 ? (
                      <span className="font-semibold text-zinc-900">
                        {room.pending_task_count} open
                        {room.service_task_count > 0
                          ? ` (${room.service_task_count} service)`
                          : ""}
                      </span>
                    ) : (
                      <span className="text-zinc-400">0</span>
                    )}
                  </td>
                  <td className="px-3.5 py-2.5">
                    <PriorityBadge tier={room.priority_tier} reason={room.priority_reason} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Mobile Cards */}
      <div className="space-y-2 md:hidden">
        {items.map((room) => (
          <button
            key={room.id}
            type="button"
            onClick={() => onSelectRoom(room)}
            className="w-full rounded-xl border border-[#E6E4DE] bg-white p-3.5 text-left transition-colors active:bg-[#FAF9F7]"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-base font-bold tabular-nums text-zinc-900">
                    Room {room.number}
                  </span>
                  <span className="text-xs text-zinc-500">Fl {room.floor}</span>
                  <StatusBadge status={room.status} />
                </div>
                <p className="mt-0.5 text-xs text-zinc-500">{room.room_type}</p>
              </div>
              {room.has_skip_cleaning ? (
                <span className="text-xs font-semibold text-rose-800">Skip cleaning</span>
              ) : !room.is_overdue && !room.is_due_soon ? (
                <PriorityBadge tier={room.priority_tier} reason={room.priority_reason} />
              ) : null}
            </div>
            <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="text-zinc-700">
                {room.assigned_cleaner_name ??
                  (room.has_unassigned_cleaning ? "Unassigned cleaning" : "No active assignee")}
              </span>
              <RoomArrivalTag room={room} now={now} />
            </div>
          </button>
        ))}
      </div>

      {/* Pagination Footer */}
      {total > 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E6E4DE] bg-white px-3.5 py-2.5 text-xs">
          <span className="tabular-nums text-zinc-600">
            Showing <span className="font-semibold text-zinc-900">{start}–{end}</span> of{" "}
            <span className="font-semibold text-zinc-900">{total}</span> rooms
          </span>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={offset === 0}
              onClick={() => onPageChange(Math.max(0, offset - limit))}
            >
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={offset + items.length >= total}
              onClick={() => onPageChange(offset + limit)}
            >
              Next
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
