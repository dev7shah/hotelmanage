import { cn } from "@/lib/utils";
import type { HotelOverview } from "@/types/api";

export type OverviewMetricKey = "dirty" | "arriving_today" | "overdue";

interface HotelOverviewBarProps {
  overview: HotelOverview | undefined;
  activeStates: Record<OverviewMetricKey, boolean>;
  onSelectMetric: (metric: OverviewMetricKey) => void;
}

export function HotelOverviewBar({ overview, activeStates, onSelectMetric }: HotelOverviewBarProps) {
  const metrics = [
    { key: "overdue", label: "Overdue prep", value: overview?.overdue_rooms, color: "text-red-700" },
    { key: "arriving_today", label: "Arriving today", value: overview?.arrivals_today, color: "text-zinc-900" },
    { key: "dirty", label: "Dirty", value: overview?.dirty_rooms, color: "text-amber-800" },
  ] as const;

  return (
    <section aria-label="Hotel overview metrics" className="grid grid-cols-3 gap-2 sm:flex">
      {metrics.map(({ key, label, value, color }) => (
        <button
          key={key}
          type="button"
          aria-pressed={activeStates[key]}
          onClick={() => onSelectMetric(key)}
          className={cn(
            "flex min-h-11 flex-col items-start justify-center gap-0.5 rounded-xl border px-2.5 py-2 text-xs font-medium transition-colors sm:flex-row sm:items-center sm:gap-2 sm:px-3",
            activeStates[key]
              ? "border-zinc-900 bg-zinc-900 text-white"
              : "border-[#E6E4DE] bg-white text-zinc-600 hover:border-zinc-400",
          )}
        >
          {label}
          <span className={cn("text-base font-semibold tabular-nums", !activeStates[key] && color)}>
            {value ?? "—"}
          </span>
        </button>
      ))}
    </section>
  );
}
