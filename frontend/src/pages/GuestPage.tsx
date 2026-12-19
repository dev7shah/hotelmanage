import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";
import {
  ApiError,
  fetchGuestDemoRoom,
  fetchGuestDemoRooms,
  submitGuestRequest,
} from "@/lib/api";
import { invalidateOperationalQueries } from "@/lib/queries";
import type { GuestDemoRoom, GuestRequestPayload } from "@/types/api";

const draftKey = "butler.guest-request-draft";
type PendingRequest = GuestRequestPayload & { external_message_id: string };

function pendingRequest(): PendingRequest | null {
  try {
    const saved = JSON.parse(
      window.sessionStorage.getItem(draftKey) ?? "null",
    ) as PendingRequest | null;
    return saved &&
      typeof saved.room_id === "number" &&
      typeof saved.stay_id === "string" &&
      typeof saved.message === "string" &&
      typeof saved.external_message_id === "string"
      ? saved
      : null;
  } catch {
    return null;
  }
}

function savePendingRequest(request: PendingRequest | null) {
  try {
    if (request) window.sessionStorage.setItem(draftKey, JSON.stringify(request));
    else window.sessionStorage.removeItem(draftKey);
  } catch {
    // The mounted form can still retry with the same submission ID.
  }
}

function stayChanged(error: Error) {
  return (
    error instanceof ApiError &&
    ["ROOM_NOT_FOUND", "ROOM_NOT_OCCUPIED", "STAY_CHANGED"].includes(error.code)
  );
}

function submitErrorMessage(error: Error) {
  if (stayChanged(error)) {
    return "The guest stay changed. Check the room before sending a new request.";
  }
  if (error instanceof ApiError && error.code === "RATE_LIMIT_EXCEEDED") {
    return "Housekeeping is receiving several requests. Please wait a minute and try again.";
  }
  return "We couldn't confirm receipt. Retry the same request to check whether it was recorded.";
}

