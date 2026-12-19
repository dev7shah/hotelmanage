import {
  BedDouble,
  ClipboardList,
  ExternalLink,
  Inbox,
  RefreshCw,
  Users,
  Wifi,
  WifiOff,
} from "lucide-react";
import type { ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";

import { DemoClockControl } from "@/features/demo/DemoClockControl";
import { DemoResetDialog } from "@/features/demo/DemoResetDialog";
import { useHotelClock } from "@/lib/clock-context";
import { getDemoHotelHours } from "@/lib/hotel-time";
import { cn } from "@/lib/utils";

interface AppShellProps {
  children: ReactNode;
  onResetComplete?: () => void;
}

export function AppShell({ children, onResetComplete }: AppShellProps) {
  const { pathname } = useLocation();
  const {
    overview,
    isOverviewFetching,
    isOverviewError,
    liveNow,
    demoNow,
    setDemoNow,
    now,
    hotelTimezone,
    checkinTime,
    checkoutTime,
    hotelFormatters,
    hotelTimeInput,
    lastSyncedLabel,
    refetchAll,
  } = useHotelClock();

  const navItems = [
    {
      to: "/staff/rooms",
      label: "Rooms",
      icon: BedDouble,
      badge: overview ? `${overview.dirty_rooms} dirty` : undefined,
      isActiveMatch: pathname === "/staff" || pathname.startsWith("/staff/rooms"),
    },
    {
      to: "/staff/tasks",
      label: "Tasks",
      icon: ClipboardList,
      badge: overview?.pending_tasks ? String(overview.pending_tasks) : undefined,
      badgeTone: overview && overview.overdue_rooms > 0 ? "amber" : "neutral",
      isActiveMatch: pathname.startsWith("/staff/tasks"),
    },
    {
      to: "/staff/staff",
      label: "Staff",
      icon: Users,
      badge: undefined,
      isActiveMatch: pathname.startsWith("/staff/staff"),
    },
    {
      to: "/staff/requests",
      label: "Guest Requests",
      shortLabel: "Requests",
      icon: Inbox,
      badge: overview?.unresolved_requests ? String(overview.unresolved_requests) : undefined,
      badgeTone: overview?.unresolved_requests ? "amber" : "neutral",
      isActiveMatch:
        pathname.startsWith("/staff/requests") || pathname.startsWith("/staff/inbox"),
    },
  ];

  const hoursLabel =
    checkinTime && checkoutTime
      ? demoNow !== null && hotelFormatters
        ? getDemoHotelHours(hotelFormatters.time.format(now), checkoutTime, checkinTime)
        : `Check-in ${checkinTime} · Checkout due ${checkoutTime}`
      : null;

  return (
    <div className="min-h-screen w-full bg-[#FAF9F7] text-[#18181B]">
      {/* Desktop Sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 flex-col border-r border-[#E6E4DE] bg-white lg:flex">
        <div className="flex h-14 items-center gap-2.5 border-b border-[#E6E4DE] px-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#18181B] text-xs font-bold text-white">
            B
          </div>
          <div className="min-w-0">
            <p className="text-sm font-semibold tracking-tight text-zinc-900">Butler Ops</p>
            <p className="text-[11px] text-zinc-500">
              {overview ? `${overview.total_rooms}-room hotel` : "Housekeeping"}
            </p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3" aria-label="Primary navigation">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                className={cn(
                  "flex min-h-11 items-center justify-between gap-2 rounded-xl px-3 text-sm font-medium transition-colors",
                  item.isActiveMatch
                    ? "bg-[#18181B] text-white"
                    : "text-zinc-600 hover:bg-[#F3F1ED] hover:text-zinc-900",
                )}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{item.label}</span>
                </span>
                {item.badge ? (
                  <span
                    className={cn(
                      "rounded-md px-1.5 py-0.5 text-[11px] font-semibold tabular-nums",
                      item.isActiveMatch
                        ? "bg-white/20 text-white"
                        : item.badgeTone === "amber"
                          ? "bg-amber-100 text-amber-900"
                          : "bg-[#F3F1ED] text-zinc-700",
                    )}
                  >
                    {item.badge}
                  </span>
                ) : null}
              </NavLink>
            );
          })}
        </nav>

        <div className="space-y-2 border-t border-[#E6E4DE] p-3">
          <NavLink
            to="/guest"
            className="flex min-h-10 items-center justify-between rounded-xl border border-[#E6E4DE] bg-[#FAF9F7] px-3 text-xs font-medium text-zinc-700 transition-colors hover:bg-[#F3F1ED] hover:text-zinc-900"
          >
            <span>Guest demo portal</span>
            <ExternalLink className="h-3.5 w-3.5 text-zinc-400" aria-hidden="true" />
          </NavLink>
          {hoursLabel ? (
            <p className="px-1 text-[11px] leading-relaxed text-zinc-500">{hoursLabel}</p>
          ) : null}
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex min-h-screen flex-col pb-20 lg:pl-60 lg:pb-0">
        {/* Compact Operations Utility Top Bar */}
        <header className="sticky top-0 z-20 border-b border-[#E6E4DE] bg-white/95 backdrop-blur-xs">
          <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2 px-3 py-2 sm:px-6">
            {/* Mobile Brand + Clock */}
            <div className="flex min-w-0 items-center gap-1.5 sm:gap-2.5">
              <div className={cn("items-center gap-2 lg:hidden", demoNow !== null ? "hidden sm:flex" : "flex")}>
                <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#18181B] text-xs font-bold text-white">
                  B
                </div>
                <span className="hidden text-sm font-semibold tracking-tight text-zinc-900 sm:inline">Butler</span>
              </div>

              {hotelFormatters && hotelTimeInput && hotelTimezone ? (
                <DemoClockControl
                  liveNow={liveNow}
                  demoNow={demoNow}
                  onChange={setDemoNow}
                  timeZone={hotelTimezone}
                  hotel={hotelFormatters}
                  input={hotelTimeInput}
                />
              ) : (
                <span className="text-xs text-zinc-500">Loading hotel clock…</span>
              )}
            </div>

            {/* Connection Status + Refresh + Demo Controls */}
            <div className="flex items-center gap-1 sm:gap-2">
              <div
                className={cn(
                  "items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium",
                  isOverviewError
                    ? "inline-flex border-red-200 bg-red-50 text-red-800"
                    : "hidden border-[#E6E4DE] bg-[#FAF9F7] text-zinc-600 sm:inline-flex",
                )}
                role="status"
              >
                {isOverviewError ? (
                  <WifiOff className="h-3.5 w-3.5 text-red-700" aria-hidden="true" />
                ) : (
                  <Wifi className="h-3.5 w-3.5 text-emerald-700" aria-hidden="true" />
                )}
                <span>
                  {isOverviewError
                    ? "Sync failed"
                    : isOverviewFetching
                      ? "Syncing…"
                      : lastSyncedLabel}
                </span>
              </div>

              <NavLink
                to="/guest"
                className="inline-flex min-h-11 items-center gap-1 rounded-lg border border-[#E6E4DE] bg-white px-2 sm:min-h-9 text-xs font-medium text-zinc-700 hover:bg-[#FAF9F7] lg:hidden"
              >
                Guest
              </NavLink>

              <button
                type="button"
                aria-label="Refresh operational data"
                onClick={() => void refetchAll()}
                disabled={isOverviewFetching}
                className="inline-flex min-h-11 min-w-11 items-center justify-center gap-1.5 rounded-lg border border-[#E6E4DE] bg-white px-2.5 sm:min-h-9 text-xs font-medium text-zinc-700 hover:bg-[#FAF9F7] disabled:opacity-50"
              >
                <RefreshCw
                  className={cn("h-3.5 w-3.5", isOverviewFetching && "animate-spin")}
                  aria-hidden="true"
                />
                <span className="hidden sm:inline">Refresh</span>
              </button>

              <DemoResetDialog compact onResetComplete={onResetComplete} />
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1440px] flex-1 px-3 py-4 sm:px-6 lg:py-5">
          {children}
        </main>
      </div>

      {/* Mobile Bottom Navigation */}
      <nav
        aria-label="Mobile navigation"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-4 border-t border-[#E6E4DE] bg-white/95 backdrop-blur-xs lg:hidden"
      >
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              className={cn(
                "relative flex min-h-14 flex-col items-center justify-center gap-0.5 px-1 py-1.5 text-[11px] font-medium transition-colors",
                item.isActiveMatch ? "text-zinc-950" : "text-zinc-500 hover:text-zinc-900",
              )}
            >
              <div className="relative">
                <Icon className="h-5 w-5" aria-hidden="true" />
                {item.badge && item.badgeTone === "amber" ? (
                  <span className="absolute -top-1 -right-2.5 rounded-full bg-amber-600 px-1 text-[10px] leading-tight font-bold text-white tabular-nums">
                    {item.badge}
                  </span>
                ) : null}
              </div>
              <span className="truncate">{item.shortLabel ?? item.label}</span>
              {item.isActiveMatch ? (
                <span className="absolute top-0 inset-x-4 h-0.5 rounded-full bg-[#18181B]" />
              ) : null}
            </NavLink>
          );
        })}
      </nav>
    </div>
  );
}
