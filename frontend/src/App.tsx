import { QueryClientProvider } from "@tanstack/react-query";

import { queryClient } from "@/lib/query-client";
import { BoardPage } from "@/pages/BoardPage";

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BoardPage />
    </QueryClientProvider>
  );
}

export default App;