export function GuestPage() {
  const queryClient = useQueryClient();
  const roomQuery = useQuery({
    queryKey: ["guest-demo-room"],
    queryFn: fetchGuestDemoRoom,
    refetchOnWindowFocus: false,
  });
  const demoRoomsQuery = useQuery({
    queryKey: ["guest-demo-rooms"],
    queryFn: fetchGuestDemoRooms,
    refetchOnWindowFocus: false,
  });

  const [selectedRoomId, setSelectedRoomId] = useState<number | null>(null);
  const availableRooms: GuestDemoRoom[] = demoRoomsQuery.data ?? [];
  const room =
    (selectedRoomId !== null
      ? availableRooms.find((r) => r.room_id === selectedRoomId)
      : undefined) ??
    roomQuery.data ??
    availableRooms[0];

  const [initialDraft] = useState(pendingRequest);
  const [message, setMessage] = useState(initialDraft?.message ?? "");
  const [notice, setNotice] = useState<string | null>(null);
  const attempt = useRef(initialDraft);
  const submitting = useRef(false);

  function clearDraft(id: string | undefined) {
    if (pendingRequest()?.external_message_id === id) savePendingRequest(null);
    attempt.current = null;
    setMessage("");
  }

  const send = useMutation({
    mutationFn: submitGuestRequest,
    onSuccess: (_, request) => {
      clearDraft(request.external_message_id);
      void invalidateOperationalQueries(queryClient, request.room_id);
    },
    onError: (error, request) => {
      if (stayChanged(error)) {
        clearDraft(request.external_message_id);
        void roomQuery.refetch();
        void demoRoomsQuery.refetch();
      }
    },
    onSettled: () => {
      submitting.current = false;
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = message.trim();
    if (!room || !text || submitting.current || roomQuery.isFetching) return;
    const previous = attempt.current;
    const sameStay = previous?.stay_id === room.stay_id && previous.room_id === room.room_id;
    if (previous?.message === text && !sameStay) {
      clearDraft(previous.external_message_id);
      setNotice("The guest stay changed. Check the room before sending a new request.");
      send.reset();
      return;
    }

    const request =
      sameStay && previous.message === text
        ? previous
        : {
            room_id: room.room_id,
            stay_id: room.stay_id,
            message: text,
            external_message_id: crypto.randomUUID(),
          };
    setNotice(null);
    attempt.current = request;
    savePendingRequest(request);
    submitting.current = true;
    send.mutate(request);
  }

  return (
    <main className="min-h-dvh bg-[#f8f3ed] px-4 py-8 text-[#32252c] sm:py-12">
      <div className="mx-auto max-w-xl">
        <Link
          to="/staff/rooms"
          className="mb-4 inline-flex min-h-11 items-center gap-2 text-sm font-medium underline-offset-4 hover:underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to operations
        </Link>
        <section className="rounded-3xl border border-[#e9ded4] bg-[#fffaf6] p-5 sm:p-8">
          <p className="text-sm font-medium text-[#795b6d]">Guest demo</p>
          <h1 className="mt-2 font-serif text-4xl">Housekeeping request</h1>
          {roomQuery.isPending ? (
            <p role="status" className="mt-4">
              Finding an occupied room…
            </p>
          ) : null}
          {roomQuery.isError ? (
            <div role="alert" className="mt-4 text-sm text-red-800">
              <p>
                {roomQuery.error instanceof ApiError && roomQuery.error.code === "NO_GUEST_ROOM"
                  ? "No demo room has an active guest right now."
                  : "We couldn't load your room. Please try again."}
              </p>
              <Button variant="outline" className="mt-2" onClick={() => void roomQuery.refetch()}>
                Try again
              </Button>
            </div>
          ) : null}
          {room && !roomQuery.isError ? (
            <form className="mt-5" onSubmit={submit}>
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm text-[#65555c]">Sending from room {room.number}</p>
                {availableRooms.length > 1 ? (
                  <label className="flex items-center gap-2 text-xs text-[#65555c]">
                    <span>Demo room:</span>
                    <select
                      aria-label="Choose occupied demo room"
                      value={room.room_id}
                      disabled={send.isPending}
                      onChange={(e) => {
                        setSelectedRoomId(Number(e.target.value));
                        setNotice(null);
                        send.reset();
                      }}
                      className="min-h-9 rounded-lg border border-[#d9c9c1] bg-white px-2 text-xs font-medium text-[#32252c]"
                    >
                      {availableRooms.map((r) => (
                        <option key={r.room_id} value={r.room_id}>
                          Room {r.number}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : null}
              </div>

              <label htmlFor="guest-message" className="text-sm font-medium">
                What can housekeeping help with?
              </label>
              <textarea
                id="guest-message"
                rows={4}
                maxLength={1000}
                value={message}
                disabled={send.isPending}
                placeholder="Can I have extra towels, and please skip cleaning today?"
                onChange={(event) => {
                  setMessage(event.target.value);
                  setNotice(null);
                  send.reset();
                }}
                className="mt-2 w-full resize-y rounded-xl border border-[#d9c9c1] bg-white p-3 text-base"
              />
              <Button
                type="submit"
                className="mt-2"
                disabled={!message.trim() || send.isPending || roomQuery.isFetching}
              >
                {send.isPending
                  ? "Sending…"
                  : send.isError && !stayChanged(send.error)
                    ? "Retry request"
                    : "Send request"}
              </Button>
            </form>
          ) : null}
          {send.isPending ? (
            <p role="status" className="mt-3 text-sm text-[#65555c]">
              Housekeeping is receiving your request…
            </p>
          ) : null}
          {notice || send.isError ? (
            <p role="alert" className="mt-3 text-sm text-red-800">
              {notice ?? (send.isError ? submitErrorMessage(send.error) : null)}
            </p>
          ) : null}
          {send.isSuccess ? (
            <p role="status" className="mt-3 text-sm font-medium text-green-900">
              {["needs_review", "interrupted"].includes(send.data.processing_state)
                ? "Request received. Housekeeping will review it."
                : send.data.processing_state === "processing"
                  ? "Request received. Housekeeping is processing it."
                  : "Request received."}
            </p>
          ) : null}
        </section>
      </div>
    </main>
  );
}
