import { ChevronDown, ChevronRight } from "lucide-react";
import { useMemo, useState } from "react";

import { cn } from "@/lib/utils";
import type { FloorSummary, RoomTile } from "@/types/api";

interface RoomFloorMapProps {
  rooms: RoomTile[];
  floors: FloorSummary[];
  search: string;
  onSelectRoom: (room: RoomTile) => void;
}

const statusStyles = {
  occupied: "border-slate-200 bg-slate-50 text-slate-800 hover:border-slate-500",
  dirty: "border-amber-200 bg-amber-50 text-amber-950 hover:border-amber-500",
  ready: "border-emerald-200 bg-emerald-50 text-emerald-950 hover:border-emerald-500",
};

function roomFlag(room: RoomTile) {
  if (room.has_skip_cleaning) return "Skip cleaning";
  if (room.is_overdue) return "Overdue";
  if (room.is_due_soon) return "Due soon";
  if (room.unresolved_request_count) return "Review";
  if (room.has_pending_guest_request) return "Request";
  if (room.has_unassigned_cleaning) return "Unassigned";
  if (room.has_guest_preferences) return "Preference";
  if (room.is_arriving_today) return "Arrival today";
  return null;
}

export function RoomFloorMap({ rooms, floors, search, onSelectRoom }: RoomFloorMapProps) {
  const roomsByFloor = useMemo(() => {
    const map = new Map<number, RoomTile[]>();
    for (const room of rooms) {
      const list = map.get(room.floor);
      if (list) list.push(room);
      else map.set(room.floor, [room]);
    }
    return map;
  }, [rooms]);

  const [selectedFloor, setSelectedFloor] = useState<number | null>();
  const exactMatch = rooms.find((room) => room.number === search.trim());
  const expandedFloor = selectedFloor === null || (selectedFloor && roomsByFloor.has(selectedFloor))
    ? selectedFloor
    : exactMatch?.floor ?? floors[0]?.floor;

  return (
    <div className="divide-y divide-[#E6E4DE] overflow-hidden rounded-xl border border-[#E6E4DE] bg-white">
      {floors.map(({ floor, dirty, occupied, ready, overdue, unassigned_dirty }) => {
        const expanded = expandedFloor === floor;
        const Chevron = expanded ? ChevronDown : ChevronRight;
        return (
          <section key={floor} aria-label={`Floor ${floor}`}>
            <button
              type="button"
              aria-expanded={expanded}
              onClick={(event) => {
                const header = event.currentTarget;
                setSelectedFloor(expanded ? null : floor);
                // Closing a taller floor above this one can move the new header off screen.
                requestAnimationFrame(() => header.scrollIntoView({ block: "nearest" }));
              }}
              className={cn(
                "flex min-h-13 w-full scroll-mt-24 scroll-mb-20 items-center gap-2 px-3 text-sm hover:bg-[#FAF9F7] focus-visible:outline-2 focus-visible:-outline-offset-2 sm:px-4",
                expanded && "bg-[#FAF9F7]",
              )}
            >
              <Chevron className="h-4 w-4 text-zinc-500" aria-hidden="true" />
              <span className="font-semibold tabular-nums">Floor {floor}</span>
              {overdue > 0 && (
                <span className="rounded-md bg-red-50 px-2 py-1 text-xs font-semibold text-red-800">
                  {overdue} overdue
                </span>
              )}
              <span className="ml-auto flex items-center gap-4 text-xs tabular-nums text-zinc-500 sm:gap-6">
                <span className="hidden sm:inline">{occupied} occupied</span>
                <span className="hidden sm:inline">{ready} ready</span>
                <span className="hidden sm:inline">{unassigned_dirty} unassigned</span>
                <span className="w-14 text-right font-medium text-zinc-800">{dirty} dirty</span>
              </span>
            </button>
            {expanded && (
              <div className="grid grid-cols-2 gap-2 p-2.5 sm:grid-cols-5 xl:grid-cols-10">
                {roomsByFloor.get(floor)?.map((room) => {
                  const flag = roomFlag(room);
                  const critical = room.is_overdue || room.has_skip_cleaning;
                  return (
                    <button
                      key={room.id}
                      type="button"
                      id={`room-card-${room.id}`}
                      data-testid={`room-card-${room.number}`}
                      onClick={() => onSelectRoom(room)}
                      aria-label={[`Room ${room.number}`, room.status, flag].filter(Boolean).join(", ")}
                      className={cn(
                        "flex min-h-14 items-center gap-2 rounded-lg border px-2 py-1.5 text-left transition-colors focus-visible:outline-2 sm:min-h-18 sm:flex-col sm:items-start sm:gap-0",
                        statusStyles[room.status],
                        critical && "border-red-400",
                        room.is_due_soon && "border-amber-500",
                      )}
                    >
                      <span className="text-base font-bold tabular-nums">{room.number}</span>
                      <span className="flex flex-col text-xs">
                        <span className="capitalize">{room.status}</span>
                        {flag && (
                          <span className={cn("mt-0.5 text-[11px] font-semibold", critical && "text-red-800")}>
                            {flag}
                          </span>
                        )}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}
