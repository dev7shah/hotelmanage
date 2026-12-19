import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  Ban,
  Check,
  CheckCircle2,
  Clock,
  ExternalLink,
  SlidersHorizontal,
  Search,
  Sparkles,
  Users,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { AppShell } from "@/components/AppShell";
import { PriorityBadge, Tag } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { RoomDetailSheet } from "@/features/rooms/RoomDetailSheet";
import {
  ApiError,
  assignTaskCleaner,
  bulkAssignTasks,
  completeTask,
  fetchCleaners,
  fetchTasksPage,
} from "@/lib/api";
import { useHotelClock } from "@/lib/clock-context";
import {
  formatRelativeAge,
  getDueTiming,
  isPreferenceCurrent,
} from "@/lib/hotel-time";
import { invalidateOperationalQueries, queryKeys } from "@/lib/queries";
import { useDebouncedValue } from "@/lib/use-debounce";
import { cn } from "@/lib/utils";
import type {
  Cleaner,
  PriorityLevel,
  TaskBoardItem,
  TaskStatus,
  TaskType,
} from "@/types/api";

const PAGE_SIZE = 25;
const MY_WORK_STORAGE_KEY = "butler.my-work-cleaner-id";

type TaskSort = "priority" | "deadline_asc" | "created_asc" | "created_desc" | "room_asc";

function readStoredCleanerId(): number | null {
  try {
    const raw = window.sessionStorage.getItem(MY_WORK_STORAGE_KEY);
    if (!raw) return null;
    const n = Number(raw);
    return Number.isInteger(n) && n > 0 ? n : null;
  } catch {
    return null;
  }
}

