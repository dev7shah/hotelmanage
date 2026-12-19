import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, ArrowRight, Ban, Check, CheckCircle2, ClipboardList, Users } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { AppShell } from "@/components/AppShell";
import { PriorityBadge, Tag, TaskTypeBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ResponsiveSheet } from "@/components/ui/sheet";
import { RoomDetailSheet } from "@/features/rooms/RoomDetailSheet";
import {
  ApiError,
  assignTaskCleaner,
  completeTask,
  fetchCleanersWorkload,
  fetchTasksPage,
} from "@/lib/api";
import { useHotelClock } from "@/lib/clock-context";
import { formatRelativeAge, isPreferenceCurrent } from "@/lib/hotel-time";
import { invalidateOperationalQueries, queryKeys } from "@/lib/queries";
import { cn } from "@/lib/utils";
import type { CleanerWorkloadItem } from "@/types/api";

type CleanerSort = "heaviest" | "lightest" | "completed" | "name";

function workloadBand(
  pendingCount: number,
  average: number,
): { label: string; tone: "emerald" | "slate" | "amber" } {
  if (pendingCount === 0 || pendingCount <= Math.max(1, average * 0.7)) {
    return { label: "Lighter count", tone: "emerald" };
  }
  if (pendingCount >= Math.max(3, average * 1.35)) {
    return { label: "Heavier count", tone: "amber" };
  }
  return { label: "Balanced count", tone: "slate" };
}

