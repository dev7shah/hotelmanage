import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Clock, Send } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { AppHeader } from "@/components/AppHeader";
import { Tag } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiError, fetchRooms, submitGuestRequest } from "@/lib/api";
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
  const [selectedRoomId, setSelectedRoomId] = useState<string>("");
  const [message, setMessage] = useState("");
  const [submissionKey, setSubmissionKey] = useState<string>(createSubmissionId);
  const [lastSubmitted, setLastSubmitted] = useState<GuestRequest | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const occupiedRoomsQuery = useQuery({
    queryKey: ["rooms", "occupied"],
    queryFn: () => fetchRooms("occupied"),
  });

  const occupiedRooms = occupiedRoomsQuery.data ?? [];

  useEffect(() => {
    if (occupiedRooms.length > 0 && !selectedRoomId) {
      setSelectedRoomId(String(occupiedRooms[0].id));
    } else if (
      occupiedRooms.length > 0 &&
      !occupiedRooms.some((r) => String(r.id) === selectedRoomId)
    ) {
      setSelectedRoomId(String(occupiedRooms[0].id));
    }
  }, [occupiedRooms, selectedRoomId]);

  const submitMutation = useMutation({
    mutationFn: () =>
      submitGuestRequest({
        room_id: Number(selectedRoomId),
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
      // Keep the same submissionKey so retrying this failed request is idempotent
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

  function handleRoomChange(nextRoomId: string) {
    setSelectedRoomId(nextRoomId);
    setFormError(null);
    setSubmissionKey(createSubmissionId());
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedRoomId) {
      setFormError("Please select an occupied room.");
      return;
    }
    if (!message.trim()) {
      setFormError("Please enter a request message.");
      return;
    }
    submitMutation.mutate();
  }

  return (
    <div className="min-h-screen w-full overflow-x-hidden bg-[#FAF9F7]">
      <AppHeader />

      <main className="mx-auto max-w-xl px-4 py-6 sm:px-6">
        <div className="rounded-2xl border border-[#E6E4DE] bg-white p-5 sm:p-6">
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
              Unable to load occupied rooms. Please refresh and try again.
            </div>
          ) : occupiedRoomsQuery.isPending ? (
            <div className="mt-4 space-y-3">
              <div className="h-11 animate-pulse rounded-xl bg-zinc-100" />
              <div className="h-28 animate-pulse rounded-xl bg-zinc-100" />
            </div>
          ) : occupiedRooms.length === 0 ? (
            <div className="mt-4 rounded-xl border border-dashed border-[#E6E4DE] p-6 text-center text-xs text-zinc-600">
              No occupied rooms are currently checked in.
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
                  value={selectedRoomId}
                  disabled={submitMutation.isPending}
                  onChange={(e) => handleRoomChange(e.target.value)}
                  className="mt-1.5 min-h-11 w-full rounded-xl border border-[#E6E4DE] bg-white px-3 text-sm font-medium text-zinc-900 focus:border-zinc-900 focus:outline-none"
                >
                  {occupiedRooms.map((room) => (
                    <option key={room.id} value={room.id}>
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
                      className="rounded-lg border border-[#E6E4DE] bg-[#FAF9F7] px-2.5 py-1 text-left text-[11px] text-zinc-600 hover:border-zinc-400 hover:text-zinc-900"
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
                disabled={submitMutation.isPending || !message.trim()}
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

        {/* Submission outcome feedback */}
        {lastSubmitted ? (
          <section
            aria-live="polite"
            className="mt-4 rounded-2xl border border-[#E6E4DE] bg-white p-5"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                {lastSubmitted.status === "processed" ? (
                  <CheckCircle2 className="h-5 w-5 text-emerald-700" />
                ) : (
                  <Clock className="h-5 w-5 text-amber-700" />
                )}
                <h2 className="text-sm font-semibold text-zinc-900">
                  {lastSubmitted.status === "processed"
                    ? `Received for Room ${lastSubmitted.room_number}`
                    : `Saved for staff review — Room ${lastSubmitted.room_number}`}
                </h2>
              </div>
              <Tag tone={lastSubmitted.status === "processed" ? "neutral" : "amber"}>
                {lastSubmitted.status === "processed" ? "Processed" : "Needs review"}
              </Tag>
            </div>

            <p className="mt-2 text-xs text-zinc-600">
              “{lastSubmitted.original_message}”
            </p>

            {lastSubmitted.status === "processed" ? (
              <div className="mt-3 space-y-1.5 border-t border-[#EFECE6] pt-3">
                {lastSubmitted.tasks.map((task) => (
                  <div
                    key={task.id}
                    className="flex items-center justify-between rounded-lg bg-[#FAF9F7] px-3 py-2 text-xs text-zinc-800"
                  >
                    <span>
                      Task: {task.quantity ? `${task.quantity}x ` : ""}
                      {task.description}
                    </span>
                    <span className="text-zinc-500">Pending</span>
                  </div>
                ))}
                {lastSubmitted.notes.map((note) => (
                  <div
                    key={note.id}
                    className="flex items-center justify-between rounded-lg bg-[#FAF8F3] px-3 py-2 text-xs text-zinc-800"
                  >
                    <span>Note: {note.content}</span>
                    <span className="text-zinc-500">
                      {note.valid_until ? "Today" : "Stay"}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-3 rounded-xl border border-amber-200 bg-[#FFFBEB] px-3 py-2 text-xs text-amber-900">
                Your message was saved and forwarded to our housekeeping desk for confirmation.
              </p>
            )}

            <div className="mt-3 flex gap-3 text-xs font-medium">
              <Link to="/" className="text-zinc-900 underline underline-offset-2">
                View on Board
              </Link>
              <Link to="/inbox" className="text-zinc-600 underline underline-offset-2">
                Open Inbox
              </Link>
            </div>
          </section>
        ) : null}
      </main>
    </div>
  );
}
