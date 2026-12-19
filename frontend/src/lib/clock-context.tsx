import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { fetchHotelOverview } from "@/lib/api";
import {
  createHotelDateTimeInput,
  createHotelFormatters,
  formatRelativeAge,
  getBoardTime,
} from "@/lib/hotel-time";
import { queryKeys } from "@/lib/queries";
import { useClock } from "@/lib/use-clock";
import type { HotelOverview } from "@/types/api";

interface HotelClockContextValue {
  overview: HotelOverview | undefined;
  isOverviewPending: boolean;
  isOverviewFetching: boolean;
  isOverviewError: boolean;
  overviewError: unknown;
  liveNow: number;
  demoNow: number | null;
  setDemoNow: (next: number | null) => void;
  now: number;
  atIso: string | null;
  isDemoTime: boolean;
  hotelTimezone: string | null;
  checkinTime: string | null;
  checkoutTime: string | null;
  hotelFormatters: ReturnType<typeof createHotelFormatters> | null;
  hotelTimeInput: ReturnType<typeof createHotelDateTimeInput> | null;
  lastSyncedLabel: string;
  refetchAll: () => Promise<void>;
}

const HotelClockContext = createContext<HotelClockContextValue | null>(null);

export function HotelClockProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [demoNow, setDemoNow] = useState<number | null>(null);
  const atIso = useMemo(
    () => (demoNow !== null ? new Date(demoNow).toISOString() : null),
    [demoNow],
  );

  const overviewQuery = useQuery({
    queryKey: queryKeys.overview(atIso),
    queryFn: () => fetchHotelOverview(atIso),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  });

  const data = overviewQuery.data;
  const hotelTimezone = data?.hotelTimezone ?? null;
  const liveNow = useClock(data?.clock);
  const now = getBoardTime(liveNow, demoNow);

  const hotelFormatters = useMemo(
    () => (hotelTimezone ? createHotelFormatters(hotelTimezone) : null),
    [hotelTimezone],
  );
  const hotelTimeInput = useMemo(
    () => (hotelTimezone ? createHotelDateTimeInput(hotelTimezone) : null),
    [hotelTimezone],
  );

  const hotelDay = hotelFormatters?.day.format(liveNow);
  const snapshotDay =
    data?.snapshotTime !== undefined ? hotelFormatters?.day.format(data.snapshotTime) : undefined;

  useEffect(() => {
    if (demoNow === null && hotelDay && snapshotDay && hotelDay !== snapshotDay) {
      void queryClient.invalidateQueries({ queryKey: ["rooms"] });
      void queryClient.invalidateQueries({ queryKey: ["tasks"] });
      void queryClient.invalidateQueries({ queryKey: ["cleaners", "workload"] });
    }
  }, [demoNow, hotelDay, snapshotDay, queryClient]);

  const lastSyncedLabel = overviewQuery.dataUpdatedAt
    ? `Synced ${formatRelativeAge(data?.clock?.serverTime ?? overviewQuery.dataUpdatedAt, liveNow)}`
    : "Awaiting first sync";

  async function refetchAll() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["rooms"] }),
      queryClient.invalidateQueries({ queryKey: ["tasks"] }),
      queryClient.invalidateQueries({ queryKey: ["cleaners"] }),
      queryClient.invalidateQueries({ queryKey: ["guest-requests"] }),
      queryClient.invalidateQueries({ queryKey: ["room"] }),
    ]);
  }

  return (
    <HotelClockContext.Provider
      value={{
        overview: data?.overview,
        isOverviewPending: overviewQuery.isPending,
        isOverviewFetching: overviewQuery.isFetching,
        isOverviewError: overviewQuery.isError,
        overviewError: overviewQuery.error,
        liveNow,
        demoNow,
        setDemoNow,
        now,
        atIso,
        isDemoTime: demoNow !== null,
        hotelTimezone,
        checkinTime: data?.checkinTime ?? null,
        checkoutTime: data?.checkoutTime ?? null,
        hotelFormatters,
        hotelTimeInput,
        lastSyncedLabel,
        refetchAll,
      }}
    >
      {children}
    </HotelClockContext.Provider>
  );
}

export function useHotelClock(): HotelClockContextValue {
  const ctx = useContext(HotelClockContext);
  if (!ctx) {
    throw new Error("useHotelClock must be used within HotelClockProvider");
  }
  return ctx;
}
