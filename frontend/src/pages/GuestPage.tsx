import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { ApiError, fetchGuestDemoRoom, submitGuestRequest } from "@/lib/api";

export function GuestPage() {
  const queryClient = useQueryClient();
  const roomQuery = useQuery({ queryKey: ["guest-demo-room"], queryFn: fetchGuestDemoRoom });
  const room = roomQuery.data;
  const [message, setMessage] = useState("");
  const attempt = useRef<{ stayId: string; message: string; id: string } | null>(null);
  const send = useMutation({
    mutationFn: submitGuestRequest,
    onSuccess: () => {
      setMessage("");
      attempt.current = null;
      void queryClient.invalidateQueries({ queryKey: ["rooms"] });
      void queryClient.invalidateQueries({ queryKey: ["room"] });
      void queryClient.invalidateQueries({ queryKey: ["guest-requests"] });
    },
    onError: (error) => {
      if (error instanceof ApiError && ["ROOM_NOT_FOUND", "ROOM_NOT_OCCUPIED", "STAY_CHANGED"].includes(error.code)) {
        attempt.current = null;
        void roomQuery.refetch();
      }
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = message.trim();
    if (!room || !text || send.isPending || roomQuery.isFetching) return;

    if (attempt.current?.stayId !== room.stay_id || attempt.current.message !== text) {
      attempt.current = { stayId: room.stay_id, message: text, id: crypto.randomUUID() };
    }
    send.mutate({ room_id: room.room_id, stay_id: room.stay_id, message: text, external_message_id: attempt.current.id });
  }

  return (
    <main className="min-h-dvh bg-[#f8f3ed] px-4 py-8 text-[#32252c] sm:py-12">
      <div className="mx-auto max-w-xl">
        <Link to="/staff" className="mb-4 inline-flex min-h-11 items-center gap-2 text-sm font-medium underline-offset-4 hover:underline">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to the board
        </Link>
        <section className="rounded-3xl border border-[#e9ded4] bg-[#fffaf6] p-5 sm:p-8">
          <p className="text-sm font-medium text-[#795b6d]">Guest demo</p>
          <h1 className="mt-2 font-serif text-4xl">Housekeeping request</h1>
          {roomQuery.isPending ? <p role="status" className="mt-4">Finding an occupied room…</p> : null}
          {roomQuery.isError ? (
            <div role="alert" className="mt-4 text-sm text-red-800">
              <p>{roomQuery.error.message}</p>
              <Button variant="outline" className="mt-2" onClick={() => void roomQuery.refetch()}>Try again</Button>
            </div>
          ) : null}
          {room && !roomQuery.isError ? (
            <form className="mt-5" onSubmit={submit}>
              <p className="mb-4 text-sm text-[#65555c]">Sending from room {room.number}</p>
              <label htmlFor="guest-message" className="text-sm font-medium">What can housekeeping help with?</label>
              <textarea
                id="guest-message" rows={4} maxLength={1000} value={message} disabled={send.isPending}
                placeholder="Can I have extra towels, and please skip cleaning today?"
                onChange={(event) => { setMessage(event.target.value); send.reset(); }}
                className="mt-2 w-full resize-y rounded-xl border border-[#d9c9c1] bg-white p-3 text-base"
              />
              <Button type="submit" className="mt-2" disabled={!message.trim() || send.isPending || roomQuery.isFetching}>
                {send.isPending ? "Sending…" : "Send request"}
              </Button>
            </form>
          ) : null}
          {send.isError ? <p role="alert" className="mt-3 text-sm text-red-800">{send.error.message}</p> : null}
          {send.isSuccess ? (
            <p role="status" className="mt-3 text-sm font-medium text-green-900">
              {send.data.processing_state === "needs_review"
                ? "Request received. Housekeeping will review it."
                : "Request received."}
            </p>
          ) : null}
        </section>
      </div>
    </main>
  );
}
