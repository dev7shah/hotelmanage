import { AlertTriangle, Clock } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";
import type { PriorityLevel, RoomStatus, TaskType } from "@/types/api";

const statusStyles: Record<RoomStatus, { badge: string; dot: string; label: string }> = {
  occupied: {
    badge: "bg-slate-100 text-slate-700 border-slate-300",
    dot: "bg-slate-600",
    label: "Occupied",
  },
  dirty: {
    badge: "bg-amber-50 text-amber-900 border-amber-300",
    dot: "bg-amber-600",
    label: "Dirty",
  },
  ready: {
    badge: "bg-emerald-50 text-emerald-800 border-emerald-300",
    dot: "bg-emerald-600",
    label: "Ready",
  },
};

export function StatusBadge({ status, className }: { status: RoomStatus; className?: string }) {
  const style = statusStyles[status];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium",
        style.badge,
        className,
      )}
    >
      <span className={cn("h-1.5 w-1.5 rounded-full", style.dot)} aria-hidden="true" />
      {style.label}
    </span>
  );
}

export function StatusDot({ status }: { status: RoomStatus }) {
  return (
    <span
      className={cn("inline-block h-2 w-2 rounded-full", statusStyles[status].dot)}
      aria-hidden="true"
    />
  );
}

const priorityStyles: Record<PriorityLevel, { cls: string; label: string }> = {
  urgent: { cls: "bg-red-50 text-red-800 border-red-200", label: "Urgent" },
  high: { cls: "bg-amber-50 text-amber-900 border-amber-200", label: "High" },
  normal: { cls: "bg-slate-100 text-slate-700 border-slate-200", label: "Normal" },
  low: { cls: "bg-[#F5F4F0] text-zinc-600 border-[#E6E4DE]", label: "Routine" },
};

export function PriorityBadge({
  tier,
  reason,
  className,
}: {
  tier: PriorityLevel;
  reason?: string;
  className?: string;
}) {
  const style = priorityStyles[tier];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[11px] font-semibold",
        style.cls,
        className,
      )}
    >
      {tier === "urgent" ? (
        <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
      ) : tier === "high" ? (
        <Clock className="h-3 w-3 shrink-0" aria-hidden="true" />
      ) : null}
      <span>{reason || style.label}</span>
    </span>
  );
}

const taskTypeLabels: Record<TaskType, { label: string; tone: "amber" | "slate" | "neutral" }> = {
  turnover_cleaning: { label: "Turnover", tone: "amber" },
  stayover_cleaning: { label: "Stayover", tone: "slate" },
  amenity_delivery: { label: "Amenity", tone: "neutral" },
  other_housekeeping: { label: "Housekeeping", tone: "neutral" },
};

export function TaskTypeBadge({ type }: { type: TaskType }) {
  const meta = taskTypeLabels[type];
  return <Tag tone={meta.tone}>{meta.label}</Tag>;
}

export function Tag({
  children,
  tone = "neutral",
  className,
}: {
  children: ReactNode;
  tone?: "neutral" | "amber" | "slate" | "red" | "emerald";
  className?: string;
}) {
  const tones = {
    neutral: "bg-[#F5F4F0] text-zinc-700 border-[#E6E4DE]",
    amber: "bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]",
    slate: "bg-[#F1F5F9] text-[#334155] border-[#CBD5E1]",
    red: "bg-red-50 text-red-800 border-red-200",
    emerald: "bg-emerald-50 text-emerald-800 border-emerald-200",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium",
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
