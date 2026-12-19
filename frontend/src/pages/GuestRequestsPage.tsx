import { useQuery } from "@tanstack/react-query";
import { AlertCircle, Inbox, RotateCcw, Search } from "lucide-react";
import { useState } from "react";

import { AppShell } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { RequestReviewCard } from "@/features/inbox/RequestReviewCard";
import { RoomDetailSheet } from "@/features/rooms/RoomDetailSheet";
import { ApiError, fetchCleaners, fetchGuestRequests } from "@/lib/api";
import { useHotelClock } from "@/lib/clock-context";
import { queryKeys } from "@/lib/queries";
import { useDebouncedValue } from "@/lib/use-debounce";
import { cn } from "@/lib/utils";

type InboxFilter = "attention" | "processed" | "resolved" | "all";

const FILTER_TABS: { key: InboxFilter; label: string }[] = [
  { key: "attention", label: "Needs attention" },
  { key: "processed", label: "Processed" },
  { key: "resolved", label: "Resolved" },
  { key: "all", label: "All" },
];
const PAGE_SIZE = 25;

export function GuestRequestsPage() {
  const { now } = useHotelClock();
  const [filter, setFilter] = useState<InboxFilter>("attention");
  const [floorFilter, setFloorFilter] = useState<number | null>(null);
  const [searchInput, setSearchInput] = useState("");
  const debouncedSearch = useDebouncedValue(searchInput, 250);
  const [offset, setOffset] = useState(0);

  const [activeRoomId, setActiveRoomId] = useState<number | null>(null);
  const [activeRoomMeta, setActiveRoomMeta] = useState<{
    number: string;
    floor: number;
    roomType: string;
  } | null>(null);

  const cleanersQuery = useQuery({
    queryKey: queryKeys.cleaners,
    queryFn: fetchCleaners,
    staleTime: 60_000,
  });

  const requestsQuery = useQuery({
    queryKey: queryKeys.guestRequests(filter, offset, floorFilter, debouncedSearch),
    queryFn: () =>
      fetchGuestRequests(filter, PAGE_SIZE, offset, {
        floor: floorFilter,
        search: debouncedSearch,
      }),
    refetchInterval: offset === 0 ? 15_000 : false,
  });

  const requests = requestsQuery.data?.items ?? [];
  const total = requestsQuery.data?.total ?? 0;
  const start = total === 0 ? 0 : offset + 1;
  const end = Math.min(offset + requests.length, total);
  const hasMore = offset + requests.length < total;
  const hasFilters = floorFilter !== null || Boolean(searchInput.trim());

  function resetFilters() {
    setFloorFilter(null);
    setSearchInput("");
    setOffset(0);
  }

  return (
    <AppShell
      onResetComplete={() => {
        setActiveRoomId(null);
        resetFilters();
      }}
    >
      <div className="space-y-4">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-zinc-900">
            Guest Requests & Review Inbox
          </h1>
          <p className="text-xs text-zinc-500">
            Inspect AI-extracted requests and review ambiguous, out-of-scope, or interrupted guest
            messages before tasks hit the board
          </p>
        </div>

        {/* Status Tabs + Search + Floor */}
        <div className="space-y-2.5 rounded-xl border border-[#E6E4DE] bg-white p-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {FILTER_TABS.map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => {
                  setFilter(tab.key);
                  setOffset(0);
                }}
                className={cn(
                  "min-h-9 shrink-0 rounded-lg px-3 text-xs font-medium transition-colors",
                  filter === tab.key
                    ? "bg-[#18181B] text-white"
                    : "bg-[#F3F1ED] text-zinc-700 hover:bg-[#E7E4DD]",
                )}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <div className="relative sm:col-span-2">
              <Search
                className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-zinc-400"
                aria-hidden="true"
              />
              <input
                type="search"
                aria-label="Search guest requests"
                placeholder="Search room # or guest message…"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setOffset(0);
                }}
                className="min-h-10 w-full rounded-lg border border-[#E6E4DE] bg-[#FAF9F7] pr-3 pl-9 text-xs text-zinc-900 placeholder:text-zinc-400 focus:border-zinc-900 focus:bg-white focus:outline-none"
              />
            </div>

            <div className="flex gap-2">
              <select
                aria-label="Filter requests by floor"
                value={floorFilter ?? ""}
                onChange={(e) => {
                  setFloorFilter(e.target.value ? Number(e.target.value) : null);
                  setOffset(0);
                }}
                className="min-h-10 flex-1 rounded-lg border border-[#E6E4DE] bg-white px-2.5 text-xs font-medium text-zinc-800"
              >
                <option value="">All floors</option>
                {Array.from({ length: 20 }, (_, i) => i + 1).map((fl) => (
                  <option key={fl} value={fl}>
                    Floor {fl}
                  </option>
                ))}
              </select>

              {hasFilters ? (
                <Button size="sm" variant="outline" className="min-h-10" onClick={resetFilters}>
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              ) : null}
            </div>
          </div>
        </div>

        {requestsQuery.isError ? (
          <div
            role="alert"
            className="rounded-2xl border border-red-200 bg-white p-6 text-center"
          >
            <AlertCircle className="mx-auto h-6 w-6 text-red-700" />
            <p className="mt-2 text-sm font-semibold text-zinc-900">Unable to load guest requests</p>
            <p className="mt-1 text-xs text-zinc-600">
              {requestsQuery.error instanceof ApiError
                ? requestsQuery.error.message
                : "Please check your connection and try again."}
            </p>
            <Button className="mt-4" size="sm" onClick={() => void requestsQuery.refetch()}>
              Try again
            </Button>
          </div>
        ) : requestsQuery.isPending ? (
          <div className="space-y-3">
            <div className="h-36 animate-pulse rounded-2xl border border-[#E6E4DE] bg-white" />
            <div className="h-36 animate-pulse rounded-2xl border border-[#E6E4DE] bg-white" />
          </div>
        ) : requests.length === 0 ? (
          <div className="rounded-2xl border border-[#E6E4DE] bg-white p-8 text-center">
            <Inbox className="mx-auto h-6 w-6 text-zinc-400" />
            <p className="mt-2 text-sm font-medium text-zinc-900">
              {filter === "attention"
                ? "No requests waiting for review"
                : "No guest requests match this filter"}
            </p>
            <p className="mt-1 text-xs text-zinc-500">
              Messages submitted via the Guest demo portal appear here automatically.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {requests.map((req) => (
              <RequestReviewCard
                key={`${req.id}-${req.status}-${req.processed_at ?? "pending"}`}
                request={req}
                now={now}
                onInspectRoom={(roomId, number, floor, roomType) => {
                  setActiveRoomId(roomId);
                  setActiveRoomMeta({ number, floor, roomType });
                }}
              />
            ))}
          </div>
        )}

        {total > 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E6E4DE] bg-white px-3.5 py-2.5 text-xs">
            <span className="tabular-nums text-zinc-600">
              Showing <span className="font-semibold text-zinc-900">{start}–{end}</span> of{" "}
              <span className="font-semibold text-zinc-900">{total}</span> requests
            </span>
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              >
                Previous
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={!hasMore}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Next
              </Button>
            </div>
          </div>
        ) : null}
      </div>

      <RoomDetailSheet
        roomId={activeRoomId}
        roomLabel={activeRoomMeta}
        cleaners={cleanersQuery.data ?? []}
        open={activeRoomId !== null}
        onOpenChange={(open) => {
          if (!open) setActiveRoomId(null);
        }}
      />
    </AppShell>
  );
}