export function TasksPage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const { now, atIso, hotelFormatters } = useHotelClock();

  const initialCleaner = searchParams.get("cleaner_id");
  const initialFloor = searchParams.get("floor");
  const initialUnassigned = searchParams.get("unassigned") === "true";
  const initialStatus = searchParams.get("status") as TaskStatus | "all" | null;
  const initialPriority = searchParams.get("priority") as PriorityLevel | null;

  const [statusFilter, setStatusFilter] = useState<TaskStatus | "all">(initialStatus ?? "pending");
  const [typeFilter, setTypeFilter] = useState<TaskType | null>(null);
  const [floorFilter, setFloorFilter] = useState<number | null>(
    initialFloor ? Number(initialFloor) : null,
  );
  const [cleanerFilter, setCleanerFilter] = useState<number | null>(
    initialCleaner ? Number(initialCleaner) : null,
  );
  const [unassignedOnly, setUnassignedOnly] = useState(initialUnassigned);
  const [priorityFilter, setPriorityFilter] = useState<PriorityLevel | null>(initialPriority);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [searchInput, setSearchInput] = useState("");
  const debouncedSearch = useDebouncedValue(searchInput, 250);
  const [sort, setSort] = useState<TaskSort>("priority");
  const [offset, setOffset] = useState(0);

  const [myWorkEnabled, setMyWorkEnabled] = useState(false);
  const [myCleanerId, setMyCleanerId] = useState<number | null>(readStoredCleanerId);

  const [selectedTaskIds, setSelectedTaskIds] = useState<number[]>([]);
  const [bulkCleanerValue, setBulkCleanerValue] = useState<string>("");
  const [feedback, setFeedback] = useState<{ kind: "success" | "error"; text: string } | null>(
    null,
  );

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
  const cleaners = cleanersQuery.data ?? [];

  useEffect(() => {
    if (cleaners.length > 0 && !cleaners.some((cleaner) => cleaner.id === myCleanerId)) {
      setMyCleanerId(cleaners[0].id);
    }
  }, [cleaners, myCleanerId]);

  const effectiveCleanerId = myWorkEnabled ? myCleanerId : cleanerFilter;
  const effectiveUnassigned = myWorkEnabled ? false : unassignedOnly;

  const taskParams = useMemo(
    () => ({
      status: statusFilter,
      type: typeFilter,
      floor: floorFilter,
      cleanerId: effectiveCleanerId,
      unassigned: effectiveUnassigned,
      priority: priorityFilter,
      search: debouncedSearch,
      sort,
      at: atIso,
      limit: PAGE_SIZE,
      offset,
    }),
    [
      statusFilter,
      typeFilter,
      floorFilter,
      effectiveCleanerId,
      effectiveUnassigned,
      priorityFilter,
      debouncedSearch,
      sort,
      atIso,
      offset,
    ],
  );

  const tasksQuery = useQuery({
    queryKey: queryKeys.tasks(taskParams),
    queryFn: () => fetchTasksPage(taskParams),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  });

  const items = tasksQuery.data?.items ?? [];
  const total = tasksQuery.data?.total ?? 0;
  const summary = tasksQuery.data?.summary;

  const eligiblePagePendingIds = useMemo(
    () => items.filter((t) => t.status === "pending").map((t) => t.id),
    [items],
  );

  // Keep selection strictly scoped to eligible pending tasks visible on the current page.
  useEffect(() => {
    setSelectedTaskIds((prev) => {
      const eligibleSet = new Set(eligiblePagePendingIds);
      const next = prev.filter((id) => eligibleSet.has(id));
      return next.length === prev.length ? prev : next;
    });
  }, [eligiblePagePendingIds]);

  const allPageSelected =
    eligiblePagePendingIds.length > 0 &&
    eligiblePagePendingIds.every((id) => selectedTaskIds.includes(id));

  const assignMutation = useMutation({
    mutationFn: ({ taskId, cleanerId }: { taskId: number; cleanerId: number | null }) =>
      assignTaskCleaner(taskId, cleanerId),
    onSuccess: async (updated) => {
      setFeedback({
        kind: "success",
        text: updated.assigned_cleaner_name
          ? `Assigned task to ${updated.assigned_cleaner_name}.`
          : "Cleaner unassigned from task.",
      });
      await invalidateOperationalQueries(queryClient, updated.room_id);
    },
    onError: (err) => {
      setFeedback({
        kind: "error",
        text: err instanceof ApiError ? err.message : "Could not update task assignment.",
      });
      void invalidateOperationalQueries(queryClient);
    },
  });

  const bulkMutation = useMutation({
    mutationFn: (payload: { task_ids: number[]; cleaner_id: number | null }) =>
      bulkAssignTasks(payload),
    onSuccess: async (res) => {
      setSelectedTaskIds([]);
      setFeedback({
        kind: "success",
        text: res.cleaner
          ? `Assigned ${res.updated_count} task${res.updated_count === 1 ? "" : "s"} to ${res.cleaner.name}.`
          : `Unassigned ${res.updated_count} task${res.updated_count === 1 ? "" : "s"}.`,
      });
      await invalidateOperationalQueries(queryClient);
    },
    onError: (err) => {
      setFeedback({
        kind: "error",
        text: err instanceof ApiError ? err.message : "Bulk assignment failed.",
      });
      void invalidateOperationalQueries(queryClient);
    },
  });

  const completeMutation = useMutation({
    mutationFn: (taskId: number) => completeTask(taskId),
    onSuccess: async (res) => {
      setSelectedTaskIds((prev) => prev.filter((id) => id !== res.task.id));
      setFeedback({
        kind: "success",
        text:
          res.task.type === "turnover_cleaning"
            ? `Room ${res.room_number} turnover completed and room marked Ready.`
            : `Completed "${res.task.description}" for Room ${res.room_number} (status unchanged: ${res.room_status}).`,
      });
      await invalidateOperationalQueries(queryClient, res.task.room_id);
    },
    onError: (err) => {
      setFeedback({
        kind: "error",
        text: err instanceof ApiError ? err.message : "Could not complete task.",
      });
      void invalidateOperationalQueries(queryClient);
    },
  });

  const isMutating =
    assignMutation.isPending || bulkMutation.isPending || completeMutation.isPending;

  const hasActiveFilters =
    sort !== "priority" ||
    statusFilter !== "pending" ||
    typeFilter !== null ||
    floorFilter !== null ||
    cleanerFilter !== null ||
    unassignedOnly ||
    priorityFilter !== null ||
    Boolean(searchInput.trim()) ||
    myWorkEnabled;

  function resetFilters() {
    setStatusFilter("pending");
    setTypeFilter(null);
    setFloorFilter(null);
    setCleanerFilter(null);
    setUnassignedOnly(false);
    setPriorityFilter(null);
    setSearchInput("");
    setMyWorkEnabled(false);
    setSort("priority");
    setOffset(0);
    setSelectedTaskIds([]);
    if (searchParams.toString()) setSearchParams({});
  }

  function toggleTaskSelection(taskId: number) {
    setSelectedTaskIds((prev) =>
      prev.includes(taskId) ? prev.filter((id) => id !== taskId) : [...prev, taskId],
    );
  }

  function toggleSelectAllPage() {
    if (allPageSelected) {
      setSelectedTaskIds([]);
    } else {
      setSelectedTaskIds(eligiblePagePendingIds);
    }
  }

  function handleBulkAssign() {
    if (selectedTaskIds.length === 0) return;
    if (bulkCleanerValue === "") {
      setFeedback({
        kind: "error",
        text: "Choose a cleaner (or Unassign) before applying bulk assignment.",
      });
      return;
    }
    const targetCleanerId = bulkCleanerValue === "unassign" ? null : Number(bulkCleanerValue);
    bulkMutation.mutate({
      task_ids: selectedTaskIds,
      cleaner_id: targetCleanerId,
    });
  }

  function setStoredCleaner(id: number) {
    setMyCleanerId(id);
    try {
      window.sessionStorage.setItem(MY_WORK_STORAGE_KEY, String(id));
    } catch {
      // Ignore storage errors
    }
  }

  const advancedCount = [
    typeFilter,
    floorFilter,
    cleanerFilter,
    statusFilter !== "pending",
    priorityFilter && priorityFilter !== "urgent",
    sort !== "priority",
  ].filter(Boolean).length;

  const queues = [
    { label: "All pending", count: summary?.total_pending, active: !priorityFilter && !unassignedOnly && !myWorkEnabled && !cleanerFilter },
    { label: "Urgent", count: summary?.urgent, active: priorityFilter === "urgent" },
    { label: "Unassigned", count: summary?.unassigned, active: unassignedOnly },
    { label: "My Work", count: null, active: myWorkEnabled },
  ] as const;

  function selectQueue(label: typeof queues[number]["label"]) {
    if (label === "All pending") {
      resetFilters();
      return;
    }
    setStatusFilter("pending");
    setPriorityFilter(label === "Urgent" ? "urgent" : null);
    setUnassignedOnly(label === "Unassigned");
    setMyWorkEnabled(label === "My Work");
    setCleanerFilter(null);
    setSelectedTaskIds([]);
    setOffset(0);
  }

  const start = total === 0 ? 0 : offset + 1;
  const end = Math.min(offset + items.length, total);

  return (
    <AppShell
      onResetComplete={() => {
        setActiveRoomId(null);
        resetFilters();
        setFeedback(null);
      }}
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-xl font-semibold tracking-tight text-zinc-900">Tasks</h1>
          {summary && (
            <span className="text-xs tabular-nums text-zinc-500">
              {summary.assigned} assigned · {summary.completed_today} completed today
            </span>
          )}
        </div>

        <section aria-label="Task filters" className="space-y-3">
          <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
            <div
              role="group"
              aria-label="Task queues"
              className="flex rounded-xl border border-[#E6E4DE] bg-white p-1 text-xs"
            >
              {queues.map(({ label, count, active }) => (
                <button
                  type="button"
                  key={label}
                  aria-pressed={statusFilter === "pending" && active}
                  disabled={label === "My Work" && !myCleanerId}
                  onClick={() => selectQueue(label)}
                  className={cn(
                    "flex min-h-11 flex-1 flex-col items-center justify-center gap-0.5 rounded-lg px-1 font-medium whitespace-nowrap disabled:opacity-50 sm:min-h-9 sm:flex-row sm:gap-2 sm:px-3",
                    statusFilter === "pending" && active
                      ? "bg-zinc-900 text-white"
                      : "text-zinc-600 hover:bg-[#F3F1ED]",
                  )}
                >
                  {label}
                  {count !== null && (
                    <span className="font-semibold tabular-nums">{count ?? "—"}</span>
                  )}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <div className="relative min-w-0 flex-1 xl:w-64">
                <Search className="pointer-events-none absolute top-3.5 left-3 h-4 w-4 text-zinc-400" />
                <input
                  type="search"
                  aria-label="Search tasks by room or description"
                  placeholder="Find room or task"
                  value={searchInput}
                  onChange={(e) => {
                    setSearchInput(e.target.value);
                    setOffset(0);
                  }}
                  className="min-h-11 w-full rounded-lg border border-[#E6E4DE] bg-white pr-2 pl-9 text-sm focus:border-zinc-900"
                />
              </div>
              <Button
                variant={filtersOpen ? "secondary" : "outline"}
                size="sm"
                aria-expanded={filtersOpen}
                aria-controls="task-filters"
                className="min-h-11"
                onClick={() => setFiltersOpen(!filtersOpen)}
              >
                <SlidersHorizontal className="h-4 w-4" aria-hidden="true" />
                Filters{advancedCount > 0 ? ` (${advancedCount})` : ""}
              </Button>
            </div>
          </div>
          {myWorkEnabled && (
            <label className="flex items-center gap-2 text-xs font-medium text-zinc-600">
              My Work
              <select
                aria-label="Select cleaner for My Work view"
                value={myCleanerId ?? ""}
                onChange={(e) => {
                  setStoredCleaner(Number(e.target.value));
                  setSelectedTaskIds([]);
                  setOffset(0);
                }}
                className="min-h-11 rounded-lg border border-[#E6E4DE] bg-white px-3 text-sm text-zinc-900"
              >
                {cleaners.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
            </label>
          )}

          {filtersOpen && (
            <div
              id="task-filters"
              className="grid grid-cols-2 gap-2 rounded-xl border border-[#E6E4DE] bg-white p-3 sm:grid-cols-3 xl:grid-cols-6"
            >
              <select
                aria-label="Filter by task type"
                value={typeFilter ?? ""}
                onChange={(e) => {
                  setTypeFilter((e.target.value || null) as TaskType | null);
                  setOffset(0);
                }}
                className="min-h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs text-zinc-800 disabled:opacity-50"
              >
                <option value="">All types</option>
                <option value="turnover_cleaning">Turnover cleaning</option>
                <option value="stayover_cleaning">Stayover cleaning</option>
                <option value="amenity_delivery">Amenity delivery</option>
                <option value="other_housekeeping">Other housekeeping</option>
              </select>

              <select
                aria-label="Filter by floor"
                value={floorFilter ?? ""}
                onChange={(e) => {
                  setFloorFilter(e.target.value ? Number(e.target.value) : null);
                  setOffset(0);
                }}
                className="min-h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs text-zinc-800 disabled:opacity-50"
              >
                <option value="">All floors</option>
                {Array.from({ length: 20 }, (_, i) => i + 1).map((fl) => (
                  <option key={fl} value={fl}>
                    Floor {fl}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filter by task status"
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value as TaskStatus | "all");
                  setPriorityFilter(null);
                  setUnassignedOnly(false);
                  setMyWorkEnabled(false);
                  setOffset(0);
                  setSelectedTaskIds([]);
                }}
                className="min-h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs text-zinc-800 disabled:opacity-50"
              >
                <option value="pending">Status: Pending</option>
                <option value="completed">Status: Completed</option>
                <option value="cancelled">Status: Cancelled</option>
                <option value="all">Status: All</option>
              </select>

              <select
                aria-label="Sort tasks"
                value={sort}
                onChange={(e) => {
                  setSort(e.target.value as TaskSort);
                  setOffset(0);
                }}
                className="min-h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs text-zinc-800 disabled:opacity-50"
              >
                <option value="priority">Sort: Priority order</option>
                <option value="deadline_asc">Sort: Earliest deadline</option>
                <option value="created_asc">Sort: Oldest created</option>
                <option value="created_desc">Sort: Newest created</option>
                <option value="room_asc">Sort: Room number</option>
              </select>
              <select
                aria-label="Filter by priority"
                value={priorityFilter ?? ""}
                onChange={(e) => {
                  setPriorityFilter((e.target.value || null) as PriorityLevel | null);
                  setOffset(0);
                }}
                className="min-h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs text-zinc-800 disabled:opacity-50"
              >
                <option value="">All priorities</option>
                <option value="urgent">Urgent (Overdue / &lt;1h)</option>
                <option value="high">High (Service / Today)</option>
                <option value="normal">Normal (Stayover / Future)</option>
                <option value="low">Routine (Unscheduled)</option>
              </select>

              <select
                aria-label="Filter by assigned cleaner"
                disabled={myWorkEnabled}
                value={cleanerFilter ?? ""}
                onChange={(e) => {
                  setCleanerFilter(e.target.value ? Number(e.target.value) : null);
                  setUnassignedOnly(false);
                  setOffset(0);
                }}
                className="min-h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs text-zinc-800 disabled:opacity-50"
              >
                <option value="">All cleaners</option>
                {cleaners.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
          )}
          {hasActiveFilters && total > 0 && (
            <div className="flex items-center justify-between text-xs text-zinc-600">
              <span role="status">
                {tasksQuery.isPlaceholderData ? "Updating…" : `${total} matching tasks`}
                {cleanerFilter && ` · ${cleaners.find((cleaner) => cleaner.id === cleanerFilter)?.name ?? "Selected cleaner"}`}
              </span>
              <button type="button" onClick={resetFilters} className="min-h-9 font-medium underline">
                Reset filters
              </button>
            </div>
          )}
        </section>

        {/* Feedback Banner */}
        {feedback ? (
          <div
            role={feedback.kind === "error" ? "alert" : "status"}
            className={cn(
              "flex items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-xs",
              feedback.kind === "error"
                ? "border-red-200 bg-red-50 text-red-800"
                : "border-emerald-200 bg-emerald-50 text-emerald-900",
            )}
          >
            <span className="flex items-center gap-2 font-medium">
              {feedback.kind === "error" ? (
                <AlertCircle className="h-4 w-4 shrink-0" />
              ) : (
                <CheckCircle2 className="h-4 w-4 shrink-0" />
              )}
              {feedback.text}
            </span>
            <button
              type="button"
              onClick={() => setFeedback(null)}
              className="text-[11px] font-semibold underline"
            >
              Dismiss
            </button>
          </div>
        ) : null}

        {/* Bulk Assignment Toolbar (explicitly scoped to eligible pending tasks on current page) */}
        {selectedTaskIds.length > 0 && !tasksQuery.isPlaceholderData ? (
          <section
            aria-label="Bulk task assignment"
            className="sticky top-16 z-10 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E6E4DE] bg-white px-3 py-2 text-xs shadow-sm"
          >
            <div className="flex flex-wrap items-center gap-3">
              <label className="inline-flex min-h-10 cursor-pointer items-center gap-2 font-medium text-zinc-800 xl:hidden">
                <input
                  type="checkbox"
                  checked={allPageSelected}
                  disabled={isMutating}
                  onChange={toggleSelectAllPage}
                  className="h-4 w-4 rounded border-zinc-300 accent-[#18181B]"
                />
                <span>Select page ({eligiblePagePendingIds.length})</span>
              </label>

              <span className="rounded-md bg-[#18181B] px-2 py-0.5 font-semibold tabular-nums text-white">
                {selectedTaskIds.length} selected
              </span>
            </div>

            <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
              <select
                aria-label="Select cleaner for bulk assignment"
                value={bulkCleanerValue}
                disabled={isMutating}
                onChange={(e) => setBulkCleanerValue(e.target.value)}
                className="min-h-11 min-w-0 flex-1 rounded-lg border border-[#E6E4DE] bg-[#FAF9F7] px-2 text-xs font-medium text-zinc-900 sm:min-h-9 sm:flex-initial"
              >
                <option value="">Choose cleaner…</option>
                <option value="unassign">Unassign cleaner</option>
                {cleaners.map((c) => (
                  <option key={c.id} value={String(c.id)}>
                    {c.name}
                  </option>
                ))}
              </select>
              <Button
                size="sm"
                variant="primary"
                disabled={isMutating || !bulkCleanerValue}
                onClick={handleBulkAssign}
              >
                <Users className="h-3.5 w-3.5" aria-hidden="true" />
                {bulkMutation.isPending
                  ? "Assigning..."
                  : bulkCleanerValue === "unassign" ? "Unassign" : "Assign"}
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={isMutating}
                onClick={() => setSelectedTaskIds([])}
              >
                Clear
              </Button>
            </div>
          </section>
        ) : null}

        {/* Task List Content */}
        {tasksQuery.isError && !tasksQuery.data ? (
          <div
            role="alert"
            className="mx-auto max-w-lg rounded-2xl border border-red-200 bg-white p-6 text-center"
          >
            <AlertCircle className="mx-auto h-6 w-6 text-red-700" />
            <p className="mt-2 text-sm font-semibold text-zinc-900">Unable to load tasks</p>
            <p className="mt-1 text-xs text-zinc-600">
              {tasksQuery.error instanceof ApiError
                ? tasksQuery.error.message
                : "Please check your connection and try again."}
            </p>
            <Button className="mt-4" size="sm" onClick={() => void tasksQuery.refetch()}>
              Try again
            </Button>
          </div>
        ) : tasksQuery.isPending ? (
          <div className="space-y-2.5">
            {Array.from({ length: 5 }).map((_, i) => (
              <div
                key={i}
                className="h-16 animate-pulse rounded-xl border border-[#E6E4DE] bg-white"
              />
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="mx-auto max-w-md rounded-2xl border border-[#E6E4DE] bg-white p-6 text-center">
            <p className="text-sm font-medium text-zinc-900">No tasks match the current filters</p>
            <p className="mt-1 text-xs text-zinc-500">
              Adjust your filters or return to all pending work across the hotel.
            </p>
            {hasActiveFilters ? (
              <Button variant="secondary" size="sm" className="mt-4" onClick={resetFilters}>
                Reset filters
              </Button>
            ) : null}
          </div>
        ) : (
          <>
            {/* Desktop Task Queue Table */}
            <div className="hidden overflow-hidden rounded-xl border border-[#E6E4DE] bg-white xl:block">
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-[#E6E4DE] bg-[#FAF9F7] text-[11px] font-semibold uppercase tracking-wide text-zinc-500">
                      <th className="w-10 px-3 py-2.5">
                        {eligiblePagePendingIds.length > 0 && (
                          <input
                            type="checkbox"
                            aria-label="Select all pending tasks on page"
                            checked={allPageSelected}
                            disabled={isMutating || tasksQuery.isPlaceholderData}
                            onChange={toggleSelectAllPage}
                            className="h-4 w-4 accent-zinc-900"
                          />
                        )}
                      </th>
                      <th className="px-3 py-2.5">Room</th>
                      <th className="px-3 py-2.5">Task</th>
                      <th className="px-3 py-2.5">Priority & due time</th>
                      <th className="px-3 py-2.5">Age / Est.</th>
                      <th className="px-3 py-2.5">Assigned Cleaner</th>
                      <th className="px-3.5 py-2.5 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EFECE6]">
                    {items.map((task) => (
                      <DesktopTaskRow
                        key={task.id}
                        task={task}
                        cleaners={cleaners}
                        now={now}
                        hotelFormatters={hotelFormatters}
                        selected={selectedTaskIds.includes(task.id)}
                        disabled={isMutating || tasksQuery.isPlaceholderData}
                        onToggleSelect={() => toggleTaskSelection(task.id)}
                        onOpenRoom={() => {
                          setActiveRoomId(task.room_id);
                          setActiveRoomMeta({
                            number: task.room_number,
                            floor: task.room_floor,
                            roomType: task.room_type,
                          });
                        }}
                        onAssign={(cleanerId) =>
                          assignMutation.mutate({ taskId: task.id, cleanerId })
                        }
                        onComplete={() => completeMutation.mutate(task.id)}
                      />
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Mobile Vertical Task Cards */}
            <div className="grid gap-3 md:grid-cols-2 xl:hidden">
              {items.map((task) => (
                <MobileTaskCard
                  key={task.id}
                  task={task}
                  cleaners={cleaners}
                  now={now}
                  hotelFormatters={hotelFormatters}
                  selected={selectedTaskIds.includes(task.id)}
                  disabled={isMutating || tasksQuery.isPlaceholderData}
                  onToggleSelect={() => toggleTaskSelection(task.id)}
                  onOpenRoom={() => {
                    setActiveRoomId(task.room_id);
                    setActiveRoomMeta({
                      number: task.room_number,
                      floor: task.room_floor,
                      roomType: task.room_type,
                    });
                  }}
                  onAssign={(cleanerId) =>
                    assignMutation.mutate({ taskId: task.id, cleanerId })
                  }
                  onComplete={() => completeMutation.mutate(task.id)}
                />
              ))}
            </div>

            {/* Pagination Footer */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E6E4DE] bg-white px-3.5 py-2.5 text-xs">
              <span className="tabular-nums text-zinc-600">
                Showing <span className="font-semibold text-zinc-900">{start}–{end}</span> of{" "}
                <span className="font-semibold text-zinc-900">{total}</span> tasks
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
                  disabled={offset + items.length >= total}
                  onClick={() => setOffset(offset + PAGE_SIZE)}
                >
                  Next
                </Button>
              </div>
            </div>
          </>
        )}
      </div>

      <RoomDetailSheet
        roomId={activeRoomId}
        roomLabel={activeRoomMeta}
        cleaners={cleaners}
        open={activeRoomId !== null}
        onOpenChange={(open) => {
          if (!open) setActiveRoomId(null);
        }}
      />
    </AppShell>
  );
}

function TaskPriority({ task, now, hotelFormatters }: {
  task: TaskBoardItem;
  now: number;
  hotelFormatters: ReturnType<typeof useHotelClock>["hotelFormatters"];
}) {
  if (task.status !== "pending") return null;
  if (!task.arrival_deadline) {
    return <PriorityBadge tier={task.priority_tier} reason={task.priority_reason} />;
  }

  const deadline = Date.parse(task.arrival_deadline);
  const remaining = deadline - now;
  const dueTime = hotelFormatters
    ? `${hotelFormatters.date.format(deadline)} ${hotelFormatters.time.format(deadline)}`
    : task.arrival_deadline;
  const timing = getDueTiming(remaining);
  const tone = timing?.urgency === "overdue" ? "red" : timing ? "amber" : "slate";

  return (
    <Tag tone={tone} className="tabular-nums">
      <Clock className="h-3 w-3 shrink-0" aria-hidden="true" />
      <time dateTime={task.arrival_deadline} title={dueTime}>{timing?.label ?? `Due ${dueTime}`}</time>
    </Tag>
  );
}

function DesktopTaskRow({
  task,
  cleaners,
  now,
  hotelFormatters,
  selected,
  disabled,
  onToggleSelect,
  onOpenRoom,
  onAssign,
  onComplete,
}: {
  task: TaskBoardItem;
  cleaners: Cleaner[];
  now: number;
  hotelFormatters: ReturnType<typeof useHotelClock>["hotelFormatters"];
  selected: boolean;
  disabled: boolean;
  onToggleSelect: () => void;
  onOpenRoom: () => void;
  onAssign: (cleanerId: number | null) => void;
  onComplete: () => void;
}) {
  const isPending = task.status === "pending";
  const currentNotes = task.guest_notes.filter((n) => isPreferenceCurrent(n.valid_until, now));

  return (
    <tr className={cn("transition-colors hover:bg-[#FAF9F7]", selected && "bg-amber-50/40")}>
      <td className="px-3 py-3 align-top">
        {isPending ? (
          <input
            type="checkbox"
            aria-label={`Select task for Room ${task.room_number}`}
            checked={selected}
            disabled={disabled}
            onChange={onToggleSelect}
            className="mt-0.5 h-4 w-4 rounded border-zinc-300 accent-[#18181B]"
          />
        ) : null}
      </td>

      <td className="px-3 py-3 align-top whitespace-nowrap">
        <button
          type="button"
          onClick={onOpenRoom}
          className="group inline-flex flex-col items-start text-left"
        >
          <span className="inline-flex items-center gap-1 font-semibold tabular-nums text-zinc-900 group-hover:underline">
            Room {task.room_number}
            <ExternalLink className="h-3 w-3 text-zinc-400" aria-hidden="true" />
          </span>
          <span className="text-[11px] text-zinc-500">
            Fl {task.room_floor} · {task.room_status}
          </span>
        </button>
      </td>

      <td className="max-w-sm px-3 py-3 align-top">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-semibold text-zinc-900 [overflow-wrap:anywhere]">
            {task.quantity ? `${task.quantity}x ` : ""}
            {task.description}
          </span>
        </div>

        {currentNotes.length > 0 ? (
          <div className="mt-1.5 space-y-1">
            {currentNotes.map((note) => (
              <div
                key={note.id}
                className={cn(
                  "flex items-start gap-1.5 rounded-md border px-2 py-1 text-[11px]",
                  note.type === "skip_cleaning"
                    ? "border-rose-200 bg-rose-50 font-medium text-rose-900"
                    : "border-[#EDE9DF] bg-[#FAF8F3] text-zinc-700",
                )}
              >
                {note.type === "skip_cleaning" ? (
                  <Ban className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
                ) : (
                  <Sparkles className="mt-0.5 h-3 w-3 shrink-0 text-purple-700" aria-hidden="true" />
                )}
                <span className="[overflow-wrap:anywhere]">{note.content}</span>
              </div>
            ))}
          </div>
        ) : null}
      </td>

      <td className="px-3 py-3 align-top whitespace-nowrap">
        <TaskPriority task={task} now={now} hotelFormatters={hotelFormatters} />
      </td>

      <td className="px-3 py-3 align-top whitespace-nowrap tabular-nums text-zinc-600">
        <p>{formatRelativeAge(task.created_at, now)}</p>
        {task.estimated_minutes ? (
          <p className="text-[11px] text-zinc-400">Est. {task.estimated_minutes}m</p>
        ) : null}
      </td>

      <td className="px-3 py-3 align-top">
        {isPending ? (
          <select
            aria-label={`Assign cleaner for Room ${task.room_number} task ${task.id}`}
            value={task.assigned_cleaner_id ?? ""}
            disabled={disabled}
            onChange={(e) => onAssign(e.target.value === "" ? null : Number(e.target.value))}
            className="min-h-9 w-40 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs font-medium text-zinc-800 focus:border-zinc-900 focus:outline-none disabled:opacity-50"
          >
            <option value="">Unassigned</option>
            {cleaners.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        ) : (
          <span className="text-zinc-600">{task.assigned_cleaner_name ?? "Unassigned"}</span>
        )}
      </td>

      <td className="px-3.5 py-3 text-right align-top whitespace-nowrap">
        {isPending ? (
          <Button
            size="sm"
            variant={task.type === "turnover_cleaning" ? "success" : "outline"}
            disabled={disabled}
            onClick={onComplete}
          >
            <Check className="h-3.5 w-3.5" aria-hidden="true" />
            {task.type === "turnover_cleaning" ? "Mark cleaned" : "Mark done"}
          </Button>
        ) : (
          <Tag tone={task.status === "completed" ? "emerald" : "neutral"} className="capitalize">
            {task.status}
          </Tag>
        )}
      </td>
    </tr>
  );
}

function MobileTaskCard({
  task,
  cleaners,
  now,
  hotelFormatters,
  selected,
  disabled,
  onToggleSelect,
  onOpenRoom,
  onAssign,
  onComplete,
}: {
  task: TaskBoardItem;
  cleaners: Cleaner[];
  now: number;
  hotelFormatters: ReturnType<typeof useHotelClock>["hotelFormatters"];
  selected: boolean;
  disabled: boolean;
  onToggleSelect: () => void;
  onOpenRoom: () => void;
  onAssign: (cleanerId: number | null) => void;
  onComplete: () => void;
}) {
  const isPending = task.status === "pending";
  const currentNotes = task.guest_notes.filter((n) => isPreferenceCurrent(n.valid_until, now));

  return (
    <article
      className={cn(
        "space-y-2 rounded-xl border border-[#E6E4DE] bg-white px-3.5 pt-1.5 pb-3.5",
        selected && "border-zinc-900 ring-1 ring-zinc-900",
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-x-2">
        <div className="flex items-center">
          {isPending && (
            <label className="-ml-2 flex h-11 w-10 cursor-pointer items-center justify-center">
              <input
                type="checkbox"
                aria-label={`Select task for Room ${task.room_number}`}
                checked={selected}
                disabled={disabled}
                onChange={onToggleSelect}
                className="h-5 w-5 rounded border-zinc-300 accent-zinc-900"
              />
            </label>
          )}
          <button
            type="button"
            onClick={onOpenRoom}
            className="inline-flex min-h-11 items-center gap-1 text-base font-semibold tabular-nums underline-offset-2 hover:underline"
          >
            Room {task.room_number}
            <ExternalLink className="h-3.5 w-3.5 text-zinc-400" aria-hidden="true" />
          </button>
        </div>
        <TaskPriority task={task} now={now} hotelFormatters={hotelFormatters} />
      </div>

      <div>
        <p className="text-sm font-medium text-zinc-900 [overflow-wrap:anywhere]">
          {task.quantity ? `${task.quantity}x ` : ""}
          {task.description}
        </p>
        <p className="mt-1 text-xs tabular-nums text-zinc-500">
          Floor {task.room_floor} · {task.room_status} · {formatRelativeAge(task.created_at, now)}
          {task.estimated_minutes ? ` · Est. ${task.estimated_minutes}m` : ""}
        </p>
      </div>

      {currentNotes.length > 0 ? (
        <div className="space-y-1.5">
          {currentNotes.map((note) => (
            <div
              key={note.id}
              className={cn(
                "flex items-start gap-2 rounded-lg border px-3 py-2 text-xs",
                note.type === "skip_cleaning"
                  ? "border-rose-200 bg-rose-50 font-medium text-rose-900"
                  : "border-[#EDE9DF] bg-[#FAF8F3] text-zinc-800",
              )}
            >
              {note.type === "skip_cleaning" ? (
                <Ban className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              ) : (
                <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-purple-700" aria-hidden="true" />
              )}
              <span className="[overflow-wrap:anywhere]">{note.content}</span>
            </div>
          ))}
        </div>
      ) : null}

      {isPending ? (
        <div className="flex items-center gap-2 pt-1">
          <select
            aria-label={`Assign cleaner for Room ${task.room_number} task ${task.id}`}
            value={task.assigned_cleaner_id ?? ""}
            disabled={disabled}
            onChange={(e) => onAssign(e.target.value === "" ? null : Number(e.target.value))}
            className="min-h-11 min-w-0 flex-1 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs font-medium text-zinc-900"
          >
            <option value="">Unassigned</option>
            {cleaners.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>

          <Button
            size="sm"
            variant={task.type === "turnover_cleaning" ? "success" : "primary"}
            className="min-h-11 shrink-0"
            disabled={disabled}
            onClick={onComplete}
          >
            <Check className="h-4 w-4" aria-hidden="true" />
            {task.type === "turnover_cleaning" ? "Mark cleaned" : "Mark done"}
          </Button>
        </div>
      ) : (
        <div className="flex items-center justify-between pt-1 text-xs">
          <span className="text-zinc-500">{task.assigned_cleaner_name ?? "Unassigned"}</span>
          <Tag tone={task.status === "completed" ? "emerald" : "neutral"} className="capitalize">
            {task.status}
          </Tag>
        </div>
      )}
    </article>
  );
}
