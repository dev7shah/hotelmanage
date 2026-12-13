import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Send,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { AppHeader } from "@/components/AppHeader";
import { Tag } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DemoResetDialog } from "@/features/demo/DemoResetDialog";
import {
  ApiError,
  fetchGuestRequest,
  fetchRooms,
  submitGuestRequest,
} from "@/lib/api";
import type { GuestRequest } from "@/types/api";

const SAMPLE_PROMPTS = [
  "Can I have extra towels, and please skip cleaning today?",
  "Please deliver 2 extra pillows and fresh soap.",
  "Can someone check the AC and maybe bring hangers later?",
];

function createSubmissionId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `web_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
}

export function GuestPage() {
  const queryClient = useQueryClient();
  const [selectedStayId, setSelectedStayId] = useState("");
  const [message, setMessage] = useState("");
  const [submissionKey, setSubmissionKey] = useState<string>(createSubmissionId);
  const [lastSubmitted, setLastSubmitted] = useState<GuestRequest | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const occupiedRoomsQuery = useQuery({
    queryKey: ["rooms", "occupied"],
    queryFn: () => fetchRooms("occupied"),
  });

  const occupiedRooms = occupiedRoomsQuery.data ?? [];
  const selectedRoom = occupiedRooms.find((room) => room.current_stay_id === selectedStayId);

  // Poll automatically when an idempotent retry returned an in-flight request
  const liveRequestQuery = useQuery({
    queryKey: ["guest-request", lastSubmitted?.id],
    queryFn: () => fetchGuestRequest(lastSubmitted!.id),
    enabled: lastSubmitted?.processing_state === "processing",
    refetchInterval: 1500,
  });

  useEffect(() => {
    const updated = liveRequestQuery.data;
    if (updated && updated.processing_state !== lastSubmitted?.processing_state) {
      setLastSubmitted(updated);
      void Promise.all([
        queryClient.invalidateQueries({ queryKey: ["rooms"] }),
        queryClient.invalidateQueries({ queryKey: ["room", updated.room_id] }),
        queryClient.invalidateQueries({ queryKey: ["guest-requests"] }),
      ]);
    }
  }, [liveRequestQuery.data, lastSubmitted?.processing_state, queryClient]);

  const submitMutation = useMutation({
    mutationFn: (roomId: number) =>
      submitGuestRequest({
        room_id: roomId,
        stay_id: selectedStayId,
        message: message.trim(),
        channel: "web",
        external_message_id: submissionKey,
      }),
    onSuccess: async (created) => {
      setFormError(null);
      setLastSubmitted(created);
      setMessage("");
      setSubmissionKey(createSubmissionId());
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["rooms"] }),
        queryClient.invalidateQueries({ queryKey: ["room", created.room_id] }),
        queryClient.invalidateQueries({ queryKey: ["guest-requests"] }),
      ]);
    },
    onError: (err) => {
      // Keep the same submissionKey for transient retries; rotate only on explicit ID conflict
      if (err instanceof ApiError && err.code === "IDEMPOTENCY_CONFLICT") {
        setSubmissionKey(createSubmissionId());
      }
      if (err instanceof ApiError && ["ROOM_NOT_FOUND", "ROOM_NOT_OCCUPIED", "STAY_CHANGED"].includes(err.code)) {
        setSelectedStayId("");
        void occupiedRoomsQuery.refetch();
      }
      const msg =
        err instanceof ApiError ? err.message : "Could not send request. Please retry.";
      setFormError(msg);
    },
  });

  function handleMessageChange(nextText: string) {
    setMessage(nextText);
    setFormError(null);
    setSubmissionKey(createSubmissionId());
  }

  function handleRoomChange(nextStayId: string) {
    setSelectedStayId(nextStayId);
    setFormError(null);
    setSubmissionKey(createSubmissionId());
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedRoom) {
      setFormError("Please select an occupied room.");
      return;
    }
    if (!message.trim()) {
      setFormError("Please enter a request message.");
      return;
    }
    submitMutation.mutate(selectedRoom.id);
  }

  return (
    <div className="min-h-screen w-full overflow-x-hidden bg-[#FAF9F7]">
      <AppHeader />

      <main className="mx-auto max-w-xl px-4 py-5 sm:px-6 sm:py-6">
        <div className="rounded-2xl border border-[#E6E4DE] bg-white p-4 sm:p-6">
          <div className="border-b border-[#EFECE6] pb-4">
            <h1 className="text-base font-semibold tracking-tight text-zinc-900">
              Guest Request Portal
            </h1>
            <p className="mt-1 text-xs text-zinc-500">
              Simulates an in-room guest message routed through Butler’s housekeeping extraction
              pipeline.
            </p>
          </div>

          {occupiedRoomsQuery.isError ? (
            <div
              role="alert"
              className="mt-4 rounded-xl border border-red-200 bg-red-50 p-4 text-xs text-red-800"
            >
              <p>Unable to load occupied rooms.</p>
              <Button className="mt-2" variant="outline" onClick={() => void occupiedRoomsQuery.refetch()}>
                Try again
              </Button>
            </div>
          ) : occupiedRoomsQuery.isPending ? (
            <div className="mt-4 space-y-3">
              <div className="h-11 animate-pulse rounded-xl bg-zinc-100" />
              <div className="h-28 animate-pulse rounded-xl bg-zinc-100" />
            </div>
          ) : occupiedRooms.length === 0 ? (
            <div className="mt-4 space-y-3 rounded-xl border border-dashed border-[#E6E4DE] p-6 text-center text-xs text-zinc-600">
              <p>No occupied rooms are currently checked in.</p>
              <div className="flex flex-wrap items-center justify-center gap-2">
                <DemoResetDialog
                  triggerLabel="Reset demo data"
                  triggerVariant="secondary"
                  onResetComplete={() => setLastSubmitted(null)}
                />
                <Link
                  to="/"
                  className="inline-flex min-h-10 items-center rounded-lg border border-[#E6E4DE] bg-white px-3 text-xs font-medium text-zinc-800 hover:bg-[#FAF9F7]"
                >
                  Open Board
                </Link>
              </div>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="mt-4 space-y-4">
              <div>
                <label
                  htmlFor="guest-room-select"
                  className="block text-xs font-semibold uppercase tracking-wide text-zinc-500"
                >
                  Your Room
                </label>
                <select
                  id="guest-room-select"
                  value={selectedRoom?.current_stay_id ?? ""}
                  disabled={submitMutation.isPending}
                  onChange={(e) => handleRoomChange(e.target.value)}
                  className="mt-1.5 min-h-11 w-full rounded-xl border border-[#E6E4DE] bg-white px-3 text-sm font-medium text-zinc-900 focus:border-zinc-900 focus:outline-none"
                >
                  <option value="">Select an occupied room</option>
                  {occupiedRooms.map((room) => (
                    <option key={room.id} value={room.current_stay_id ?? ""}>
                      Room {room.number} · {room.room_type}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <div className="flex items-center justify-between">
                  <label
                    htmlFor="guest-message-input"
                    className="block text-xs font-semibold uppercase tracking-wide text-zinc-500"
                  >
                    Request Message
                  </label>
                  <span className="tabular-nums text-[11px] text-zinc-400">
                    {message.length}/1000
                  </span>
                </div>
                <textarea
                  id="guest-message-input"
                  rows={4}
                  maxLength={1000}
                  disabled={submitMutation.isPending}
                  placeholder="Ask for towels, pillows, cleaning preferences, or other housekeeping help..."
                  value={message}
                  onChange={(e) => handleMessageChange(e.target.value)}
                  className="mt-1.5 w-full rounded-xl border border-[#E6E4DE] bg-white p-3 text-sm text-zinc-900 placeholder:text-zinc-400 focus:border-zinc-900 focus:outline-none"
                />

                <div className="mt-2 flex flex-wrap gap-1.5">
                  {SAMPLE_PROMPTS.map((sample) => (
                    <button
                      key={sample}
                      type="button"
                      disabled={submitMutation.isPending}
                      onClick={() => handleMessageChange(sample)}
                      className="min-h-11 rounded-lg border border-[#E6E4DE] bg-[#FAF9F7] px-3 py-2 text-left text-xs leading-snug text-zinc-700 hover:border-zinc-400 hover:text-zinc-900"
                    >
                      {sample}
                    </button>
                  ))}
                </div>
              </div>

              {formError ? (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-800"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{formError}</span>
                </div>
              ) : null}

              <Button
                type="submit"
                variant="primary"
                size="lg"
                className="w-full"
                disabled={submitMutation.isPending || !selectedRoom || !message.trim()}
              >
                <Send className="h-4 w-4" />
                {submitMutation.isPending
                  ? "Sending request..."
                  : formError
                    ? "Retry request"
                    : "Send request"}
              </Button>
            </form>
          )}
        </div>

        {/* Authoritative outcome feedback covering all 5 lifecycle states */}
        {lastSubmitted ? <GuestSubmissionOutcome request={lastSubmitted} /> : null}
      </main>
    </div>
  );
}

function GuestSubmissionOutcome({ request }: { request: GuestRequest }) {
  const showWorkItems =
    request.processing_state === "processed" || request.processing_state === "resolved";

  const statusMeta = (() => {
    switch (request.processing_state) {
      case "processing":
        return {
          icon: <Clock className="h-5 w-5 shrink-0 text-slate-600" />,
          heading: `Processing request — Room ${request.room_number}`,
          tone: "slate" as const,
          label: "Processing...",
        };
      case "processed":
        return {
          icon: <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-700" />,
          heading: `Received for Room ${request.room_number}`,
          tone: "neutral" as const,
          label: "Processed",
        };
      case "interrupted":
        return {
          icon: <AlertTriangle className="h-5 w-5 shrink-0 text-amber-700" />,
          heading: `Saved for desk review — Room ${request.room_number}`,
          tone: "amber" as const,
          label: "Interrupted — needs review",
        };
      case "needs_review":
        return {
          icon: <Clock className="h-5 w-5 shrink-0 text-amber-700" />,
          heading: `Saved for staff review — Room ${request.room_number}`,
          tone: "amber" as const,
          label: "Needs review",
        };
      case "resolved":
        return {
          icon: <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-700" />,
          heading: `Resolved by housekeeping — Room ${request.room_number}`,
          tone: "slate" as const,
          label: "Resolved",
        };
    }
  })();

  return (
    <section
      aria-live="polite"
      data-testid="guest-submission-outcome"
      className="mt-4 rounded-2xl border border-[#E6E4DE] bg-white p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          {statusMeta.icon}
          <h2 className="text-sm font-semibold text-zinc-900">{statusMeta.heading}</h2>
        </div>
        <Tag tone={statusMeta.tone}>{statusMeta.label}</Tag>
      </div>

      <p className="mt-2 break-words text-xs text-zinc-600">“{request.original_message}”</p>

      {request.processing_state === "processing" ? (
        <p className="mt-3 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
          Your message was received and is currently being processed. Status will update
          automatically.
        </p>
      ) : null}

      {request.processing_state === "interrupted" ? (
        <p className="mt-3 rounded-xl border border-amber-200 bg-[#FFFBEB] px-3 py-2 text-xs text-amber-900">
          Automatic processing was interrupted, so your request was safely queued for the
          housekeeping desk to review.
        </p>
      ) : null}

      {request.processing_state === "needs_review" ? (
        <p className="mt-3 rounded-xl border border-amber-200 bg-[#FFFBEB] px-3 py-2 text-xs text-amber-900">
          Your message was saved and forwarded to our housekeeping desk for confirmation.
          {!request.is_current_stay ? " (This room has since checked out.)" : ""}
        </p>
      ) : null}

      {showWorkItems ? (
        <div className="mt-3 space-y-1.5 border-t border-[#EFECE6] pt-3">
          {request.tasks.map((task) => (
            <div
              key={task.id}
              className="flex items-center justify-between gap-2 rounded-lg bg-[#FAF9F7] px-3 py-2 text-xs text-zinc-800"
            >
              <span className="break-words">
                Task: {task.quantity ? `${task.quantity}x ` : ""}
                {task.description}
              </span>
              <span className="shrink-0 capitalize text-zinc-500">{task.status}</span>
            </div>
          ))}
          {request.notes.map((note) => (
            <div
              key={note.id}
              className="flex items-center justify-between gap-2 rounded-lg bg-[#FAF8F3] px-3 py-2 text-xs text-zinc-800"
            >
              <span className="break-words">Note: {note.content}</span>
              <span className="shrink-0 text-zinc-500">
                {note.valid_until ? "Today" : "Stay"}
              </span>
            </div>
          ))}
          {request.processing_state === "resolved" &&
          request.tasks.length === 0 &&
          request.notes.length === 0 ? (
            <p className="rounded-lg bg-[#FAF9F7] px-3 py-2 text-xs text-zinc-600">
              {request.resolution_note ?? "Closed by housekeeping desk without creating tasks."}
            </p>
          ) : request.processing_state === "resolved" && request.resolution_note ? (
            <p className="pt-1 text-xs text-zinc-500">{request.resolution_note}</p>
          ) : null}
        </div>
      ) : null}

      <div className="mt-3 flex flex-wrap gap-3 text-xs font-medium">
        <Link
          to="/"
          className="inline-flex min-h-9 items-center text-zinc-900 underline underline-offset-2"
        >
          View on Board
        </Link>
        <Link
          to="/inbox"
          className="inline-flex min-h-9 items-center text-zinc-600 underline underline-offset-2"
        >
          Open Inbox
        </Link>
      </div>
    </section>
  );
}
