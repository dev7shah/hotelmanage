import { Clock } from "lucide-react";
import { useRef, useState } from "react";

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
}

export function DemoClockControl({ liveNow, demoNow, onChange, timeZone, hotel, input }: DemoClockControlProps) {
  const [expanded, setExpanded] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState(false);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const now = getBoardTime(liveNow, demoNow);
  const isDemo = demoNow !== null;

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
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-x-2 text-zinc-600">
        <div className="flex items-center gap-1.5" title={timeZone}>
          <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          {isDemo ? (
            <span className="rounded bg-amber-100 px-1.5 py-0.5 font-semibold text-amber-900" role="status">
              Demo Time
            </span>
          ) : <span>Hotel<span className="sr-only"> Live Time</span></span>}
          <time dateTime={new Date(now).toISOString()} className="font-semibold tabular-nums text-zinc-900">
            {hotel.time.format(now)}
          </time>
          <span>{hotel.date.format(now)}</span>
        </div>
        <button
          ref={toggleRef}
          type="button"
          aria-expanded={expanded}
          aria-controls="demo-clock-settings"
          onClick={() => setExpanded(!expanded)}
          className="min-h-11 rounded px-1.5 font-medium underline underline-offset-2 focus-visible:outline-2"
        >
          Demo clock
        </button>
      </div>

      <div
        id="demo-clock-settings"
        hidden={!expanded}
        className="mb-1 space-y-2 rounded-lg border border-[#E6E4DE] bg-[#FAF9F7] p-2.5"
      >
        {isDemo ? (
          <>
            <p className="text-zinc-600">Simulated hotel time. Room actions still update the shared board.</p>
            <form
              className="flex flex-wrap items-end gap-1.5"
              onSubmit={(event) => {
                event.preventDefault();
                apply(draft);
              }}
            >
              <label className="min-w-0 max-w-full space-y-1 font-medium text-zinc-700">
                <span className="block">Hotel date and time</span>
                <input
                  type="datetime-local"
                  value={draft}
                  required
                  autoFocus
                  aria-invalid={error}
                  onChange={(event) => {
                    setDraft(event.target.value);
                    setError(false);
                  }}
                  className="block min-h-11 max-w-full rounded-lg border border-[#E6E4DE] bg-white px-2 text-sm text-zinc-900"
                />
              </label>
              <Button size="sm" variant="outline" type="submit" className="min-h-11">Apply</Button>
            </form>
            {error ? <p role="alert" className="text-red-800">Choose a valid time on the hotel clock.</p> : null}
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Demo time presets">
              {PRESETS.map((preset) => (
                <Button
                  key={preset}
                  size="sm"
                  variant="outline"
                  className="min-h-11 px-2.5 tabular-nums"
                  onClick={() => apply(`${input.format(now).slice(0, 10)}T${preset}`)}
                >
                  {preset}
                </Button>
              ))}
              <Button size="sm" variant="outline" className="min-h-11" onClick={() => setTime(now + 30 * 60_000)}>
                +30 min
              </Button>
              <Button size="sm" variant="outline" className="min-h-11" onClick={() => setTime(now + 60 * 60_000)}>
                +1 hour
              </Button>
            </div>
            <Button
              size="sm"
              variant="secondary"
              className="min-h-11"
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
          <Button size="sm" variant="secondary" className="min-h-11" onClick={() => setTime(liveNow)}>
            Use Demo Time
          </Button>
        )}
      </div>
    </div>
  );
}
