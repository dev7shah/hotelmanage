import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";

import { cn } from "@/lib/utils";

interface AppHeaderProps {
  rightActions?: ReactNode;
  statusBar?: ReactNode;
  subBar?: ReactNode;
}

export function AppHeader({ rightActions, statusBar, subBar }: AppHeaderProps) {
  return (
    <header className="sticky top-0 z-30 border-b border-[#E6E4DE] bg-white/95 backdrop-blur-xs">
      <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-2 px-3 sm:px-6">
        <div className="flex min-w-0 items-center gap-2 sm:gap-4">
          <div className="flex shrink-0 items-center gap-2">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#18181B] text-xs font-semibold text-white">
              B
            </div>
            <span className="hidden text-sm font-semibold tracking-tight text-zinc-900 sm:inline">
              Butler
            </span>
          </div>

          <nav className="flex items-center gap-1" aria-label="Primary navigation">
            <NavLink
              to="/staff"
              end
              className={({ isActive }) =>
                cn(
                  "inline-flex min-h-11 items-center rounded-lg px-2.5 text-xs font-medium transition-colors sm:px-3",
                  isActive
                    ? "bg-[#18181B] text-white"
                    : "text-zinc-600 hover:bg-[#F3F1ED] hover:text-zinc-900",
                )
              }
            >
              Board
            </NavLink>
            <NavLink
              to="/staff/inbox"
              className={({ isActive }) =>
                cn(
                  "inline-flex min-h-11 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium transition-colors sm:px-3",
                  isActive
                    ? "bg-[#18181B] text-white"
                    : "text-zinc-600 hover:bg-[#F3F1ED] hover:text-zinc-900",
                )
              }
            >
              Inbox
            </NavLink>
          </nav>
        </div>

        <div className="flex shrink-0 items-center gap-1 sm:gap-2">
          <NavLink
            to="/guest"
            className="inline-flex min-h-11 items-center rounded-lg px-2 text-xs font-medium text-zinc-600 hover:bg-[#F3F1ED] sm:px-3"
          >
            Guest demo
          </NavLink>
          {rightActions}
        </div>
      </div>

      {statusBar}
      {subBar}
    </header>
  );
}
