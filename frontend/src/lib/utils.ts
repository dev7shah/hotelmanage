import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatRelativeAge(isoDate: string): string {
  const diffMs = Math.max(0, Date.now() - new Date(isoDate).getTime());
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

export function formatArrivalLabel(isoDate: string | null): { text: string; isToday: boolean } | null {
  if (!isoDate) return null;
  const target = new Date(isoDate);
  const now = new Date();
  const sameDay =
    target.getFullYear() === now.getFullYear() &&
    target.getMonth() === now.getMonth() &&
    target.getDate() === now.getDate();

  const tomorrow = new Date(now);
  tomorrow.setDate(now.getDate() + 1);
  const isTomorrow =
    target.getFullYear() === tomorrow.getFullYear() &&
    target.getMonth() === tomorrow.getMonth() &&
    target.getDate() === tomorrow.getDate();

  const timeStr = target.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (sameDay) return { text: `Arriving today ${timeStr}`, isToday: true };
  if (isTomorrow) return { text: `Tomorrow ${timeStr}`, isToday: false };
  return {
    text: target.toLocaleDateString([], { month: "short", day: "numeric" }),
    isToday: false,
  };
}
