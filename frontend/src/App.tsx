import { QueryClientProvider } from "@tanstack/react-query";
import { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { queryClient } from "@/lib/query-client";
import { getReviewerLinkKey, reviewerKey } from "@/lib/reviewer-link";
import { BoardPage } from "@/pages/BoardPage";
import { GuestPage } from "@/pages/GuestPage";
import { InboxPage } from "@/pages/InboxPage";

export function App() {
  useEffect(() => {
    function openReviewerLink() {
      if (getReviewerLinkKey()) window.location.reload();
    }
    window.addEventListener("hashchange", openReviewerLink);
    return () => window.removeEventListener("hashchange", openReviewerLink);
  }, []);

  const localDevelopment = import.meta.env.DEV
    && typeof window !== "undefined"
    && ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
  if (!reviewerKey && !localDevelopment) {
    return (
      <main className="mx-auto max-w-lg px-5 py-16">
        <h1 className="text-2xl font-semibold">Butler housekeeping demo</h1>
        <p className="mt-2 text-zinc-600">Open the shared reviewer link to use the board.</p>
      </main>
    );
  }
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/staff" element={<BoardPage />} />
          <Route path="/staff/inbox" element={<InboxPage />} />
          <Route path="/guest" element={<GuestPage />} />
          <Route path="/inbox" element={<Navigate to="/staff/inbox" replace />} />
          <Route path="*" element={<Navigate to="/staff" replace />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