export function StaffPage() {
  const queryClient = useQueryClient();
  const { now, atIso } = useHotelClock();
  const [sortBy, setSortBy] = useState<CleanerSort>("heaviest");
  const [selectedCleaner, setSelectedCleaner] = useState<CleanerWorkloadItem | null>(null);
  const [drawerNotice, setDrawerNotice] = useState<string | null>(null);
  const [drawerError, setDrawerError] = useState<string | null>(null);
  const [activeRoomId, setActiveRoomId] = useState<number | null>(null);

  const workloadQuery = useQuery({
    queryKey: queryKeys.workload(atIso),
    queryFn: () => fetchCleanersWorkload(atIso),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  });

  const data = workloadQuery.data;
  const cleaners = data?.cleaners ?? [];
  const average = data?.average_pending_per_cleaner ?? 0;
  const maxPending = useMemo(
    () => Math.max(1, ...cleaners.map((c) => c.pending_count)),
    [cleaners],
  );

  const sortedCleaners = useMemo(() => {
    const copy = [...cleaners];
    copy.sort((a, b) => {
      if (sortBy === "heaviest") {
        return b.pending_count - a.pending_count || b.urgent_pending_count - a.urgent_pending_count || a.name.localeCompare(b.name);
      }
      if (sortBy === "lightest") {
        return a.pending_count - b.pending_count || a.urgent_pending_count - b.urgent_pending_count || a.name.localeCompare(b.name);
      }
      if (sortBy === "completed") {
        return b.completed_today_count - a.completed_today_count || b.pending_count - a.pending_count || a.name.localeCompare(b.name);
      }
      return a.name.localeCompare(b.name);
    });
    return copy;
  }, [cleaners, sortBy]);

  const cleanerTaskParams = useMemo(
    () => ({
      status: "pending" as const,
      cleanerId: selectedCleaner?.id ?? null,
      sort: "priority" as const,
      at: atIso,
      limit: 100,
      offset: 0,
    }),
    [selectedCleaner?.id, atIso],
  );

  const cleanerTasksQuery = useQuery({
    queryKey: queryKeys.tasks(cleanerTaskParams),
    queryFn: () => fetchTasksPage(cleanerTaskParams),
    enabled: selectedCleaner !== null,
  });

  const assignMutation = useMutation({
    mutationFn: ({ taskId, cleanerId }: { taskId: number; cleanerId: number | null }) =>
      assignTaskCleaner(taskId, cleanerId),
    onSuccess: async (updated) => {
      setDrawerError(null);
      setDrawerNotice(
        updated.assigned_cleaner_name
          ? `Reassigned task to ${updated.assigned_cleaner_name}.`
          : "Task unassigned.",
      );
      await invalidateOperationalQueries(queryClient, updated.room_id);
    },
    onError: (err) => {
      setDrawerNotice(null);
      setDrawerError(err instanceof ApiError ? err.message : "Could not reassign task.");
    },
  });

  const completeMutation = useMutation({
    mutationFn: (taskId: number) => completeTask(taskId),
    onSuccess: async (res) => {
      setDrawerError(null);
      setDrawerNotice(
        res.task.type === "turnover_cleaning"
          ? `Room ${res.room_number} marked Ready.`
          : `Completed "${res.task.description}".`,
      );
      await invalidateOperationalQueries(queryClient, res.task.room_id);
    },
    onError: (err) => {
      setDrawerNotice(null);
      setDrawerError(err instanceof ApiError ? err.message : "Could not complete task.");
    },
  });

  const allCleanerOptions = useMemo(
    () => cleaners.map((c) => ({ id: c.id, name: c.name })),
    [cleaners],
  );

  return (
    <AppShell
      onResetComplete={() => {
        setSelectedCleaner(null);
        setActiveRoomId(null);
      }}
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-zinc-900">
              Staff & Workload
            </h1>
            <p className="text-xs text-zinc-500">
              Live pending and completed task counts across {cleaners.length} housekeeping staff ·
              click any cleaner to inspect assigned tasks
            </p>
          </div>

          <select
            aria-label="Sort cleaners by workload"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as CleanerSort)}
            className="min-h-10 rounded-lg border border-[#E6E4DE] bg-white px-3 text-xs font-medium text-zinc-800"
          >
            <option value="heaviest">Sort: Heaviest pending load</option>
            <option value="lightest">Sort: Lightest pending load</option>
            <option value="completed">Sort: Most completed today</option>
            <option value="name">Sort: Name (A–Z)</option>
          </select>
        </div>

        {/* Unassigned backlog + operational caveat */}
        {data ? (
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50/80 px-4 py-3 lg:col-span-2">
              <div className="space-y-0.5">
                <p className="text-xs font-semibold text-amber-950">
                  Unassigned Backlog: {data.unassigned.total_pending} pending tasks
                </p>
                <p className="text-xs text-amber-900/80 tabular-nums">
                  {data.unassigned.turnover_pending} turnover cleaning ·{" "}
                  {data.unassigned.service_pending} guest service ·{" "}
                  {data.unassigned.urgent_pending} urgent
                </p>
              </div>
              <Link
                to="/staff/tasks?unassigned=true"
                className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-[#18181B] px-3 text-xs font-medium text-white hover:bg-[#27272A]"
              >
                Assign in Tasks
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </div>

            <div className="flex flex-col justify-center rounded-xl border border-[#E6E4DE] bg-white px-4 py-3">
              <p className="text-xs font-semibold text-zinc-900 tabular-nums">
                Average assigned: {average} pending / cleaner
              </p>
              <p className="mt-0.5 text-[11px] leading-snug text-zinc-500">
                Load labels reflect actual assigned task counts only and do not infer shift
                availability or productivity.
              </p>
            </div>
          </div>
        ) : null}

        {workloadQuery.isError && !data ? (
          <div
            role="alert"
            className="mx-auto max-w-lg rounded-2xl border border-red-200 bg-white p-6 text-center"
          >
            <AlertCircle className="mx-auto h-6 w-6 text-red-700" />
            <p className="mt-2 text-sm font-semibold text-zinc-900">Unable to load staff workload</p>
            <Button className="mt-4" size="sm" onClick={() => void workloadQuery.refetch()}>
              Try again
            </Button>
          </div>
        ) : workloadQuery.isPending ? (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {Array.from({ length: 8 }).map((_, i) => (
              <div
                key={i}
                className="h-36 animate-pulse rounded-xl border border-[#E6E4DE] bg-white"
              />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {sortedCleaners.map((cleaner) => {
              const band = workloadBand(cleaner.pending_count, average);
              const pct = Math.min(100, Math.round((cleaner.pending_count / maxPending) * 100));

              return (
                <button
                  key={cleaner.id}
                  type="button"
                  onClick={() => {
                    setSelectedCleaner(cleaner);
                    setDrawerError(null);
                    setDrawerNotice(null);
                  }}
                  className={cn(
                    "flex flex-col justify-between rounded-xl border border-[#E6E4DE] bg-white p-4 text-left transition-all",
                    "hover:border-zinc-400 active:bg-[#FAF9F7]",
                    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-zinc-900",
                  )}
                >
                  <div className="w-full space-y-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#F3F1ED] text-xs font-semibold text-zinc-800">
                          {cleaner.name
                            .split(" ")
                            .map((n) => n[0])
                            .join("")}
                        </div>
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-zinc-900">
                            {cleaner.name}
                          </p>
                          <p className="text-[11px] tabular-nums text-zinc-500">
                            {cleaner.completed_today_count} completed today
                          </p>
                        </div>
                      </div>
                      <Tag tone={band.tone}>{band.label}</Tag>
                    </div>

                    {/* Visual pending bar */}
                    <div className="space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="text-zinc-500">Assigned pending</span>
                        <span className="font-bold tabular-nums text-zinc-900">
                          {cleaner.pending_count}
                        </span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#F3F1ED]">
                        <div
                          className={cn(
                            "h-full rounded-full transition-all",
                            band.tone === "amber"
                              ? "bg-amber-600"
                              : band.tone === "emerald"
                                ? "bg-emerald-600"
                                : "bg-slate-600",
                          )}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>

                    {/* Breakdown */}
                    <div className="grid grid-cols-3 gap-1.5 rounded-lg bg-[#FAF9F7] p-2 text-center text-[11px] tabular-nums">
                      <div>
                        <p className="text-zinc-500">Turnover</p>
                        <p className="font-semibold text-zinc-900">
                          {cleaner.turnover_pending_count}
                        </p>
                      </div>
                      <div>
                        <p className="text-zinc-500">Service</p>
                        <p className="font-semibold text-zinc-900">
                          {cleaner.service_pending_count}
                        </p>
                      </div>
                      <div>
                        <p className="text-zinc-500">Urgent</p>
                        <p
                          className={cn(
                            "font-semibold",
                            cleaner.urgent_pending_count > 0 ? "text-red-700" : "text-zinc-900",
                          )}
                        >
                          {cleaner.urgent_pending_count}
                        </p>
                      </div>
                    </div>
                  </div>

                  {/* Assigned Floors */}
                  <div className="mt-3 flex w-full flex-wrap items-center justify-between gap-1.5 border-t border-[#EFECE6] pt-2.5 text-[11px]">
                    <div className="flex flex-wrap items-center gap-1">
                      <span className="text-zinc-500">Floors:</span>
                      {cleaner.floors.length > 0 ? (
                        cleaner.floors.map((fl) => (
                          <span
                            key={fl}
                            className="rounded bg-[#F3F1ED] px-1.5 py-0.5 font-medium tabular-nums text-zinc-700"
                          >
                            Fl {fl}
                          </span>
                        ))
                      ) : (
                        <span className="text-zinc-400">None</span>
                      )}
                    </div>
                    <span className="font-medium text-zinc-600">View tasks →</span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Cleaner Assigned Tasks Drawer */}
      <ResponsiveSheet
        open={selectedCleaner !== null}
        onOpenChange={(open) => {
          if (!open) setSelectedCleaner(null);
        }}
        title={selectedCleaner?.name ?? "Staff Tasks"}
        description={
          selectedCleaner
            ? `${selectedCleaner.pending_count} pending · ${selectedCleaner.completed_today_count} completed today`
            : undefined
        }
      >
        <div className="flex-1 space-y-3 overflow-y-auto px-5 py-4">
          {drawerError ? (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{drawerError}</span>
            </div>
          ) : null}
          {drawerNotice ? (
            <div
              role="status"
              className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800"
            >
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>{drawerNotice}</span>
            </div>
          ) : null}

          {selectedCleaner ? (
            <div className="flex items-center justify-between rounded-xl border border-[#E6E4DE] bg-[#FAF9F7] px-3 py-2 text-xs">
              <span className="flex items-center gap-1.5 text-zinc-600">
                <Users className="h-3.5 w-3.5" aria-hidden="true" />
                Active assigned queue
              </span>
              <Link
                to={`/staff/tasks?cleaner_id=${selectedCleaner.id}`}
                onClick={() => setSelectedCleaner(null)}
                className="inline-flex items-center gap-1 font-semibold text-zinc-900 underline underline-offset-2"
              >
                Open in Tasks
                <ClipboardList className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </div>
          ) : null}

          {cleanerTasksQuery.isPending ? (
            <div className="space-y-2">
              <div className="h-20 animate-pulse rounded-xl bg-zinc-100" />
              <div className="h-20 animate-pulse rounded-xl bg-zinc-100" />
            </div>
          ) : (cleanerTasksQuery.data?.items.length ?? 0) === 0 ? (
            <div className="rounded-xl border border-dashed border-[#E6E4DE] px-4 py-8 text-center text-xs text-zinc-500">
              No pending tasks currently assigned to {selectedCleaner?.name}.
            </div>
          ) : (
            <div className="space-y-2.5">
              {cleanerTasksQuery.data!.items.map((task) => {
                const notes = task.guest_notes.filter((n) => isPreferenceCurrent(n.valid_until, now));
                return (
                  <div
                    key={task.id}
                    className="space-y-2 rounded-xl border border-[#E6E4DE] bg-white p-3"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <button
                          type="button"
                          onClick={() => setActiveRoomId(task.room_id)}
                          className="text-sm font-bold tabular-nums text-zinc-900 hover:underline"
                        >
                          Room {task.room_number} · Fl {task.room_floor}
                        </button>
                        <div className="mt-1 flex flex-wrap items-center gap-1">
                          <TaskTypeBadge type={task.type} />
                          <PriorityBadge tier={task.priority_tier} reason={task.priority_reason} />
                        </div>
                      </div>
                      <span className="text-[11px] tabular-nums text-zinc-500">
                        {formatRelativeAge(task.created_at, now)}
                      </span>
                    </div>

                    <p className="text-xs font-medium text-zinc-900">
                      {task.quantity ? `${task.quantity}x ` : ""}
                      {task.description}
                    </p>

                    {notes.length > 0 ? (
                      <div className="space-y-1">
                        {notes.map((n) => (
                          <p
                            key={n.id}
                            className={cn(
                              "flex items-center gap-1.5 rounded-lg px-2 py-1 text-[11px]",
                              n.type === "skip_cleaning"
                                ? "bg-rose-50 font-medium text-rose-900"
                                : "bg-[#FAF8F3] text-zinc-700",
                            )}
                          >
                            {n.type === "skip_cleaning" ? (
                              <Ban className="h-3 w-3 shrink-0" />
                            ) : null}
                            <span>{n.content}</span>
                          </p>
                        ))}
                      </div>
                    ) : null}

                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <select
                        aria-label={`Reassign task ${task.id}`}
                        value={task.assigned_cleaner_id ?? ""}
                        disabled={assignMutation.isPending || completeMutation.isPending}
                        onChange={(e) =>
                          assignMutation.mutate({
                            taskId: task.id,
                            cleanerId: e.target.value === "" ? null : Number(e.target.value),
                          })
                        }
                        className="min-h-9 flex-1 rounded-lg border border-[#E6E4DE] bg-[#FAF9F7] px-2 text-xs font-medium"
                      >
                        <option value="">Unassign</option>
                        {allCleanerOptions.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name}
                          </option>
                        ))}
                      </select>

                      <Button
                        size="sm"
                        variant={task.type === "turnover_cleaning" ? "success" : "outline"}
                        disabled={assignMutation.isPending || completeMutation.isPending}
                        onClick={() => completeMutation.mutate(task.id)}
                      >
                        <Check className="h-3.5 w-3.5" aria-hidden="true" />
                        {task.type === "turnover_cleaning" ? "Mark cleaned" : "Mark done"}
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </ResponsiveSheet>

      <RoomDetailSheet
        roomId={activeRoomId}
        cleaners={allCleanerOptions}
        open={activeRoomId !== null}
        onOpenChange={(open) => {
          if (!open) setActiveRoomId(null);
        }}
      />
    </AppShell>
  );
}
