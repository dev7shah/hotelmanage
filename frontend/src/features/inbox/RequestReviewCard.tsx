import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  Check,
  CheckCircle2,
  Clock,
  Plus,
  Trash2,
} from "lucide-react";
import { useState } from "react";

import { Tag } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiError, resolveGuestRequest } from "@/lib/api";
import { formatRelativeAge } from "@/lib/hotel-time";
import { invalidateOperationalQueries } from "@/lib/queries";
import type {
  GuestNoteType,
  GuestRequest,
  ResolveNoteInput,
  ResolveTaskInput,
  ServiceTaskType,
} from "@/types/api";

interface RequestReviewCardProps {
  request: GuestRequest;
  now: number;
  onInspectRoom?: (roomId: number, number: string, floor: number, roomType: string) => void;
}

export function RequestReviewCard({ request, now, onInspectRoom }: RequestReviewCardProps) {
  const queryClient = useQueryClient();
  const [tasks, setTasks] = useState<ResolveTaskInput[]>(() =>
    (request.extracted_payload?.tasks ?? []).map((t) => ({
      type: t.type,
      description: t.description,
      quantity: t.quantity,
    })),
  );
  const [notes, setNotes] = useState<ResolveNoteInput[]>(() =>
    (request.extracted_payload?.notes ?? []).map((n) => ({
      type: n.type,
      content: n.content,
      duration: n.duration ?? null,
    })),
  );
  const [resolutionNote, setResolutionNote] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  const canResolve =
    request.processing_state === "needs_review" ||
    request.processing_state === "interrupted";

  const resolveMutation = useMutation({
    mutationFn: (payload: Parameters<typeof resolveGuestRequest>[1]) =>
      resolveGuestRequest(request.id, payload),
    onSuccess: async () => {
      setLocalError(null);
      await invalidateOperationalQueries(queryClient, request.room_id);
    },
    onError: (err) => {
      const msg = err instanceof ApiError ? err.message : "Failed to resolve request.";
      setLocalError(msg);
      void queryClient.invalidateQueries({ queryKey: ["guest-requests"] });
    },
  });

  function handleApprove() {
    setLocalError(null);
    const cleanedTasks = tasks.map((t) => ({
      ...t,
      description: t.description.trim(),
    }));
    const cleanedNotes = notes.map((n) => ({
      ...n,
      content: n.content.trim(),
    }));

    if (cleanedTasks.some((t) => !t.description)) {
      setLocalError("Please provide a description for every task or remove blank rows.");
      return;
    }
    if (cleanedNotes.some((n) => !n.content)) {
      setLocalError("Please provide content for every note or remove blank rows.");
      return;
    }
    if (
      cleanedTasks.some(
        (t) => t.quantity !== null && (t.quantity < 1 || t.quantity > 50 || !Number.isInteger(t.quantity)),
      )
    ) {
      setLocalError("Task quantity must be blank or a whole number between 1 and 50.");
      return;
    }
    if (cleanedTasks.length === 0 && cleanedNotes.length === 0) {
      setLocalError("Add at least one task or note, or dismiss this request.");
      return;
    }

    resolveMutation.mutate({
      action: "approve",
      tasks: cleanedTasks,
      notes: cleanedNotes,
      resolution_note: resolutionNote.trim() || null,
    });
  }

  function handleDismiss() {
    setLocalError(null);
    resolveMutation.mutate({
      action: "dismiss",
      resolution_note: resolutionNote.trim() || null,
    });
  }

  const completedCount = request.tasks.filter((t) => t.status === "completed").length;

  return (
    <article
      data-testid={`request-card-${request.id}`}
      className="rounded-2xl border border-[#E6E4DE] bg-white p-4 sm:p-5"
    >
      {/* Header row */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          {onInspectRoom ? (
            <button
              type="button"
              onClick={() =>
                onInspectRoom(
                  request.room_id,
                  request.room_number,
                  request.room_floor,
                  request.room_type,
                )
              }
              className="tabular-nums text-sm font-semibold text-zinc-900 underline-offset-2 hover:underline"
            >
              Room {request.room_number}
            </button>
          ) : (
            <span className="tabular-nums text-sm font-semibold text-zinc-900">
              Room {request.room_number}
            </span>
          )}
          <span className="text-xs text-zinc-500">
            Fl {request.room_floor} · {request.room_type}
          </span>
          <StatusPill request={request} />
          {request.channel === "demo" ? <Tag tone="slate">Demo example</Tag> : null}
          {request.status === "processed" && request.tasks.length > 0 ? (
            <Tag tone="slate">
              {completedCount}/{request.tasks.length} tasks done
            </Tag>
          ) : null}
        </div>
        <span className="inline-flex items-center gap-1 tabular-nums text-xs text-zinc-500">
          <Clock className="h-3 w-3" />
          <time dateTime={request.created_at}>{formatRelativeAge(request.created_at, now)}</time>
        </span>
      </div>

      {/* Verbatim guest message */}
      <blockquote className="mt-3 [overflow-wrap:anywhere] rounded-xl border border-[#EFECE6] bg-[#FAF9F7] px-3.5 py-2.5 text-sm text-zinc-900">
        “{request.original_message}”
      </blockquote>

      {/* Stale stay notice */}
      {!request.is_current_stay && canResolve ? (
        <div
          role="status"
          className="mt-3 flex items-start gap-2 rounded-xl border border-amber-200 bg-[#FFFBEB] px-3.5 py-2.5 text-xs text-amber-900"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
          <div>
            <p className="font-semibold">Guest checked out</p>
            <p className="mt-0.5">
              This stay is no longer active. Stay-specific tasks cannot be created; dismiss this
              request to close it safely.
            </p>
          </div>
        </div>
      ) : null}

      {/* Review / failure reason */}
      {request.review_reason || request.failure_reason ? (
        <div className="mt-3 flex items-start gap-2 rounded-xl border border-[#EDE9DF] bg-[#FAF8F3] px-3.5 py-2.5 text-xs text-zinc-700">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
          <div className="space-y-0.5">
            {request.review_reason ? <p className="font-medium">{request.review_reason}</p> : null}
            {request.failure_reason && request.failure_reason !== request.review_reason ? (
              <p className="text-zinc-500">{request.failure_reason}</p>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* Processing notice for actively in-flight requests */}
      {request.processing_state === "processing" ? (
        <p className="mt-3 text-xs text-zinc-500">
          Extraction is currently running. This card will update shortly.
        </p>
      ) : null}

      {/* Actionable HITL editor */}
      {canResolve ? (
        <div className="mt-4 space-y-4 border-t border-[#EFECE6] pt-4">
          {localError ? (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800"
            >
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{localError}</span>
            </div>
          ) : null}

          {/* Proposed / editable tasks */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wide text-zinc-500">
                Tasks to create
              </span>
              <Button
                variant="outline"
                size="sm"
                className="min-h-11"
                disabled={!request.is_current_stay || resolveMutation.isPending}
                onClick={() =>
                  setTasks((prev) => [
                    ...prev,
                    { type: "amenity_delivery", description: "", quantity: null },
                  ])
                }
              >
                <Plus className="h-3.5 w-3.5" />
                Add task
              </Button>
            </div>

            {tasks.length === 0 ? (
              <p className="text-xs text-zinc-500">No tasks queued.</p>
            ) : (
              <div className="space-y-2">
                {tasks.map((task, idx) => (
                  <div
                    key={idx}
                    className="grid grid-cols-1 gap-2 rounded-xl border border-[#E6E4DE] bg-[#FAF9F7] p-2.5 sm:grid-cols-[150px_minmax(0,1fr)_80px_44px]"
                  >
                    <select
                      aria-label={`Task ${idx + 1} type`}
                      value={task.type}
                      disabled={!request.is_current_stay || resolveMutation.isPending}
                      onChange={(e) => {
                        const val = e.target.value as ServiceTaskType;
                        setTasks((prev) =>
                          prev.map((item, i) => (i === idx ? { ...item, type: val } : item)),
                        );
                      }}
                      className="h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs font-medium text-zinc-800"
                    >
                      <option value="amenity_delivery">Amenity delivery</option>
                      <option value="stayover_cleaning">Stayover clean</option>
                      <option value="other_housekeeping">Other housekeeping</option>
                    </select>
                    <input
                      type="text"
                      aria-label={`Task ${idx + 1} description`}
                      placeholder="Task description"
                      value={task.description}
                      disabled={!request.is_current_stay || resolveMutation.isPending}
                      onChange={(e) => {
                        const val = e.target.value;
                        setTasks((prev) =>
                          prev.map((item, i) =>
                            i === idx ? { ...item, description: val } : item,
                          ),
                        );
                      }}
                      className="h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2.5 text-xs text-zinc-900"
                    />
                    <input
                      type="number"
                      min={1}
                      max={50}
                      aria-label={`Task ${idx + 1} quantity`}
                      placeholder="Qty"
                      value={task.quantity ?? ""}
                      disabled={!request.is_current_stay || resolveMutation.isPending}
                      onChange={(e) => {
                        const raw = e.target.value;
                        setTasks((prev) =>
                          prev.map((item, i) =>
                            i === idx
                              ? { ...item, quantity: raw === "" ? null : Number(raw) }
                              : item,
                          ),
                        );
                      }}
                      className="h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2.5 text-xs tabular-nums text-zinc-900"
                    />
                    <button
                      type="button"
                      aria-label={`Remove task ${idx + 1}`}
                      disabled={resolveMutation.isPending}
                      onClick={() => setTasks((prev) => prev.filter((_, i) => i !== idx))}
                      className="inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-lg border border-[#E6E4DE] bg-white text-xs font-medium text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900 sm:w-11 sm:border-0 sm:bg-transparent"
                    >
                      <Trash2 className="h-4 w-4" />
                      <span className="sm:hidden">Remove task</span>
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Proposed / editable notes */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wide text-zinc-500">
                Stay notes to create
              </span>
              <Button
                variant="outline"
                size="sm"
                className="min-h-11"
                disabled={!request.is_current_stay || resolveMutation.isPending}
                onClick={() =>
                  setNotes((prev) => [
                    ...prev,
                    { type: "preference", content: "", duration: "today" },
                  ])
                }
              >
                <Plus className="h-3.5 w-3.5" />
                Add note
              </Button>
            </div>

            {notes.length === 0 ? (
              <p className="text-xs text-zinc-500">No notes queued.</p>
            ) : (
              <div className="space-y-2">
                {notes.map((note, idx) => (
                  <div
                    key={idx}
                    className="grid grid-cols-1 gap-2 rounded-xl border border-[#E6E4DE] bg-[#FAF9F7] p-2.5 sm:grid-cols-[140px_minmax(0,1fr)_110px_44px]"
                  >
                    <select
                      aria-label={`Note ${idx + 1} type`}
                      value={note.type}
                      disabled={!request.is_current_stay || resolveMutation.isPending}
                      onChange={(e) => {
                        const val = e.target.value as GuestNoteType;
                        setNotes((prev) =>
                          prev.map((item, i) => (i === idx ? { ...item, type: val } : item)),
                        );
                      }}
                      className="h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs font-medium text-zinc-800"
                    >
                      <option value="skip_cleaning">Skip cleaning</option>
                      <option value="preference">Preference</option>
                      <option value="general">General note</option>
                    </select>
                    <input
                      type="text"
                      aria-label={`Note ${idx + 1} content`}
                      placeholder="Guest instruction"
                      value={note.content}
                      disabled={!request.is_current_stay || resolveMutation.isPending}
                      onChange={(e) => {
                        const val = e.target.value;
                        setNotes((prev) =>
                          prev.map((item, i) => (i === idx ? { ...item, content: val } : item)),
                        );
                      }}
                      className="h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2.5 text-xs text-zinc-900"
                    />
                    <select
                      aria-label={`Note ${idx + 1} duration`}
                      value={note.duration ?? ""}
                      disabled={!request.is_current_stay || resolveMutation.isPending}
                      onChange={(e) => {
                        const raw = e.target.value;
                        setNotes((prev) =>
                          prev.map((item, i) =>
                            i === idx
                              ? {
                                  ...item,
                                  duration: raw === "" ? null : (raw as "today" | "stay"),
                                }
                              : item,
                          ),
                        );
                      }}
                      className="h-11 min-w-0 rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs font-medium text-zinc-800"
                    >
                      <option value="today">Today</option>
                      <option value="stay">Whole stay</option>
                      <option value="">Unspecified</option>
                    </select>
                    <button
                      type="button"
                      aria-label={`Remove note ${idx + 1}`}
                      disabled={resolveMutation.isPending}
                      onClick={() => setNotes((prev) => prev.filter((_, i) => i !== idx))}
                      className="inline-flex min-h-11 w-full items-center justify-center gap-1.5 rounded-lg border border-[#E6E4DE] bg-white text-xs font-medium text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900 sm:w-11 sm:border-0 sm:bg-transparent"
                    >
                      <Trash2 className="h-4 w-4" />
                      <span className="sm:hidden">Remove note</span>
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Optional resolution note + action buttons */}
          <div className="space-y-2.5">
            <input
              type="text"
              aria-label="Staff resolution note"
              placeholder="Optional staff resolution note (e.g. routed to maintenance)"
              value={resolutionNote}
              disabled={resolveMutation.isPending}
              onChange={(e) => setResolutionNote(e.target.value)}
              className="h-10 w-full rounded-xl border border-[#E6E4DE] bg-white px-3 text-xs text-zinc-900 placeholder:text-zinc-400"
            />
            <div className="flex flex-col gap-2 sm:flex-row">
              <Button
                variant="success"
                size="md"
                className="flex-1"
                disabled={
                  !request.is_current_stay ||
                  resolveMutation.isPending ||
                  (tasks.length === 0 && notes.length === 0)
                }
                onClick={handleApprove}
              >
                <Check className="h-4 w-4" />
                {resolveMutation.isPending ? "Saving..." : "Approve & create"}
              </Button>
              <Button
                variant="outline"
                size="md"
                className="sm:w-auto"
                disabled={resolveMutation.isPending}
                onClick={handleDismiss}
              >
                Dismiss without tasks
              </Button>
            </div>
          </div>
        </div>
      ) : (
        /* Processed / Resolved summary showing actual tasks & notes */
        <div className="mt-3 space-y-2 border-t border-[#EFECE6] pt-3">
          {request.tasks.map((task) => (
            <div
              key={task.id}
              className="flex items-center justify-between gap-2 rounded-lg bg-[#FAF9F7] px-3 py-2 text-xs"
            >
              <span className="font-medium text-zinc-800">
                {task.quantity ? `${task.quantity}x ` : ""}
                {task.description}
              </span>
              <span className="capitalize text-zinc-500">{task.status}</span>
            </div>
          ))}
          {request.notes.map((note) => (
            <div
              key={note.id}
              className="flex items-center justify-between gap-2 rounded-lg bg-[#FAF8F3] px-3 py-2 text-xs text-zinc-700"
            >
              <span>{note.content}</span>
              <span className="text-zinc-500">
                {note.valid_until ? "Today" : "Stay"}
              </span>
            </div>
          ))}
          {request.resolution_note ? (
            <p className="flex items-center gap-1.5 text-xs text-zinc-500">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-700" />
              {request.resolution_note}
            </p>
          ) : null}
        </div>
      )}
    </article>
  );
}

function StatusPill({ request }: { request: GuestRequest }) {
  switch (request.processing_state) {
    case "processing":
      return <Tag tone="slate">Processing...</Tag>;
    case "interrupted":
      return <Tag tone="amber">Interrupted — needs recovery</Tag>;
    case "needs_review":
      return <Tag tone="amber">Needs review</Tag>;
    case "processed":
      return <Tag tone="neutral">Processed</Tag>;
    case "resolved":
      return <Tag tone="neutral">Resolved</Tag>;
  }
}
