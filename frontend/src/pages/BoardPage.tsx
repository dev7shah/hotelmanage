import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { AppHeader } from "@/components/AppHeader";
import { StatusDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DemoClockControl } from "@/features/demo/DemoClockControl";
import { DemoResetDialog } from "@/features/demo/DemoResetDialog";
import { RoomCard } from "@/features/rooms/RoomCard";
import { RoomDetailSheet } from "@/features/rooms/RoomDetailSheet";
import { ApiError, fetchBoard, fetchCleaners } from "@/lib/api";
import {
  createHotelDateTimeInput,
  createHotelFormatters,
  formatRelativeAge,
  getBoardTime,
  getDemoArrival,
  getDemoHotelHours,
  sortDemoArrivals,
} from "@/lib/hotel-time";
import { useClock } from "@/lib/use-clock";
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
  const queryClient = useQueryClient();
  const [selectedRoomId, setSelectedRoomId] = useState<number | null>(null);
  const [mobileTab, setMobileTab] = useState<MobileTab>("all");
  const [cleanerFilter, setCleanerFilter] = useState<string>("all");
  const [slowWakeup, setSlowWakeup] = useState(false);
  const [demoNow, setDemoNow] = useState<number | null>(null);

  const roomsQuery = useQuery({
    queryKey: ["rooms"],
    queryFn: fetchBoard,
    refetchInterval: 30_000,
  });

  const board = roomsQuery.data;
  const hotelTimezone = board?.hotelTimezone;
  const liveNow = useClock(board?.clock);
  const now = getBoardTime(liveNow, demoNow);
  const hotelFormatters = useMemo(
    () => hotelTimezone ? createHotelFormatters(hotelTimezone) : null,
    [hotelTimezone],
  );
  const hotelTimeInput = useMemo(
    () => hotelTimezone ? createHotelDateTimeInput(hotelTimezone) : null,
    [hotelTimezone],
  );
  const hotelDay = hotelFormatters?.day.format(liveNow);
  const snapshotDay = board?.snapshotTime !== undefined
    ? hotelFormatters?.day.format(board.snapshotTime)
    : undefined;

  useEffect(() => {
    if (hotelDay && snapshotDay && hotelDay !== snapshotDay) {
      // The API owns room ordering and refreshes the snapshot for the new hotel day.
      void queryClient.invalidateQueries({ queryKey: ["rooms"] });
      void queryClient.invalidateQueries({ queryKey: ["room"] });
    }
  }, [hotelDay, snapshotDay, queryClient]);

  useEffect(() => {
    if (!roomsQuery.isPending) {
      setSlowWakeup(false);
      return;
    }
    const timer = window.setTimeout(() => setSlowWakeup(true), 3000);
    return () => window.clearTimeout(timer);
  }, [roomsQuery.isPending]);

  const cleanersQuery = useQuery({
    queryKey: ["cleaners"],
    queryFn: fetchCleaners,
    staleTime: 60_000,
  });

  const liveRooms = board?.rooms;
  const rooms = useMemo(() => {
    if (!liveRooms || demoNow === null || !hotelFormatters) return liveRooms ?? [];
    return sortDemoArrivals(
      liveRooms.map((room) => getDemoArrival(room, demoNow, hotelFormatters)),
      demoNow,
    );
  }, [liveRooms, demoNow, hotelFormatters]);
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

  const lastSynced = roomsQuery.dataUpdatedAt
    ? `Last synced ${formatRelativeAge(board?.clock?.serverTime ?? roomsQuery.dataUpdatedAt, liveNow)}`
    : "Awaiting first sync";

  return (
    <div className="min-h-screen w-full overflow-x-hidden bg-[#FAF9F7]">
      <AppHeader
        rightActions={
          <Button
            variant="outline"
            size="sm"
            className="min-h-11 min-w-11"
            aria-label="Refresh board"
            onClick={() => void roomsQuery.refetch()}
            disabled={roomsQuery.isFetching}
          >
            <RefreshCw
              className={cn("h-3.5 w-3.5", roomsQuery.isFetching && "animate-spin")}
            />
            <span className="hidden sm:inline">Refresh</span>
          </Button>
        }
        statusBar={
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 pb-2 text-xs sm:px-6">
            {hotelFormatters && hotelTimeInput && hotelTimezone ? (
              <DemoClockControl
                liveNow={liveNow}
                demoNow={demoNow}
                onChange={setDemoNow}
                timeZone={hotelTimezone}
                hotel={hotelFormatters}
                input={hotelTimeInput}
              />
            ) : (
              <span className="text-zinc-500">
                {roomsQuery.isPending ? "Loading hotel time" : "Hotel time unavailable"}
              </span>
            )}
            {board?.checkinTime && board.checkoutTime ? (
              <span className="order-last basis-full tabular-nums text-zinc-500 sm:order-none sm:basis-auto">
                {demoNow !== null && hotelFormatters
                  ? getDemoHotelHours(hotelFormatters.time.format(now), board.checkoutTime, board.checkinTime)
                  : `Check-in ${board.checkinTime} · Checkout due ${board.checkoutTime}`}
              </span>
            ) : null}
            <div className="flex flex-wrap items-center gap-x-1.5 text-zinc-500">
              {roomsQuery.isError ? <span className="font-medium text-red-800">Sync failed</span> : null}
              <span>{lastSynced}</span>
            </div>
          </div>
        }
        subBar={
          <div className="border-t border-[#EFECE6] bg-white px-3 py-2 lg:hidden">
            <div
              className="flex items-center gap-1 overflow-x-auto"
              role="group"
              aria-label="Room statuses"
            >
              <button
                type="button"
                aria-pressed={mobileTab === "all"}
                onClick={() => setMobileTab("all")}
                className={cn(
                  "inline-flex min-h-11 shrink-0 items-center gap-1 rounded-lg px-2.5 text-xs font-medium tabular-nums transition-colors",
                  mobileTab === "all"
                    ? "bg-[#18181B] text-white"
                    : "bg-[#F3F1ED] text-zinc-700 hover:bg-[#E7E4DD]",
                )}
              >
                <span>All</span>
                <span className="opacity-75">{filteredRooms.length}</span>
              </button>
              {STATUS_ORDER.map((status) => (
                <button
                  key={status}
                  type="button"
                  aria-pressed={mobileTab === status}
                  onClick={() => setMobileTab(status)}
                  className={cn(
                    "inline-flex min-h-11 flex-1 items-center justify-center gap-1 rounded-lg px-2 text-xs font-medium whitespace-nowrap tabular-nums transition-colors",
                    mobileTab === status
                      ? "bg-[#18181B] text-white"
                      : "bg-[#F3F1ED] text-zinc-700 hover:bg-[#E7E4DD]",
                  )}
                >
                  <StatusDot status={status} />
                  <span>{STATUS_LABELS[status]}</span>
                  <span className="opacity-75">{grouped[status].length}</span>
                </button>
              ))}
            </div>
          </div>
        }
      />

      <main className="mx-auto max-w-7xl px-3 py-4 sm:px-6 lg:py-6">
        <div className="mb-4 flex items-center justify-between gap-2">
          <div className="flex min-w-0 flex-1 items-center gap-2 sm:flex-initial">
            <label htmlFor="cleaner-filter" className="sr-only">
              Filter by cleaner
            </label>
            <select
              id="cleaner-filter"
              value={cleanerFilter}
              onChange={(e) => setCleanerFilter(e.target.value)}
              className="min-h-11 w-full max-w-[220px] rounded-lg border border-[#E6E4DE] bg-white px-3 text-xs font-medium text-zinc-800 focus:border-zinc-900 focus:outline-none sm:w-48"
            >
              <option value="all">All staff</option>
              <option value="unassigned">Unassigned dirty</option>
              {cleaners.map((c) => (
                <option key={c.id} value={String(c.id)}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          <DemoResetDialog
            onResetComplete={() => {
              setSelectedRoomId(null);
              setCleanerFilter("all");
              setMobileTab("all");
            }}
          />
        </div>

        {/* Error state */}
        {roomsQuery.isError && !board ? (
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
          <div className="space-y-3">
            {slowWakeup ? (
              <p className="text-center text-xs text-zinc-500">
                Waking housekeeping server...
              </p>
            ) : null}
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
                now={now}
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
        now={now}
        isDemoTime={demoNow !== null}
        hotelFormatters={hotelFormatters}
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
  now,
  onSelect,
  className,
}: {
  status: RoomStatus;
  rooms: RoomSummary[];
  now: number;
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
            <RoomCard key={room.id} room={room} now={now} onSelect={onSelect} />
          ))}
        </div>
      )}
    </section>
  );
}
