import { useEffect, useState } from "react";

import { estimateServerTime, type ClockAnchor } from "@/lib/hotel-time";

export function useClock(anchor?: ClockAnchor | null): number {
  const [wallTime, setWallTime] = useState(Date.now);

  useEffect(() => {
    const update = () => setWallTime(Date.now());
    const timer = window.setInterval(update, 1_000);
    document.addEventListener("visibilitychange", update);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", update);
    };
  }, []);

  return estimateServerTime(anchor, wallTime);
}
