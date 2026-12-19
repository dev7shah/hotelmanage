import type { QueryClient } from "@tanstack/react-query";

import type { RoomFilterParams, TaskFilterParams } from "@/lib/api";

export const queryKeys = {
  overview: (atIso: string | null) => ["rooms", "overview", atIso ?? "live"] as const,
  roomsBoard: (filters: RoomFilterParams) => ["rooms", "board", filters] as const,
  roomsList: (filters: RoomFilterParams & { sort?: string; limit: number; offset: number }) =>
    ["rooms", "list", filters] as const,
  roomDetail: (roomId: number | null, tasksLimit = 50, atIso: string | null = null) =>
    ["room", roomId, tasksLimit, atIso ?? "live"] as const,
  tasks: (filters: TaskFilterParams) => ["tasks", filters] as const,
  cleaners: ["cleaners"] as const,
  workload: (atIso: string | null) => ["cleaners", "workload", atIso ?? "live"] as const,
  guestRequests: (
    statusFilter: string,
    offset: number,
    floor: number | null = null,
    search = "",
  ) => ["guest-requests", statusFilter, offset, floor, search] as const,
};

export async function invalidateOperationalQueries(
  queryClient: QueryClient,
  targetRoomId?: number | null,
) {
  const tasks: Promise<unknown>[] = [
    queryClient.invalidateQueries({ queryKey: ["rooms"] }),
    queryClient.invalidateQueries({ queryKey: ["tasks"] }),
    queryClient.invalidateQueries({ queryKey: ["cleaners"] }),
    queryClient.invalidateQueries({ queryKey: ["guest-requests"] }),
  ];
  if (targetRoomId != null) {
    tasks.push(queryClient.invalidateQueries({ queryKey: ["room", targetRoomId] }));
  } else {
    tasks.push(queryClient.invalidateQueries({ queryKey: ["room"] }));
  }
  await Promise.all(tasks);
}
