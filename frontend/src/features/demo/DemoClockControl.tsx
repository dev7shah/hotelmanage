import { Clock, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { createHotelDateTimeInput, createHotelFormatters, getBoardTime } from "@/lib/hotel-time";

const PRESETS = ["11:00", "14:00", "15:00", "16:00"];

interface DemoClockControlProps {
  liveNow: number;
  demoNow: number | null;
  onChange: (now: number | null) => void;
  timeZone: string;
  hotel: ReturnType<typeof createHotelFormatters>;
  input: ReturnType<typeof createHotelDateTimeInput>;
  compact?: boolean;
}

export function DemoClockControl({
  liveNow,
  demoNow,
  onChange,
  timeZone,
  hotel,
  input,
  compact = false,
}: DemoClockControlProps) {
  const [expanded, setExpanded] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const now = getBoardTime(liveNow, demoNow);
  const isDemo = demoNow !== null;

  useEffect(() => {
    if (!expanded) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setExpanded(false);
        toggleRef.current?.focus();
      }
    }
    function onPointerDown(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setExpanded(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onPointerDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onPointerDown);
    };
  }, [expanded]);

  function setTime(instant: number) {
    onChange(instant);
    setDraft(input.format(instant));
    setError(false);
  }

  function apply(value: string) {
    const instant = input.parse(value);
    if (instant === null) {
      setError(true);
      return;
    }
    setTime(instant);
  }

  return (
    <div ref={containerRef} className="relative min-w-0">
      <div className="flex flex-wrap items-center gap-x-2 text-xs text-zinc-600">
        <div className="flex items-center gap-1.5" title={timeZone}>
          <Clock className="h-3.5 w-3.5 shrink-0 text-zinc-500" aria-hidden="true" />
          {isDemo ? (
            <span
              className="rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold text-amber-900"
              role="status"
            >
              Demo
            </span>
          ) : !compact ? (
            <span className="hidden text-zinc-500 sm:inline">
              London<span className="sr-only"> Live Time</span>
            </span>
          ) : null}
          <time
            dateTime={new Date(now).toISOString()}
            className="font-semibold tabular-nums text-zinc-900"
          >
            {hotel.time.format(now)}
          </time>
          {!compact ? (
            <span className="hidden text-zinc-500 sm:inline">{hotel.date.format(now)}</span>
          ) : null}
        </div>
        <button
          ref={toggleRef}
          type="button"
          aria-expanded={expanded}
          aria-controls="demo-clock-settings"
          aria-label="Demo clock"
          onClick={() => {
            if (!expanded) {
              setDraft(input.format(now));
              setError(false);
            }
            setExpanded(!expanded);
          }}
          className="inline-flex min-h-11 items-center rounded-md px-1 sm:min-h-9 text-xs font-medium text-zinc-600 underline underline-offset-2 hover:bg-zinc-100 hover:text-zinc-900 focus-visible:outline-2"
        >
          <span className="sm:hidden">Clock</span>
          <span className="hidden sm:inline">{compact ? "Clock" : "Demo clock"}</span>
        </button>
      </div>

      {expanded ? (
        <div
          id="demo-clock-settings"
          className="fixed inset-x-3 top-14 z-50 space-y-2.5 rounded-xl border border-[#E6E4DE] bg-white p-3.5 shadow-lg sm:absolute sm:inset-x-auto sm:top-full sm:left-0 sm:mt-1.5 sm:w-80"
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-zinc-900">
              Hotel Clock ({timeZone})
            </span>
            <button
              type="button"
              aria-label="Close demo clock"
              onClick={() => {
                setExpanded(false);
                toggleRef.current?.focus();
              }}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-zinc-500 hover:bg-zinc-100"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          {isDemo ? (
            <>
              <p className="text-[11px] leading-relaxed text-zinc-600">
                Simulated hotel time across Rooms, Tasks, and Staff. Does not mutate database records.
              </p>
              <form
                className="flex items-end gap-1.5"
                onSubmit={(event) => {
                  event.preventDefault();
                  apply(draft);
                }}
              >
                <label className="min-w-0 flex-1 space-y-1 text-[11px] font-medium text-zinc-700">
                  <span className="block">Hotel date and time</span>
                  <input
                    type="datetime-local"
                    value={draft}
                    required
                    aria-invalid={error}
                    onChange={(event) => {
                      setDraft(event.target.value);
                      setError(false);
                    }}
                    className="block min-h-10 w-full rounded-lg border border-[#E6E4DE] bg-white px-2 text-xs text-zinc-900"
                  />
                </label>
                <Button size="sm" variant="outline" type="submit" className="min-h-10">
                  Apply
                </Button>
              </form>
              {error ? (
                <p role="alert" className="text-xs text-red-800">
                  Choose a valid time on the hotel clock.
                </p>
              ) : null}
              <div className="flex flex-wrap gap-1.5" role="group" aria-label="Demo time presets">
                {PRESETS.map((preset) => (
                  <Button
                    key={preset}
                    size="sm"
                    variant="outline"
                    className="min-h-9 px-2.5 tabular-nums"
                    onClick={() => apply(`${input.format(now).slice(0, 10)}T${preset}`)}
                  >
                    {preset}
                  </Button>
                ))}
                <Button
                  size="sm"
                  variant="outline"
                  className="min-h-9"
                  onClick={() => setTime(now + 30 * 60_000)}
                >
                  +30m
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  className="min-h-9"
                  onClick={() => setTime(now + 60 * 60_000)}
                >
                  +1h
                </Button>
              </div>
              <Button
                size="sm"
                variant="secondary"
                className="w-full"
                onClick={() => {
                  onChange(null);
                  setExpanded(false);
                  toggleRef.current?.focus();
                }}
              >
                Return to Live Time
              </Button>
            </>
          ) : (
            <div className="space-y-2">
              <p className="text-[11px] text-zinc-600">
                Currently tracking live hotel time. Switch to demo time to simulate arrival
                deadlines and overdue turn indicators.
              </p>
              <Button
                size="sm"
                variant="secondary"
                className="w-full"
                onClick={() => setTime(liveNow)}
              >
                Use Demo Time
              </Button>
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}
