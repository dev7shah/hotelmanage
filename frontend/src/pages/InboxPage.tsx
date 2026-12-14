import { useQuery } from "@tanstack/react-query";
import { AlertCircle, Inbox, RefreshCw } from "lucide-react";
import { useState } from "react";

import { AppHeader } from "@/components/AppHeader";
import { Button } from "@/components/ui/button";
import { RequestReviewCard } from "@/features/inbox/RequestReviewCard";
import { ApiError, fetchGuestRequests } from "@/lib/api";
import { useClock } from "@/lib/use-clock";
import { cn } from "@/lib/utils";

type InboxFilter = "attention" | "processed" | "resolved" | "all";

const FILTER_TABS: { key: InboxFilter; label: string }[] = [
  { key: "attention", label: "Needs attention" },
  { key: "processed", label: "Processed" },
  { key: "resolved", label: "Resolved" },
  { key: "all", label: "All" },
];
const PAGE_SIZE = 25;

export function InboxPage() {
  const [filter, setFilter] = useState<InboxFilter>("attention");
  const [offset, setOffset] = useState(0);
  const now = useClock();

  const requestsQuery = useQuery({
    queryKey: ["guest-requests", filter, offset],
    queryFn: () => fetchGuestRequests(filter, PAGE_SIZE + 1, offset),
    refetchInterval: offset === 0 ? 15_000 : false,
  });

  const requests = requestsQuery.data?.slice(0, PAGE_SIZE) ?? [];
  const hasMore = offset < 10_000 && (requestsQuery.data?.length ?? 0) > PAGE_SIZE;

  return (
    <div className="min-h-screen w-full overflow-x-hidden bg-[#FAF9F7]">
      <AppHeader
        rightActions={
          <Button
            variant="outline"
            size="sm"
            className="min-h-10"
            aria-label="Refresh inbox"
            onClick={() => void requestsQuery.refetch()}
            disabled={requestsQuery.isFetching}
          >
            <RefreshCw
              className={cn("h-3.5 w-3.5", requestsQuery.isFetching && "animate-spin")}
            />
            <span className="hidden sm:inline">Refresh</span>
          </Button>
        }
        subBar={
          <div className="border-t border-[#EFECE6] bg-white">
            <div className="mx-auto flex max-w-4xl items-center gap-1.5 overflow-x-auto px-3 py-2 sm:px-6">
              {FILTER_TABS.map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => {
                    setFilter(tab.key);
                    setOffset(0);
                  }}
                  className={cn(
                    "min-h-9 shrink-0 rounded-lg px-3 text-xs font-medium transition-colors",
                    filter === tab.key
                      ? "bg-[#18181B] text-white"
                      : "bg-[#F3F1ED] text-zinc-700 hover:bg-[#E7E4DD]",
                  )}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>
        }
      />

      <main className="mx-auto max-w-4xl px-4 py-5 sm:px-6">
        <div className="mb-4">
          <h1 className="text-base font-semibold tracking-tight text-zinc-900">
            Request & Review Inbox
          </h1>
          <p className="mt-0.5 text-xs text-zinc-500">
            Review ambiguous, out-of-scope, or interrupted guest requests before tasks reach the
            board.
          </p>
        </div>

        {requestsQuery.isError ? (
          <div
            role="alert"
            className="rounded-2xl border border-red-200 bg-white p-6 text-center"
          >
            <AlertCircle className="mx-auto h-6 w-6 text-red-700" />
            <p className="mt-2 text-sm font-semibold text-zinc-900">Unable to load inbox</p>
            <p className="mt-1 text-xs text-zinc-600">
              {requestsQuery.error instanceof ApiError
                ? requestsQuery.error.message
                : "Please check your connection and try again."}
            </p>
            <Button className="mt-4" size="sm" onClick={() => void requestsQuery.refetch()}>
              Try again
            </Button>
          </div>
        ) : requestsQuery.isPending ? (
          <div className="space-y-3">
            <div className="h-36 animate-pulse rounded-2xl border border-[#E6E4DE] bg-white" />
            <div className="h-36 animate-pulse rounded-2xl border border-[#E6E4DE] bg-white" />
          </div>
        ) : requests.length === 0 ? (
          <div className="rounded-2xl border border-[#E6E4DE] bg-white p-8 text-center">
            <Inbox className="mx-auto h-6 w-6 text-zinc-400" />
            <p className="mt-2 text-sm font-medium text-zinc-900">
              {filter === "attention"
                ? "No requests waiting for review"
                : "No guest requests in this view"}
            </p>
            <p className="mt-1 text-xs text-zinc-500">
              Messages from the guest demo appear here automatically.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {requests.map((req) => (
              <RequestReviewCard
                key={`${req.id}-${req.status}-${req.processed_at ?? "pending"}`}
                request={req}
                now={now}
              />
            ))}
          </div>
        )}
        {offset > 0 || hasMore ? (
          <div className="mt-4 flex justify-between gap-2">
            <Button variant="outline" disabled={offset === 0} onClick={() => setOffset(offset - PAGE_SIZE)}>
              Previous
            </Button>
            <Button variant="outline" disabled={!hasMore} onClick={() => setOffset(offset + PAGE_SIZE)}>
              Next
            </Button>
          </div>
        ) : null}
      </main>
    </div>
  );
}
