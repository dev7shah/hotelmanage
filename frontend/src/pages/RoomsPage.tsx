import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertCircle, LayoutGrid, List, Search, SlidersHorizontal } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { AppShell } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { HotelOverviewBar, type OverviewMetricKey } from "@/features/rooms/HotelOverviewBar";
import { RoomDetailSheet } from "@/features/rooms/RoomDetailSheet";
import { RoomFloorMap } from "@/features/rooms/RoomFloorMap";
import { RoomListTable } from "@/features/rooms/RoomListTable";
import { ApiError, fetchCleaners, fetchRoomsBoard, fetchRoomsList } from "@/lib/api";
import { useHotelClock } from "@/lib/clock-context";
import { queryKeys } from "@/lib/queries";
import { useDebouncedValue } from "@/lib/use-debounce";
import { cn } from "@/lib/utils";
import type { RoomStatus, RoomTile } from "@/types/api";

type ViewMode = "map" | "list";
type RoomSort = "priority" | "room_asc" | "floor_asc" | "status" | "arrival_asc";

const LIST_PAGE_SIZE = 25;

export function RoomsPage() {
  const { overview, now, atIso } = useHotelClock();

  const [viewMode, setViewMode] = useState<ViewMode>("map");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [searchInput, setSearchInput] = useState("");
  const [openExactMatch, setOpenExactMatch] = useState(false);
  const debouncedSearch = useDebouncedValue(searchInput, 250);
  const [floorFilter, setFloorFilter] = useState<number | null>(null);
  const [statusFilter, setStatusFilter] = useState<RoomStatus | null>(null);
  const [cleanerFilter, setCleanerFilter] = useState<number | null>(null);
  const [unassignedOnly, setUnassignedOnly] = useState(false);
  const [arrivingTodayOnly, setArrivingTodayOnly] = useState(false);
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [pendingRequestsOnly, setPendingRequestsOnly] = useState(false);
  const [sort, setSort] = useState<RoomSort>("priority");
  const [listOffset, setListOffset] = useState(0);

  const [selectedRoomId, setSelectedRoomId] = useState<number | null>(null);
  const [selectedRoomMeta, setSelectedRoomMeta] = useState<{
    number: string;
    floor: number;
    roomType: string;
  } | null>(null);

  const cleanersQuery = useQuery({
    queryKey: queryKeys.cleaners,
    queryFn: fetchCleaners,
    staleTime: 60_000,
  });
  const cleaners = cleanersQuery.data ?? [];

  const filterParams = useMemo(
    () => ({
      search: debouncedSearch,
      floor: floorFilter,
      status: statusFilter,
      cleanerId: cleanerFilter,
      unassigned: unassignedOnly,
      arrivingToday: arrivingTodayOnly,
      overdue: overdueOnly,
      hasPendingRequests: pendingRequestsOnly,
      at: atIso,
    }),
    [
      debouncedSearch,
      floorFilter,
      statusFilter,
      cleanerFilter,
      unassignedOnly,
      arrivingTodayOnly,
      overdueOnly,
      pendingRequestsOnly,
      atIso,
    ],
  );

  const boardQuery = useQuery({
    queryKey: queryKeys.roomsBoard(filterParams),
    queryFn: () => fetchRoomsBoard(filterParams),
    enabled: viewMode === "map",
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  });

  const listQuery = useQuery({
    queryKey: queryKeys.roomsList({
      ...filterParams,
      sort,
      limit: LIST_PAGE_SIZE,
      offset: listOffset,
    }),
    queryFn: () =>
      fetchRoomsList({
        ...filterParams,
        sort,
        limit: LIST_PAGE_SIZE,
        offset: listOffset,
      }),
    enabled: viewMode === "list",
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  });

  const hasActiveFilters =
    (viewMode === "list" && sort !== "priority") ||
    Boolean(searchInput.trim()) ||
    floorFilter !== null ||
    statusFilter !== null ||
    cleanerFilter !== null ||
    unassignedOnly ||
    arrivingTodayOnly ||
    overdueOnly ||
    pendingRequestsOnly;

  function resetFilters() {
    setSearchInput("");
    setSort("priority");
    setFloorFilter(null);
    setStatusFilter(null);
    setCleanerFilter(null);
    setUnassignedOnly(false);
    setArrivingTodayOnly(false);
    setOverdueOnly(false);
    setPendingRequestsOnly(false);
    setListOffset(0);
  }

  function handleSelectMetric(metric: OverviewMetricKey) {
    setListOffset(0);
    if (metric === "arriving_today") {
      setArrivingTodayOnly((prev) => !prev);
    } else if (metric === "overdue") {
      setOverdueOnly(!overdueOnly);
      setStatusFilter(null);
    } else {
      setStatusFilter(statusFilter === "dirty" ? null : "dirty");
      setOverdueOnly(false);
    }
  }

  const advancedCount = [
    statusFilter && statusFilter !== "dirty",
    cleanerFilter,
    unassignedOnly,
    pendingRequestsOnly,
    viewMode === "list" && sort !== "priority",
  ].filter(Boolean).length;

  function openRoom(room: RoomTile) {
    setSelectedRoomId(room.id);
    setSelectedRoomMeta({ number: room.number, floor: room.floor, roomType: room.room_type });
  }

  const activeQuery = viewMode === "map" ? boardQuery : listQuery;
  const activeCount = activeQuery.data?.total;
  const results = viewMode === "map" ? boardQuery.data?.rooms : listQuery.data?.items;
  const waitingForResults =
    debouncedSearch !== searchInput || activeQuery.isPending || activeQuery.isPlaceholderData;

  // Enter may arrive before the debounced query, especially on a phone.
  useEffect(() => {
    if (!openExactMatch || waitingForResults) return;
    setOpenExactMatch(false);
    const exact = results?.find((room) => room.number === searchInput.trim());
    if (exact) openRoom(exact);
  }, [openExactMatch, waitingForResults, results, searchInput]);

  return (
    <AppShell
      onResetComplete={() => {
        setSelectedRoomId(null);
        resetFilters();
      }}
    >
      <div className="space-y-4">
        {/* Page Header + View Mode Toggle */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-xl font-semibold tracking-tight text-zinc-900">
            Rooms
            <span className="ml-2 text-sm font-normal tabular-nums text-zinc-500">
              {overview?.total_rooms}
            </span>
          </h1>

          <div
            className="inline-flex rounded-xl border border-[#E6E4DE] bg-white p-1"
            role="group"
            aria-label="Room view mode"
          >
            <button
              type="button"
              onClick={() => setViewMode("map")}
              aria-pressed={viewMode === "map"}
              className={cn(
                "inline-flex min-h-11 items-center gap-1.5 rounded-lg px-2.5 sm:min-h-9 text-xs font-medium transition-colors",
                viewMode === "map" ? "bg-[#18181B] text-white" : "text-zinc-600 hover:text-zinc-900",
              )}
            >
              <LayoutGrid className="h-3.5 w-3.5" aria-hidden="true" />
              Floor map
            </button>
            <button
              type="button"
              onClick={() => {
                setViewMode("list");
                setListOffset(0);
              }}
              aria-pressed={viewMode === "list"}
              className={cn(
                "inline-flex min-h-11 items-center gap-1.5 rounded-lg px-2.5 sm:min-h-9 text-xs font-medium transition-colors",
                viewMode === "list" ? "bg-[#18181B] text-white" : "text-zinc-600 hover:text-zinc-900",
              )}
            >
              <List className="h-3.5 w-3.5" aria-hidden="true" />
              List
            </button>
          </div>
        </div>

        <section aria-label="Room filters" className="space-y-3">
          <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
            <HotelOverviewBar
              overview={overview}
              activeStates={{
                dirty: statusFilter === "dirty",
                arriving_today: arrivingTodayOnly,
                overdue: overdueOnly,
              }}
              onSelectMetric={handleSelectMetric}
            />

            <div className="flex items-center gap-2">
              <div className="relative min-w-0 flex-1 xl:w-60">
                <Search className="pointer-events-none absolute top-3.5 left-3 h-4 w-4 text-zinc-400" />
                <input
                  type="search"
                  aria-label="Search room number or type"
                  placeholder="Find room"
                  maxLength={64}
                  onKeyDown={(event) => {
                    if (event.key !== "Enter" || event.nativeEvent.isComposing) return;
                    event.preventDefault();
                    setOpenExactMatch(true);
                  }}
                  onBlur={() => setOpenExactMatch(false)}
                  value={searchInput}
                  onChange={(e) => {
                    setOpenExactMatch(false);
                    setSearchInput(e.target.value);
                    setListOffset(0);
                  }}
                  className="min-h-11 w-full rounded-lg border border-[#E6E4DE] bg-white pr-2 pl-9 text-sm focus:border-zinc-900"
                />
              </div>
              <select
                aria-label="Filter by floor"
                value={floorFilter ?? ""}
                onChange={(e) => {
                  setFloorFilter(e.target.value ? Number(e.target.value) : null);
                  setListOffset(0);
                }}
                className="min-h-11 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs font-medium sm:px-3"
              >
                <option value="">All floors</option>
                {overview?.floors.map(({ floor }) => (
                  <option key={floor} value={floor}>Floor {floor}</option>
                ))}
              </select>
              <Button
                variant={filtersOpen ? "secondary" : "outline"}
                size="sm"
                aria-expanded={filtersOpen}
                aria-controls="room-filters"
                className="min-h-11 px-2.5"
                onClick={() => setFiltersOpen(!filtersOpen)}
              >
                <SlidersHorizontal className="h-4 w-4" aria-hidden="true" />
                Filters{advancedCount > 0 ? ` (${advancedCount})` : ""}
              </Button>
            </div>
          </div>

          {filtersOpen && (
            <div
              id="room-filters"
              className="grid grid-cols-2 gap-2 rounded-xl border border-[#E6E4DE] bg-white p-3 text-xs sm:flex sm:flex-wrap sm:items-center"
            >
              <select
                aria-label="Filter by room status"
                value={statusFilter ?? ""}
                onChange={(e) => {
                  setStatusFilter((e.target.value || null) as RoomStatus | null);
                  setOverdueOnly(false);
                  setListOffset(0);
                }}
                className="min-h-11 min-w-0 rounded-lg border border-[#E6E4DE] px-2"
              >
                <option value="">All statuses</option>
                <option value="occupied">Occupied ({overview?.occupied_rooms})</option>
                <option value="dirty">Dirty ({overview?.dirty_rooms})</option>
                <option value="ready">Ready ({overview?.ready_rooms})</option>
              </select>
              <select
                aria-label="Filter by cleaner"
                value={cleanerFilter ?? ""}
                onChange={(e) => {
                  setCleanerFilter(e.target.value ? Number(e.target.value) : null);
                  setUnassignedOnly(false);
                  setListOffset(0);
                }}
                className="min-h-11 min-w-0 rounded-lg border border-[#E6E4DE] px-2"
              >
                <option value="">All cleaners</option>
                {cleaners.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
              {viewMode === "list" && (
                <select
                  aria-label="Sort rooms"
                  value={sort}
                  onChange={(e) => {
                    setSort(e.target.value as RoomSort);
                    setListOffset(0);
                  }}
                  className="col-span-2 min-h-11 rounded-lg border border-[#E6E4DE] px-2"
                >
                  <option value="priority">Sort: Operational priority</option>
                  <option value="room_asc">Sort: Room number</option>
                  <option value="status">Sort: Room status</option>
                  <option value="arrival_asc">Sort: Expected arrival</option>
                </select>
              )}
              <FilterChip
                active={unassignedOnly}
                onClick={() => {
                  setUnassignedOnly(!unassignedOnly);
                  setCleanerFilter(null);
                  setListOffset(0);
                }}
              >
                Unassigned
              </FilterChip>
              <FilterChip
                active={pendingRequestsOnly}
                onClick={() => {
                  setPendingRequestsOnly(!pendingRequestsOnly);
                  setListOffset(0);
                }}
              >
                Pending requests
              </FilterChip>
            </div>
          )}
          {hasActiveFilters && activeCount !== 0 && (
            <div className="flex items-center justify-between text-xs text-zinc-600">
              <span role="status">
                {waitingForResults ? "Updating…" : `${activeCount ?? "—"} matching ${activeCount === 1 ? "room" : "rooms"}`}
              </span>
              <button type="button" onClick={resetFilters} className="min-h-9 font-medium underline">
                Reset filters
              </button>
            </div>
          )}
        </section>

        {/* Main Content Area */}
        {activeQuery.isError && !activeQuery.data ? (
          <div
            role="alert"
            className="mx-auto max-w-lg rounded-2xl border border-red-200 bg-white p-6 text-center"
          >
            <AlertCircle className="mx-auto h-6 w-6 text-red-700" />
            <h2 className="mt-2 text-sm font-semibold text-zinc-900">Unable to load rooms</h2>
            <p className="mt-1 text-xs text-zinc-600">
              {activeQuery.error instanceof ApiError
                ? activeQuery.error.message
                : "Please check your connection and try again."}
            </p>
            <Button className="mt-4" size="md" onClick={() => void activeQuery.refetch()}>
              Try again
            </Button>
          </div>
        ) : activeQuery.isPending ? (
          <div className="space-y-3">
            {Array.from({ length: 4 }).map((_, i) => (
              <div
                key={i}
                className="h-28 animate-pulse rounded-xl border border-[#E6E4DE] bg-white"
              />
            ))}
          </div>
        ) : viewMode === "map" ? (
          boardQuery.data && boardQuery.data.rooms.length > 0 ? (
            <RoomFloorMap
              rooms={boardQuery.data.rooms}
              floors={boardQuery.data.floors}
              key={debouncedSearch + ":" + floorFilter}
              search={debouncedSearch}
              onSelectRoom={openRoom}
            />
          ) : (
            <EmptyRoomsState onReset={resetFilters} />
          )
        ) : listQuery.data && listQuery.data.items.length > 0 ? (
          <RoomListTable
            items={listQuery.data.items}
            total={listQuery.data.total}
            limit={listQuery.data.limit}
            offset={listQuery.data.offset}
            now={now}
            onPageChange={setListOffset}
            onSelectRoom={openRoom}
          />
        ) : (
          <EmptyRoomsState onReset={resetFilters} />
        )}
      </div>

      <RoomDetailSheet
        roomId={selectedRoomId}
        roomLabel={selectedRoomMeta}
        cleaners={cleaners}
        open={selectedRoomId !== null}
        onOpenChange={(open) => {
          if (!open) setSelectedRoomId(null);
        }}
      />
    </AppShell>
  );
}

function FilterChip({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "inline-flex min-h-11 items-center justify-center rounded-lg border px-2 text-xs font-medium transition-colors",
        active
          ? "border-[#18181B] bg-[#18181B] text-white"
          : "border-[#E6E4DE] bg-[#FAF9F7] text-zinc-700 hover:bg-[#F3F1ED]",
      )}
    >
      {children}
    </button>
  );
}

function EmptyRoomsState({ onReset }: { onReset: () => void }) {
  return (
    <div className="mx-auto max-w-md rounded-2xl border border-[#E6E4DE] bg-white p-6 text-center">
      <p className="text-sm font-medium text-zinc-900">No rooms match the selected filters</p>
      <p className="mt-1 text-xs text-zinc-500">
        Try clearing or adjusting your floor, status, or search filters.
      </p>
      <Button variant="secondary" size="sm" className="mt-4" onClick={onReset}>
        Reset filters
      </Button>
    </div>
  );
}
