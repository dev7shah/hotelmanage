import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, ArrowRight, BedDouble, CalendarClock, Check, ChevronRight, ConciergeBell,
  Droplets, Layers, MessageCircle, Minus, Moon, Plus, Sparkles,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";

import { ApiError, fetchGuestPortal, startGuestDemo, submitPortalRequest } from "@/lib/api";
import { createHotelFormatters, formatRelativeAge } from "@/lib/hotel-time";
import { useClock } from "@/lib/use-clock";
import type { GuestPortal, GuestReceipt, GuestRequestDraft, PortalRequestPayload, QuickAction } from "@/types/api";

const SESSION_STORAGE_KEY = "butler.in-room-session";
const SERVICES = [
  { action: "towels", name: "Fresh towels", hint: "A fresh set to your door", icon: Droplets, quantity: true },
  { action: "pillows", name: "Extra pillows", hint: "A little extra comfort", icon: BedDouble, quantity: true },
  { action: "blankets", name: "Extra blankets", hint: "An extra layer for your room", icon: Layers, quantity: true },
  { action: "toiletries", name: "Toiletries", hint: "Replenish bathroom essentials", icon: Sparkles, quantity: true },
  { action: "clean_room", name: "Room cleaning", hint: "Ask for a room refresh", icon: ConciergeBell, quantity: false },
  { action: "skip_cleaning", name: "Skip cleaning today", hint: "Keep your room undisturbed", icon: Moon, quantity: false },
] as const;

const primaryButton = "inline-flex min-h-12 items-center justify-center gap-2 rounded-full bg-[#432e3b] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#5a3d50] disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#67465d]";

function currentToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(SESSION_STORAGE_KEY);
}

function errorMessage(error: unknown, fallback: string) {
  if (error instanceof ApiError && error.status < 500) return error.message;
  return fallback;
}

export function GuestPage() {
  const [searchParams] = useSearchParams();
  const { hash, pathname, search } = useLocation();
  const navigate = useNavigate();
  const linkToken = new URLSearchParams(hash.slice(1)).get("session");
  const [savedToken, setSavedToken] = useState(currentToken);
  const [endedToken, setEndedToken] = useState<string | null>(null);
  const token = linkToken ?? savedToken;
  const isDemoEntry = searchParams.get("demo") === "1";

  useEffect(() => {
    if (linkToken) {
      window.sessionStorage.setItem(SESSION_STORAGE_KEY, linkToken);
      setSavedToken(linkToken);
      navigate({ pathname, search }, { replace: true });
    }
  }, [linkToken, navigate, pathname, search]);

  const demo = useMutation({
    mutationFn: startGuestDemo,
    onSuccess: ({ token: newToken }) => {
      window.sessionStorage.setItem(SESSION_STORAGE_KEY, newToken);
      setSavedToken(newToken);
    },
  });

  const portalQuery = useQuery({
    queryKey: ["guest-portal", token],
    queryFn: () => fetchGuestPortal(token!),
    enabled: token !== null,
    gcTime: 0,
    refetchInterval: 10_000,
    retry: (failures, error) => !(error instanceof ApiError && error.status === 401) && failures < 1,
  });
  const now = useClock(portalQuery.data?.clock);
  const portal = portalQuery.data?.portal;
  const sessionEnded = (token !== null && endedToken === token)
    || (portalQuery.error instanceof ApiError && portalQuery.error.status === 401);

  function endSession() {
    window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
    setEndedToken(token);
  }

  if (portal && token && !sessionEnded) {
    return (
      <GuestWorkspace
        key={token}
        portal={portal}
        token={token}
        now={now}
        refreshFailed={portalQuery.isError}
        onRetry={() => void portalQuery.refetch()}
        onSessionEnd={endSession}
      />
    );
  }

  return (
    <main className="grid min-h-dvh place-items-center bg-[#f8f3ed] px-5 py-10 text-[#32252c]">
      <div className="w-full max-w-md rounded-[2rem] border border-[#e8ddd4] bg-[#fffaf6] p-7 sm:p-10">
        <ConciergeBell className="mb-5 h-8 w-8 text-[#795b6d]" aria-hidden="true" />
        <h1 className="font-serif text-4xl">Room service</h1>
        {!token ? (
          <p className="mt-3 leading-relaxed text-[#65555c]">
            {isDemoEntry ? "Try room service from a fictional hotel room." : "Open the private room link provided for this stay."}
          </p>
        ) : sessionEnded ? (
          <p className="mt-3 leading-relaxed text-[#65555c]" role="alert">
            This room session has ended. Open a new room link to continue.
          </p>
        ) : portalQuery.isError ? (
          <p className="mt-3 leading-relaxed text-[#65555c]" role="alert">
            Room service could not connect. Please try again.
          </p>
        ) : <p className="mt-3 text-[#65555c]" role="status">Opening your room…</p>}
        {isDemoEntry && (!token || sessionEnded) ? (
          <button type="button" disabled={demo.isPending} className={`mt-6 ${primaryButton}`} onClick={() => demo.mutate()}>
            {demo.isPending ? "Opening demo…" : "Start guest demo"}<ArrowRight className="h-4 w-4" aria-hidden="true" />
          </button>
        ) : token && portalQuery.isError && !sessionEnded ? (
          <button type="button" className={`mt-6 ${primaryButton}`} onClick={() => void portalQuery.refetch()}>Try again</button>
        ) : null}
        {demo.isError ? (
          <p className="mt-3 text-sm text-red-800" role="alert">
            {errorMessage(demo.error, "Could not open the guest demo. Please try again.")}
          </p>
        ) : null}
        {isDemoEntry ? (
          <Link className="mt-5 flex min-h-11 w-fit items-center gap-2 text-sm font-medium underline-offset-4 hover:underline" to="/demo">
            <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to demo entry
          </Link>
        ) : null}
      </div>
    </main>
  );
}

