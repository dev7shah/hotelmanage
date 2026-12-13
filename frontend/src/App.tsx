import { QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { queryClient } from "@/lib/query-client";
import { BoardPage } from "@/pages/BoardPage";
import { GuestPage } from "@/pages/GuestPage";
import { InboxPage } from "@/pages/InboxPage";

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<BoardPage />} />
          <Route path="/inbox" element={<InboxPage />} />
          <Route path="/guest" element={<GuestPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
