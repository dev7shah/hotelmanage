import type { ReactNode } from "react";

import { cn } from "@/lib/utils";
import type { RoomStatus } from "@/types/api";

const statusStyles: Record<RoomStatus, { badge: string; dot: string; label: string }> = {
  occupied: {
    badge: "bg-[#F1F5F9] text-[#334155] border-[#CBD5E1]",
    dot: "bg-[#475569]",
    label: "Occupied",
  },
  dirty: {
    badge: "bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]",
    dot: "bg-[#D97706]",
    label: "Dirty",
  },
  ready: {
    badge: "bg-[#F0FDF4] text-[#166534] border-[#BBF7D0]",
    dot: "bg-[#15803D]",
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

export function Tag({
  children,
  tone = "neutral",
  className,
}: {
  children: ReactNode;
  tone?: "neutral" | "amber" | "slate" | "red";
  className?: string;
}) {
  const tones = {
    neutral: "bg-[#F5F4F0] text-zinc-700 border-[#E6E4DE]",
    amber: "bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]",
    slate: "bg-[#F1F5F9] text-[#334155] border-[#CBD5E1]",
    red: "bg-red-50 text-red-800 border-red-200",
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
