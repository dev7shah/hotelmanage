import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Ban, Check, CheckCircle2, Clock, User } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { StatusBadge, Tag } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ResponsiveSheet } from "@/components/ui/sheet";
import { RoomArrivalTag } from "@/features/rooms/RoomArrivalTag";
import {
  ApiError,
  assignTaskCleaner,
  checkoutRoom,
  completeTask,
  fetchRoomDetail,
} from "@/lib/api";
import { useHotelClock } from "@/lib/clock-context";
import {
  formatDirtyElapsed,
  formatRelativeAge,
  getDemoArrival,
  isPreferenceCurrent,
} from "@/lib/hotel-time";
import { invalidateOperationalQueries, queryKeys } from "@/lib/queries";
import type { Cleaner, RoomDetail, Task } from "@/types/api";

interface RoomDetailSheetProps {
  roomId: number | null;
  roomLabel?: { number: string; floor: number; roomType: string } | null;
  cleaners: Cleaner[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function RoomDetailSheet({
  roomId,
  roomLabel,
  cleaners,
  open,
  onOpenChange,
}: RoomDetailSheetProps) {
  const queryClient = useQueryClient();
  const { now, isDemoTime, hotelFormatters, atIso } = useHotelClock();
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [historyLimit, setHistoryLimit] = useState(25);

  useEffect(() => {
    setActionError(null);
    setActionNotice(null);
    setHistoryLimit(25);
  }, [roomId, open]);

  const detailQuery = useQuery<RoomDetail>({
    queryKey: queryKeys.roomDetail(roomId, historyLimit, atIso),
    queryFn: () => fetchRoomDetail(roomId!, { tasksLimit: historyLimit, at: atIso }),
    enabled: open && roomId !== null,
    refetchInterval: 30_000,
  });

  const currentRoom = detailQuery.data ?? null;

  function handleMutationError(err: unknown) {
    const message = err instanceof ApiError ? err.message : "Action failed. Please try again.";
    setActionError(message);
    setActionNotice(null);
    if (roomId !== null) {
      void invalidateOperationalQueries(queryClient, roomId);
    }
  }

  const checkoutMutation = useMutation({
    mutationFn: ({ id, stayId }: { id: number; stayId: string }) => checkoutRoom(id, stayId),
    onSuccess: async (updated) => {
      setActionError(null);
      setActionNotice(`Room ${updated.number} checked out and marked dirty.`);
      await invalidateOperationalQueries(queryClient, updated.id);
    },
    onError: handleMutationError,
  });

  const assignMutation = useMutation({
    mutationFn: ({ taskId, cleanerId }: { taskId: number; cleanerId: number | null }) =>
      assignTaskCleaner(taskId, cleanerId),
    onSuccess: async (updatedTask) => {
      setActionError(null);
      setActionNotice(
        updatedTask.assigned_cleaner_name
          ? `Assigned to ${updatedTask.assigned_cleaner_name}.`
          : "Cleaner unassigned.",
      );
      await invalidateOperationalQueries(queryClient, updatedTask.room_id);
    },
    onError: handleMutationError,
  });

  const completeMutation = useMutation({
    mutationFn: (taskId: number) => completeTask(taskId),
    onSuccess: async (res) => {
      setActionError(null);
      setActionNotice(
        res.task.type === "turnover_cleaning"
          ? `Room ${res.room_number} marked cleaned and ready.`
          : `Completed "${res.task.description}".`,
      );
      await invalidateOperationalQueries(queryClient, res.task.room_id);
    },
    onError: handleMutationError,
  });

  const isMutating =
    checkoutMutation.isPending || assignMutation.isPending || completeMutation.isPending;

  const title = currentRoom
    ? `Room ${currentRoom.number}`
    : roomLabel
      ? `Room ${roomLabel.number}`
      : "Room Details";
  const description = currentRoom
    ? `Floor ${currentRoom.floor} · ${currentRoom.room_type}`
    : roomLabel
      ? `Floor ${roomLabel.floor} · ${roomLabel.roomType}`
      : undefined;

  const stayId = currentRoom?.current_stay_id ?? null;
  const turnoverTask = currentRoom?.active_turnover_task ?? null;
  const pendingServiceTasks = (currentRoom?.pending_tasks ?? []).filter(
    (t) => t.type !== "turnover_cleaning",
  );
  const pastTasks = (currentRoom?.tasks ?? []).filter((t) => t.status !== "pending");
  const activeNotes = (currentRoom?.active_notes ?? []).filter((note) =>
    isPreferenceCurrent(note.valid_until, now),
  );
  const hasSkipCleaning = activeNotes.some((note) => note.type === "skip_cleaning");
  const arrivalRoom =
    currentRoom && isDemoTime && hotelFormatters
      ? getDemoArrival(currentRoom, now, hotelFormatters)
      : currentRoom;
  const hasMoreHistory =
    currentRoom &&
    currentRoom.tasks_total !== undefined &&
    currentRoom.tasks.length < currentRoom.tasks_total;

  return (
    <ResponsiveSheet open={open} onOpenChange={onOpenChange} title={title} description={description}>
      <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
        {detailQuery.isPending && !currentRoom ? (
          <div className="space-y-3">
            <div className="h-8 w-40 animate-pulse rounded-lg bg-zinc-200" />
            <div className="h-24 animate-pulse rounded-xl bg-zinc-100" />
            <div className="h-28 animate-pulse rounded-xl bg-zinc-100" />
          </div>
        ) : detailQuery.isError && !currentRoom ? (
          <div
            role="alert"
            className="rounded-xl border border-red-200 bg-red-50 px-4 py-4 text-xs text-red-800"
          >
            <p className="font-semibold">Unable to load room details</p>
            <p className="mt-1">
              {detailQuery.error instanceof ApiError
                ? detailQuery.error.message
                : "Please retry."}
            </p>
            <Button
              size="sm"
              variant="outline"
              className="mt-3"
              onClick={() => void detailQuery.refetch()}
            >
              Retry
            </Button>
          </div>
        ) : currentRoom && arrivalRoom ? (
          <>
            {/* Status, Stay & Arrival row */}
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={currentRoom.status} />
              <RoomArrivalTag room={arrivalRoom} now={now} />
              {stayId ? (
                <Tag tone="slate" className="font-mono text-[11px]">
                  Stay {stayId}
                </Tag>
              ) : null}
              {isDemoTime && hotelFormatters ? (
                <Tag tone="amber">Demo Time · {hotelFormatters.time.format(now)}</Tag>
              ) : null}
              {currentRoom.unresolved_request_count > 0 ? (
                <Link to="/staff/requests" onClick={() => onOpenChange(false)}>
                  <Tag tone="amber">
                    {currentRoom.unresolved_request_count} awaiting review
                  </Tag>
                </Link>
              ) : null}
            </div>

            {arrivalRoom.arrival_label && arrivalRoom.next_arrival_at ? (
              <p className="-mt-3 text-xs text-zinc-500">
                <time dateTime={arrivalRoom.next_arrival_at}>{arrivalRoom.arrival_label}</time>
              </p>
            ) : null}

            {/* Action feedback / errors */}
            {detailQuery.isError ? (
              <div
                role="alert"
                className="flex items-center justify-between gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-800"
              >
                <span>Could not refresh full room history.</span>
                <button
                  type="button"
                  onClick={() => void detailQuery.refetch()}
                  className="min-h-8 shrink-0 font-semibold underline underline-offset-2"
                >
                  Retry
                </button>
              </div>
            ) : null}

            {actionError ? (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-800"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{actionError}</span>
              </div>
            ) : null}

            {actionNotice ? (
              <div
                role="status"
                className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-800"
              >
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                <span>{actionNotice}</span>
              </div>
            ) : null}

            {/* Active guest preferences */}
            {activeNotes.length > 0 ? (
              <section className="space-y-2">
                <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-zinc-500">
                  {hasSkipCleaning ? (
                    <Ban className="h-3.5 w-3.5 text-rose-700" aria-hidden="true" />
                  ) : null}
                  <span>Guest Preferences</span>
                </h3>
                <div className="space-y-2">
                  {activeNotes.map((note) => (
                    <div
                      key={note.id}
                      className={
                        note.type === "skip_cleaning"
                          ? "rounded-xl border border-rose-200 bg-rose-50/70 px-3.5 py-2.5 text-sm text-rose-950"
                          : "rounded-xl border border-[#EDE9DF] bg-[#FAF8F3] px-3.5 py-2.5 text-sm text-zinc-800"
                      }
                    >
                      <p className="[overflow-wrap:anywhere] font-medium">{note.content}</p>
                      {note.valid_until ? (
                        <p className="mt-0.5 text-xs opacity-75">
                          {hotelFormatters ? (
                            <time dateTime={note.valid_until}>
                              Until {hotelFormatters.time.format(Date.parse(note.valid_until))},{" "}
                              {hotelFormatters.date.format(Date.parse(note.valid_until))} hotel time
                            </time>
                          ) : (
                            "Applies today"
                          )}
                        </p>
                      ) : (
                        <p className="mt-0.5 text-xs opacity-75">Applies for current stay</p>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            ) : null}

            {/* Cleaner assignment for dirty turnover task */}
            {currentRoom.status === "dirty" && turnoverTask ? (
              <section className="space-y-2">
                <label
                  htmlFor="turnover-cleaner-select"
                  className="block text-xs font-semibold uppercase tracking-wide text-zinc-500"
                >
                  Assigned Cleaner
                </label>
                <div className="relative">
                  <User className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-zinc-400" />
                  <select
                    id="turnover-cleaner-select"
                    value={turnoverTask.assigned_cleaner_id ?? ""}
                    disabled={isMutating}
                    onChange={(e) => {
                      const raw = e.target.value;
                      assignMutation.mutate({
                        taskId: turnoverTask.id,
                        cleanerId: raw === "" ? null : Number(raw),
                      });
                    }}
                    className="min-h-11 w-full rounded-xl border border-[#E6E4DE] bg-white pr-4 pl-10 text-sm font-medium text-zinc-900 focus:border-zinc-900 focus:outline-none disabled:bg-zinc-50 disabled:text-zinc-500"
                  >
                    <option value="">Unassigned</option>
                    {cleaners.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="flex flex-wrap items-center gap-3 text-xs text-zinc-500">
                  <time dateTime={turnoverTask.created_at}>
                    {formatDirtyElapsed(turnoverTask.created_at, now)}
                  </time>
                  {turnoverTask.estimated_minutes ? (
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3 w-3" aria-hidden="true" />
                      Est. {turnoverTask.estimated_minutes} min
                    </span>
                  ) : null}
                </div>
              </section>
            ) : null}

            {/* Pending tasks */}
            <section className="space-y-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-zinc-500">
                Pending Tasks
              </h3>
              {currentRoom.pending_tasks.length === 0 ? (
                <p className="rounded-xl border border-dashed border-[#E6E4DE] px-3.5 py-4 text-center text-xs text-zinc-500">
                  No pending tasks for this room.
                </p>
              ) : (
                <div className="space-y-2">
                  {turnoverTask ? (
                    <div className="flex items-center justify-between gap-3 rounded-xl border border-amber-200 bg-[#FFFBEB] px-3.5 py-3">
                      <div>
                        <p className="text-sm font-medium text-zinc-900">
                          {turnoverTask.description}
                        </p>
                        <p className="mt-0.5 text-xs text-amber-800">
                          Completing marks room Ready
                        </p>
                      </div>
                      <Tag tone="amber">Open</Tag>
                    </div>
                  ) : null}

                  {pendingServiceTasks.map((task) => (
                    <ServiceTaskRow
                      key={task.id}
                      task={task}
                      now={now}
                      cleaners={cleaners}
                      disabled={isMutating}
                      hasSkipWarning={hasSkipCleaning && task.type === "stayover_cleaning"}
                      onAssign={(cleanerId) =>
                        assignMutation.mutate({ taskId: task.id, cleanerId })
                      }
                      onComplete={() => completeMutation.mutate(task.id)}
                    />
                  ))}
                </div>
              )}
            </section>

            {/* Recent guest requests */}
            {(currentRoom.guest_requests?.length ?? 0) > 0 ? (
              <section className="space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-zinc-500">
                    Guest Requests
                  </h3>
                  {currentRoom.unresolved_request_count > 0 ? (
                    <Link
                      to="/staff/requests"
                      onClick={() => onOpenChange(false)}
                      className="text-xs font-medium text-amber-800 underline underline-offset-2"
                    >
                      Review in Inbox
                    </Link>
                  ) : null}
                </div>
                <div className="space-y-1.5">
                  {currentRoom.guest_requests!.slice(0, 5).map((req) => (
                    <div
                      key={req.id}
                      className="rounded-lg border border-[#EFECE6] bg-[#FAF9F7] px-3 py-2 text-xs"
                    >
                      <p className="[overflow-wrap:anywhere] text-zinc-800">
                        “{req.original_message}”
                      </p>
                      <p className="mt-1 flex items-center justify-between text-[11px] text-zinc-500">
                        <span className="capitalize">{req.status.replace("_", " ")}</span>
                        <time dateTime={req.created_at}>{formatRelativeAge(req.created_at, now)}</time>
                      </p>
                    </div>
                  ))}
                </div>
              </section>
            ) : null}

            {/* Task history */}
            {pastTasks.length > 0 ? (
              <section className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-zinc-500">
                  Task History
                </h3>
                <div className="space-y-1.5">
                  {pastTasks.map((task) => (
                    <div
                      key={task.id}
                      className="flex items-center justify-between gap-2 rounded-lg border border-[#EFECE6] bg-[#FAF9F7] px-3 py-2 text-xs text-zinc-600"
                    >
                      <div className="min-w-0">
                        <p className="[overflow-wrap:anywhere]">
                          {task.quantity ? `${task.quantity}x ` : ""}
                          {task.description}
                        </p>
                        {task.assigned_cleaner_name ? (
                          <p className="text-[11px] text-zinc-400">{task.assigned_cleaner_name}</p>
                        ) : null}
                      </div>
                      <span className="shrink-0 capitalize text-zinc-500">{task.status}</span>
                    </div>
                  ))}
                </div>
                {hasMoreHistory ? (
                  <Button
                    size="sm"
                    variant="outline"
                    className="w-full"
                    onClick={() => setHistoryLimit((prev) => prev + 25)}
                  >
                    Load more history
                  </Button>
                ) : null}
              </section>
            ) : null}
          </>
        ) : null}
      </div>

      {/* Sticky primary action footer */}
      {currentRoom ? (
        <div className="border-t border-[#E6E4DE] bg-[#FAF9F7] px-5 py-3.5">
          {currentRoom.status === "occupied" && stayId ? (
            <Button
              variant="primary"
              size="lg"
              className="w-full"
              disabled={isMutating}
              onClick={() => checkoutMutation.mutate({ id: currentRoom.id, stayId })}
            >
              {checkoutMutation.isPending ? "Checking out..." : "Check out guest"}
            </Button>
          ) : null}

          {currentRoom.status === "dirty" && turnoverTask ? (
            <Button
              variant="success"
              size="lg"
              className="w-full"
              disabled={isMutating}
              onClick={() => completeMutation.mutate(turnoverTask.id)}
            >
              {completeMutation.isPending ? "Marking cleaned..." : "Mark cleaned"}
            </Button>
          ) : null}

          {currentRoom.status === "ready" ? (
            <p className="py-1 text-center text-xs font-medium text-[#166534]">
              Room is clean and ready for arrival.
            </p>
          ) : null}
        </div>
      ) : null}
    </ResponsiveSheet>
  );
}

function ServiceTaskRow({
  task,
  now,
  cleaners,
  disabled,
  hasSkipWarning,
  onAssign,
  onComplete,
}: {
  task: Task;
  now: number;
  cleaners: Cleaner[];
  disabled: boolean;
  hasSkipWarning: boolean;
  onAssign: (cleanerId: number | null) => void;
  onComplete: () => void;
}) {
  return (
    <div className="space-y-2.5 rounded-xl border border-[#E6E4DE] bg-white p-3.5">
      {hasSkipWarning ? (
        <p className="flex items-center gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[11px] font-medium text-rose-900">
          <Ban className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Guest has an active skip-cleaning preference — verify before cleaning.
        </p>
      ) : null}
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="[overflow-wrap:anywhere] text-sm font-medium text-zinc-900">
            {task.quantity ? `${task.quantity}x ` : ""}
            {task.description}
          </p>
          <p className="mt-0.5 text-xs text-zinc-500">
            {task.type.replace("_", " ")} ·{" "}
            <time dateTime={task.created_at}>{formatRelativeAge(task.created_at, now)}</time>
            {task.estimated_minutes ? ` · Est. ${task.estimated_minutes}m` : ""}
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          className="min-h-11 shrink-0 px-3"
          disabled={disabled}
          onClick={onComplete}
        >
          <Check className="h-3.5 w-3.5" />
          Mark done
        </Button>
      </div>

      <div className="flex items-center gap-2">
        <label htmlFor={`service-cleaner-${task.id}`} className="text-xs text-zinc-500">
          Assigned:
        </label>
        <select
          id={`service-cleaner-${task.id}`}
          value={task.assigned_cleaner_id ?? ""}
          disabled={disabled}
          onChange={(e) => onAssign(e.target.value === "" ? null : Number(e.target.value))}
          className="min-h-11 flex-1 rounded-lg border border-[#E6E4DE] bg-[#FAF9F7] px-2.5 text-xs font-medium text-zinc-800 focus:border-zinc-900 focus:outline-none disabled:opacity-50"
        >
          <option value="">Unassigned</option>
          {cleaners.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}
