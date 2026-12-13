import { QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { queryClient } from "@/lib/query-client";
import { BoardPage } from "@/pages/BoardPage";
import { DemoPage } from "@/pages/DemoPage";
import { GuestPage } from "@/pages/GuestPage";
import { InboxPage } from "@/pages/InboxPage";

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/staff" element={<BoardPage />} />
          <Route path="/staff/inbox" element={<InboxPage />} />
          <Route path="/guest" element={<GuestPage />} />
          <Route path="/demo" element={<DemoPage />} />
          <Route path="/" element={<Navigate to="/staff" replace />} />
          <Route path="/inbox" element={<Navigate to="/staff/inbox" replace />} />
          <Route path="*" element={<Navigate to="/staff" replace />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