export function GuestWorkspace({
  portal, token, now, refreshFailed, onRetry, onSessionEnd,
}: {
  portal: GuestPortal;
  token: string;
  now: number;
  refreshFailed: boolean;
  onRetry: () => void;
  onSessionEnd: () => void;
}) {
  const queryClient = useQueryClient();
  const formatters = useMemo(() => createHotelFormatters(portal.hotel_timezone), [portal.hotel_timezone]);
  const [selected, setSelected] = useState<QuickAction | null>(null);
  const [quantity, setQuantity] = useState(1);
  const [message, setMessage] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const previousAttempt = useRef<{ draft: string; id: string } | null>(null);
  const quickForm = useRef<HTMLFormElement>(null);
  const chosen = SERVICES.find((service) => service.action === selected);

  const send = useMutation({
    mutationFn: (payload: PortalRequestPayload) => submitPortalRequest(token, payload),
    onSuccess: (receipt, payload) => {
      previousAttempt.current = null;
      setConfirmation(receipt.fulfillment === "preference_saved" ? "Your preference was saved." : "Your request was received.");
      if (payload.kind === "quick") setSelected(null);
      else setMessage("");
      queryClient.setQueryData<Awaited<ReturnType<typeof fetchGuestPortal>>>(["guest-portal", token], (current) => {
        if (!current) return current;
        const requests = [receipt, ...current.portal.requests.filter((request) => request.id !== receipt.id)];
        return { ...current, portal: { ...current.portal, requests } };
      });
      void queryClient.invalidateQueries({ queryKey: ["guest-portal", token] });
      void queryClient.invalidateQueries({ queryKey: ["rooms"] });
      void queryClient.invalidateQueries({ queryKey: ["guest-requests"] });
      void queryClient.invalidateQueries({ queryKey: ["room"] });
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "IDEMPOTENCY_CONFLICT") {
        previousAttempt.current = null;
      }
      if (error instanceof ApiError && ["STAY_ENDED", "INVALID_GUEST_SESSION", "STAY_CHANGED", "ROOM_NOT_OCCUPIED"].includes(error.code)) {
        onSessionEnd();
      }
    },
  });

  function submit(draft: GuestRequestDraft) {
    const key = JSON.stringify(draft);
    if (previousAttempt.current?.draft !== key) {
      const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
      previousAttempt.current = { draft: key, id };
    }
    setConfirmation("");
    send.mutate({ ...draft, request_id: previousAttempt.current.id });
  }

  function selectAction(action: QuickAction) {
    setSelected(action);
    setQuantity(1);
    send.reset();
    setConfirmation("");
  }

  useEffect(() => {
    if (selected) {
      quickForm.current?.scrollIntoView({ block: "nearest" });
      quickForm.current?.focus({ preventScroll: true });
    }
  }, [selected]);

  function submitMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (message.trim()) submit({ kind: "message", message: message.trim() });
  }

  const requestFeedback = send.isError ? (
    <p role="alert" className="mt-3 rounded-xl bg-red-50 px-3 py-2 text-sm text-red-800">
      {errorMessage(send.error, "We could not confirm receipt. Try sending again.")}
    </p>
  ) : confirmation ? (
    <p role="status" className="mt-3 flex items-center gap-2 rounded-xl bg-[#e7efe5] p-3 text-sm font-medium text-[#2f5139]">
      <Check className="h-4 w-4 shrink-0" aria-hidden="true" />{confirmation}
    </p>
  ) : null;

  return (
    <main className="min-h-dvh bg-[#f8f3ed] px-4 py-4 text-[#32252c] sm:px-7 sm:py-7 lg:px-10">
      <div className="mx-auto max-w-6xl">
        <header className="overflow-hidden rounded-[1.75rem] bg-[#392631] p-5 text-[#fff8f1] sm:p-8 lg:p-10">
          <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
            <span className="inline-flex items-center gap-2 text-sm font-semibold text-[#eddbd2]">
              <ConciergeBell className="h-[18px] w-[18px]" aria-hidden="true" /> Butler Room Service
            </span>
            <time dateTime={new Date(now).toISOString()} title={portal.hotel_timezone} className="inline-flex items-center gap-2 text-sm text-[#eddbd2]">
              <CalendarClock className="h-4 w-4" aria-hidden="true" />
              <span>{formatters.date.format(now)}</span><span className="tabular-nums">{formatters.time.format(now)}</span>
            </time>
          </div>
          <h1 className="mt-7 font-serif text-4xl leading-tight sm:text-5xl">Welcome to room {portal.room_number}.</h1>
          <p className="mt-2 text-base text-[#e8d7df]">What can we bring you?</p>
          {portal.demo ? (
            <Link className="mt-4 inline-flex min-h-11 items-center gap-2 text-sm text-[#eddbd2] underline decoration-[#b795a7] underline-offset-4" to="/demo">
              <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Exit guest demo
            </Link>
          ) : null}
        </header>

        <div className="mt-5 grid items-start gap-5 lg:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
          <section className="rounded-[1.5rem] border border-[#e9ded4] bg-[#fffaf6] p-4 sm:p-6" aria-labelledby="guest-essentials">
            <h2 id="guest-essentials" className="font-serif text-2xl">Housekeeping essentials</h2>
            <div className="mt-4 grid grid-cols-2 gap-2.5 sm:gap-3">
              {SERVICES.map(({ action, name, hint, icon: Icon }) => (
                <button
                  key={action} type="button" disabled={send.isPending} aria-pressed={selected === action}
                  className="group min-w-0 rounded-2xl border border-[#eadfd6] bg-[#fffcf8] p-3 text-left hover:border-[#ae8d9b] aria-pressed:border-[#79596c] aria-pressed:bg-[#f6eaf0] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#67465d] sm:p-4"
                  onClick={() => selectAction(action)}
                >
                  <div className="mb-2 flex items-center justify-between gap-1">
                    <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#eee1e8] text-[#63465a]">
                      <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
                    </span>
                    <ChevronRight className="h-4 w-4 shrink-0 text-[#795b6d]" aria-hidden="true" />
                  </div>
                  <span className="block break-words text-sm font-semibold sm:text-base">{name}</span>
                  <span className="mt-1 hidden text-sm leading-snug text-[#6b575f] sm:block">{hint}</span>
                </button>
              ))}
            </div>

            {chosen ? (
              <form
                ref={quickForm} tabIndex={-1}
                className="mt-4 flex flex-wrap items-end justify-between gap-3 rounded-2xl border border-[#e6d6df] bg-[#f8eef2] p-3"
                onSubmit={(event) => {
                  event.preventDefault();
                  submit({ kind: "quick", action: chosen.action, ...(chosen.quantity ? { quantity } : {}) });
                }}
                aria-label={chosen.name}
              >
                <div>
                  <p className="text-sm font-semibold">{chosen.name}</p>
                  {chosen.quantity ? (
                    <div className="mt-1 flex items-center gap-2">
                      <button type="button" aria-label="Decrease quantity" className="flex h-11 w-11 items-center justify-center rounded-full border border-[#b79dab] disabled:opacity-40" disabled={quantity === 1 || send.isPending} onClick={() => setQuantity(quantity - 1)}><Minus className="h-4 w-4" /></button>
                      <output aria-label="Quantity" className="w-5 text-center tabular-nums">{quantity}</output>
                      <button type="button" aria-label="Increase quantity" className="flex h-11 w-11 items-center justify-center rounded-full border border-[#b79dab] disabled:opacity-40" disabled={quantity === 5 || send.isPending} onClick={() => setQuantity(quantity + 1)}><Plus className="h-4 w-4" /></button>
                    </div>
                  ) : null}
                </div>
                <button type="submit" disabled={send.isPending} className={primaryButton}>
                  {send.isPending ? "Sending…" : "Confirm request"}
                </button>
              </form>
            ) : null}
            {send.variables?.kind === "quick" ? requestFeedback : null}

            <form className="mt-6 border-t border-[#eaddd4] pt-5" onSubmit={submitMessage}>
              <label className="flex items-center gap-2 font-serif text-xl" htmlFor="guest-message">
                <MessageCircle className="h-[18px] w-[18px] text-[#795b6d]" aria-hidden="true" /> Something else?
              </label>
              <textarea
                id="guest-message" rows={3} maxLength={1000} value={message} disabled={send.isPending}
                placeholder="Tell us what you need from housekeeping."
                onChange={(event) => setMessage(event.target.value)}
                className="mt-2 w-full resize-y rounded-xl border border-[#d9c9c1] bg-white p-3 text-base placeholder:text-[#77666c] focus-visible:outline-2 focus-visible:outline-[#67465d]"
              />
              <button type="submit" disabled={send.isPending || !message.trim()} className={`mt-2 ${primaryButton}`}>
                Send message <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </button>
            </form>
            {send.variables?.kind === "message" ? requestFeedback : null}
          </section>

          <section className="rounded-[1.5rem] border border-[#e9ded4] bg-[#fffaf6] p-4 sm:p-6" aria-labelledby="guest-requests">
            <h2 id="guest-requests" className="font-serif text-2xl">Your requests</h2>
            {refreshFailed ? (
              <div className="mt-3 text-sm text-red-800" role="alert">
                Showing the last available updates. <button className="min-h-11 px-1 underline" type="button" onClick={onRetry}>Refresh</button>
              </div>
            ) : null}
            {portal.requests.length ? (
              <ol className="mt-3 divide-y divide-[#eadfd6]">
                {portal.requests.map((receipt) => <Receipt key={receipt.id} receipt={receipt} now={now} />)}
              </ol>
            ) : <p className="mt-3 text-sm leading-relaxed text-[#65555c]">Requests and their updates will appear here.</p>}
          </section>
        </div>
      </div>
    </main>
  );
}

function Receipt({ receipt, now }: { receipt: GuestReceipt; now: number }) {
  const labels = {
    waiting: receipt.processing === "reviewing" ? "With housekeeping" : "Received",
    queued: "Queued for housekeeping",
    in_progress: "Partly fulfilled",
    completed: "Completed",
    preference_saved: "Preference saved",
    closed: "Closed",
  };
  return (
    <li className="py-3">
      <p className="text-sm font-medium [overflow-wrap:anywhere]">{receipt.message}</p>
      <div className="mt-1 flex flex-wrap items-center justify-between gap-x-2 gap-y-1 text-xs text-[#65555c]">
        <span className="rounded-full bg-[#f1e7ed] px-2.5 py-1 font-medium text-[#543749]">{labels[receipt.fulfillment]}</span>
        <time dateTime={receipt.created_at} className="tabular-nums">{formatRelativeAge(receipt.created_at, now)}</time>
      </div>
    </li>
  );
}
