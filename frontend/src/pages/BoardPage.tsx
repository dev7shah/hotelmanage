import { useQuery } from "@tanstack/react-query";
import { AlertCircle, RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";

import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { RoomCard } from "@/features/rooms/RoomCard";
import { RoomDetailSheet } from "@/features/rooms/RoomDetailSheet";
import { ApiError, fetchCleaners, fetchRooms } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { RoomStatus, RoomSummary } from "@/types/api";

const STATUS_ORDER: RoomStatus[] = ["occupied", "dirty", "ready"];

const STATUS_LABELS: Record<RoomStatus, string> = {
  occupied: "Occupied",
  dirty: "Dirty",
  ready: "Ready",
};

type MobileTab = "all" | RoomStatus;

export function BoardPage() {
  const [selectedRoomId, setSelectedRoomId] = useState<number | null>(null);
  const [mobileTab, setMobileTab] = useState<MobileTab>("all");
  const [cleanerFilter, setCleanerFilter] = useState<string>("all");

  const roomsQuery = useQuery({
    queryKey: ["rooms"],
    queryFn: () => fetchRooms(),
    refetchInterval: 30_000,
  });

  const cleanersQuery = useQuery({
    queryKey: ["cleaners"],
    queryFn: fetchCleaners,
    staleTime: 60_000,
  });

  const rooms = roomsQuery.data ?? [];
  const cleaners = cleanersQuery.data ?? [];

  const filteredRooms = useMemo(() => {
    if (cleanerFilter === "all") return rooms;
    if (cleanerFilter === "unassigned") {
      return rooms.filter((r) => r.status === "dirty" && !r.assigned_cleaner);
    }
    const targetId = Number(cleanerFilter);
    return rooms.filter(
      (r) =>
        r.assigned_cleaner?.id === targetId ||
        r.pending_tasks.some((t) => t.assigned_cleaner_id === targetId),
    );
  }, [rooms, cleanerFilter]);

  const grouped = useMemo(() => {
    const byStatus: Record<RoomStatus, RoomSummary[]> = {
      occupied: [],
      dirty: [],
      ready: [],
    };
    for (const room of filteredRooms) {
      byStatus[room.status].push(room);
    }
    return byStatus;
  }, [filteredRooms]);

  const selectedRoom = useMemo(
    () => rooms.find((r) => r.id === selectedRoomId) ?? null,
    [rooms, selectedRoomId],
  );

  return (
    <div className="min-h-screen w-full overflow-x-hidden bg-[#FAF9F7]">
      {/* Compact top navigation bar */}
      <header className="sticky top-0 z-30 border-b border-[#E6E4DE] bg-white/95 backdrop-blur-xs">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#18181B] text-xs font-semibold text-white">
              B
            </div>
            <div>
              <h1 className="text-sm font-semibold tracking-tight text-zinc-900">
                Butler Housekeeping
              </h1>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="cleaner-filter" className="sr-only">
              Filter by cleaner
            </label>
            <select
              id="cleaner-filter"
              value={cleanerFilter}
              onChange={(e) => setCleanerFilter(e.target.value)}
              className="h-9 rounded-lg border border-[#E6E4DE] bg-[#FAF9F7] px-2.5 text-xs font-medium text-zinc-800 focus:border-zinc-900 focus:outline-none"
            >
              <option value="all">All staff</option>
              <option value="unassigned">Unassigned dirty</option>
              {cleaners.map((c) => (
                <option key={c.id} value={String(c.id)}>
                  {c.name}
                </option>
              ))}
            </select>

            <Button
              variant="outline"
              size="sm"
              aria-label="Refresh board"
              onClick={() => void roomsQuery.refetch()}
              disabled={roomsQuery.isFetching}
            >
              <RefreshCw
                className={cn("h-3.5 w-3.5", roomsQuery.isFetching && "animate-spin")}
              />
              <span className="hidden sm:inline">Refresh</span>
            </Button>
          </div>
        </div>

        {/* Mobile status tabs (< lg) */}
        <div className="border-t border-[#EFECE6] bg-white px-3 py-2 lg:hidden">
          <div className="flex items-center gap-1.5" role="tablist" aria-label="Room statuses">
            <button
              type="button"
              role="tab"
              aria-selected={mobileTab === "all"}
              onClick={() => setMobileTab("all")}
              className={cn(
                "min-h-10 shrink-0 rounded-lg px-2.5 text-xs font-medium tabular-nums transition-colors",
                mobileTab === "all"
                  ? "bg-[#18181B] text-white"
                  : "bg-[#F3F1ED] text-zinc-700 hover:bg-[#E7E4DD]",
              )}
            >
              All ({filteredRooms.length})
            </button>
            {STATUS_ORDER.map((status) => (
              <button
                key={status}
                type="button"
                role="tab"
                aria-selected={mobileTab === status}
                onClick={() => setMobileTab(status)}
                className={cn(
                  "flex min-h-10 flex-1 items-center justify-center gap-1.5 rounded-lg px-2 text-xs font-medium whitespace-nowrap tabular-nums transition-colors",
                  mobileTab === status
                    ? "bg-[#18181B] text-white"
                    : "bg-[#F3F1ED] text-zinc-700 hover:bg-[#E7E4DD]",
                )}
              >
                <StatusDot status={status} />
                <span>
                  {STATUS_LABELS[status]} ({grouped[status].length})
                </span>
              </button>
            ))}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-4 sm:px-6 lg:py-6">
        {/* Error state */}
        {roomsQuery.isError ? (
          <div
            role="alert"
            className="mx-auto max-w-lg rounded-2xl border border-red-200 bg-white p-6 text-center"
          >
            <AlertCircle className="mx-auto h-6 w-6 text-red-700" />
            <h2 className="mt-2 text-sm font-semibold text-zinc-900">
              Unable to load housekeeping board
            </h2>
            <p className="mt-1 text-xs text-zinc-600">
              {roomsQuery.error instanceof ApiError
                ? roomsQuery.error.message
                : "Please check that the API server is running and try again."}
            </p>
            <Button
              className="mt-4"
              size="md"
              onClick={() => void roomsQuery.refetch()}
            >
              Try again
            </Button>
          </div>
        ) : roomsQuery.isPending ? (
          /* Loading skeletons */
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            {STATUS_ORDER.map((status) => (
              <div
                key={status}
                className="rounded-2xl border border-[#E6E4DE] bg-[#F3F1ED] p-3"
              >
                <div className="mb-3 h-5 w-28 animate-pulse rounded bg-zinc-300/60" />
                <div className="space-y-2.5">
                  <div className="h-24 animate-pulse rounded-xl bg-white" />
                  <div className="h-24 animate-pulse rounded-xl bg-white" />
                </div>
              </div>
            ))}
          </div>
        ) : filteredRooms.length === 0 ? (
          /* Empty filter state */
          <div className="mx-auto max-w-md rounded-2xl border border-[#E6E4DE] bg-white p-6 text-center">
            <p className="text-sm font-medium text-zinc-900">
              No rooms match the current filter
            </p>
            <p className="mt-1 text-xs text-zinc-500">
              Try switching back to all staff to view every room.
            </p>
            <Button
              variant="secondary"
              size="sm"
              className="mt-4"
              onClick={() => {
                setCleanerFilter("all");
                setMobileTab("all");
              }}
            >
              Clear filter
            </Button>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3 lg:items-start">
            {STATUS_ORDER.map((status) => (
              <StatusColumn
                key={status}
                status={status}
                rooms={grouped[status]}
                onSelect={(r) => setSelectedRoomId(r.id)}
                className={mobileTab !== "all" && mobileTab !== status ? "hidden lg:block" : undefined}
              />
            ))}
          </div>
        )}
      </main>

      <RoomDetailSheet
        room={selectedRoom}
        cleaners={cleaners}
        open={selectedRoom !== null}
        onOpenChange={(open) => {
          if (!open) setSelectedRoomId(null);
        }}
      />
    </div>
  );
}

function StatusColumn({
  status,
  rooms,
  onSelect,
  className,
}: {
  status: RoomStatus;
  rooms: RoomSummary[];
  onSelect: (room: RoomSummary) => void;
  className?: string;
}) {
  return (
    <section
      aria-label={`${STATUS_LABELS[status]} rooms`}
      className={cn("rounded-2xl border border-[#E6E4DE] bg-[#F3F1ED] p-3", className)}
    >
      <div className="mb-2.5 flex items-center justify-between px-1">
        <div className="flex items-center gap-2">
          <StatusDot status={status} />
          <h2 className="text-xs font-semibold uppercase tracking-wide text-zinc-700">
            {STATUS_LABELS[status]}
          </h2>
        </div>
        <span className="tabular-nums text-xs font-medium text-zinc-500">{rooms.length}</span>
      </div>

      {rooms.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[#DCD8CF] bg-[#FAF9F7]/60 px-3 py-6 text-center text-xs text-zinc-500">
          No {STATUS_LABELS[status].toLowerCase()} rooms
        </div>
      ) : (
        <div className="space-y-2.5">
          {rooms.map((room) => (
            <RoomCard key={room.id} room={room} onSelect={onSelect} />
          ))}
        </div>
      )}
    </section>
  );
}
