import type {
  BulkTaskAssignPayload,
  BulkTaskAssignResponse,
  Cleaner,
  CleanerWorkloadResponse,
  DemoResetResponse,
  GuestDemoRoom,
  GuestRequest,
  GuestRequestPayload,
  GuestRequestReceipt,
  GuestRequestResolvePayload,
  HotelOverview,
  PriorityLevel,
  RoomBoardResponse,
  RoomDetail,
  RoomListPage,
  RoomStatus,
  RoomSummary,
  Task,
  TaskCompleteResponse,
  TaskPage,
  TaskStatus,
  TaskType,
} from "@/types/api";
import type { ClockAnchor } from "@/lib/hotel-time";
import { reviewerKey } from "@/lib/reviewer-link";

const API_BASE = (
  import.meta.env.VITE_API_URL?.trim() || (import.meta.env.DEV ? "http://127.0.0.1:8000" : "")
).replace(/\/+$/, "");

export class ApiError extends Error {
  code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.code = code;
  }
}

export interface ClockMetadata {
  clock: ClockAnchor | null;
  snapshotTime?: number;
  hotelTimezone: string | null;
  checkinTime: string | null;
  checkoutTime: string | null;
}

function extractClockMetadata(headers: Headers): ClockMetadata {
  const serverTime = Date.parse(headers.get("X-Server-Time") ?? "");
  const clock: ClockAnchor | null = Number.isFinite(serverTime)
    ? { serverTime, receivedAt: Date.now() }
    : null;
  const snapshotTime = Date.parse(headers.get("X-Board-Snapshot-Time") ?? "");
  return {
    clock,
    snapshotTime: Number.isFinite(snapshotTime) ? snapshotTime : clock?.serverTime,
    hotelTimezone: headers.get("X-Hotel-Timezone"),
    checkinTime: headers.get("X-Hotel-Checkin-Time"),
    checkoutTime: headers.get("X-Hotel-Checkout-Time"),
  };
}

async function request<T>(
  path: string,
  init?: RequestInit,
  timeoutMs = 20_000,
): Promise<{ data: T; headers: Headers }> {
  if (!API_BASE) {
    throw new ApiError("API_NOT_CONFIGURED", "The dashboard API URL is not configured.");
  }
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...init,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...(reviewerKey ? { Authorization: `Bearer ${reviewerKey}` } : {}),
        ...init?.headers,
      },
    });

    if (!res.ok) {
      let detail = `Request failed (${res.status})`;
      let code = "REQUEST_FAILED";
      try {
        const body = (await res.json()) as { detail?: string; code?: string };
        if (typeof body.detail === "string") detail = body.detail;
        if (typeof body.code === "string") code = body.code;
      } catch {
        // Ignore non-JSON error body
      }
      throw new ApiError(code, detail);
    }

    return { data: (await res.json()) as T, headers: res.headers };
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError("TIMEOUT", "Server took too long to respond. Please retry.");
    }
    throw new ApiError(
      "NETWORK_ERROR",
      "Unable to reach the housekeeping server. Check your connection and retry.",
    );
  } finally {
    window.clearTimeout(timeout);
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  return (await request<T>(path, init)).data;
}

export interface RoomFilterParams {
  search?: string;
  floor?: number | null;
  status?: RoomStatus | null;
  cleanerId?: number | null;
  unassigned?: boolean;
  arrivingToday?: boolean;
  overdue?: boolean;
  hasPendingRequests?: boolean;
  at?: string | null;
}

function buildRoomQuery(params: RoomFilterParams & { sort?: string; limit?: number; offset?: number }) {
  const query = new URLSearchParams();
  if (params.search?.trim()) query.set("search", params.search.trim());
  if (params.floor != null) query.set("floor", String(params.floor));
  if (params.status) query.set("status", params.status);
  if (params.cleanerId != null) query.set("cleaner_id", String(params.cleanerId));
  if (params.unassigned) query.set("unassigned", "true");
  if (params.arrivingToday) query.set("arriving_today", "true");
  if (params.overdue) query.set("overdue", "true");
  if (params.hasPendingRequests) query.set("has_pending_requests", "true");
  if (params.sort) query.set("sort", params.sort);
  if (params.limit != null) query.set("limit", String(params.limit));
  if (params.offset != null) query.set("offset", String(params.offset));
  if (params.at) query.set("at", params.at);
  return query.toString();
}

export async function fetchHotelOverview(at?: string | null): Promise<
  ClockMetadata & { overview: HotelOverview }
> {
  const suffix = at ? `?at=${encodeURIComponent(at)}` : "";
  const { data: overview, headers } = await request<HotelOverview>(`/api/v1/rooms/overview${suffix}`);
  return { overview, ...extractClockMetadata(headers) };
}

export async function fetchRoomsBoard(params: RoomFilterParams): Promise<RoomBoardResponse> {
  const qs = buildRoomQuery(params);
  return requestJson<RoomBoardResponse>(`/api/v1/rooms/board${qs ? `?${qs}` : ""}`);
}

export async function fetchRoomsList(
  params: RoomFilterParams & {
    sort?: "priority" | "room_asc" | "floor_asc" | "status" | "arrival_asc";
    limit: number;
    offset: number;
  },
): Promise<RoomListPage> {
  const qs = buildRoomQuery(params);
  return requestJson<RoomListPage>(`/api/v1/rooms/list?${qs}`);
}

export function fetchRoomDetail(
  roomId: number,
  options?: { tasksLimit?: number; tasksOffset?: number; at?: string | null },
): Promise<RoomDetail> {
  const query = new URLSearchParams();
  if (options?.tasksLimit != null) query.set("tasks_limit", String(options.tasksLimit));
  if (options?.tasksOffset != null) query.set("tasks_offset", String(options.tasksOffset));
  if (options?.at) query.set("at", options.at);
  const qs = query.toString();
  return requestJson<RoomDetail>(`/api/v1/rooms/${roomId}${qs ? `?${qs}` : ""}`);
}

export function fetchCleaners(): Promise<Cleaner[]> {
  return requestJson<Cleaner[]>("/api/v1/cleaners");
}

export function fetchCleanersWorkload(at?: string | null): Promise<CleanerWorkloadResponse> {
  const suffix = at ? `?at=${encodeURIComponent(at)}` : "";
  return requestJson<CleanerWorkloadResponse>(`/api/v1/cleaners/workload${suffix}`);
}

export function checkoutRoom(roomId: number, stayId: string): Promise<RoomSummary> {
  return requestJson<RoomSummary>(`/api/v1/rooms/${roomId}/checkout`, {
    method: "POST",
    body: JSON.stringify({ stay_id: stayId }),
  });
}

export interface TaskFilterParams {
  status?: TaskStatus | "all";
  type?: TaskType | null;
  floor?: number | null;
  cleanerId?: number | null;
  unassigned?: boolean;
  priority?: PriorityLevel | null;
  search?: string;
  sort?: "priority" | "created_asc" | "created_desc" | "deadline_asc" | "room_asc";
  at?: string | null;
  limit: number;
  offset: number;
}

export function fetchTasksPage(params: TaskFilterParams): Promise<TaskPage> {
  const query = new URLSearchParams({
    status: params.status ?? "pending",
    sort: params.sort ?? "priority",
    limit: String(params.limit),
    offset: String(params.offset),
  });
  if (params.type) query.set("type", params.type);
  if (params.floor != null) query.set("floor", String(params.floor));
  if (params.cleanerId != null) query.set("cleaner_id", String(params.cleanerId));
  if (params.unassigned) query.set("unassigned", "true");
  if (params.priority) query.set("priority", params.priority);
  if (params.search?.trim()) query.set("search", params.search.trim());
  if (params.at) query.set("at", params.at);
  return requestJson<TaskPage>(`/api/v1/tasks?${query.toString()}`);
}

export function assignTaskCleaner(taskId: number, cleanerId: number | null): Promise<Task> {
  return requestJson<Task>(`/api/v1/tasks/${taskId}/assignment`, {
    method: "PATCH",
    body: JSON.stringify({ cleaner_id: cleanerId }),
  });
}

export function bulkAssignTasks(payload: BulkTaskAssignPayload): Promise<BulkTaskAssignResponse> {
  return requestJson<BulkTaskAssignResponse>("/api/v1/tasks/bulk-assignment", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function completeTask(taskId: number): Promise<TaskCompleteResponse> {
  return requestJson<TaskCompleteResponse>(`/api/v1/tasks/${taskId}/complete`, {
    method: "POST",
  });
}

export async function fetchGuestRequests(
  statusFilter: string,
  limit: number,
  offset: number,
  options?: { floor?: number | null; search?: string },
): Promise<{ items: GuestRequest[]; total: number }> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (statusFilter !== "all") query.set("status", statusFilter);
  if (options?.floor != null) query.set("floor", String(options.floor));
  if (options?.search?.trim()) query.set("search", options.search.trim());
  const { data, headers } = await request<GuestRequest[]>(`/api/v1/guest-requests?${query}`);
  const rawTotal = Number(headers.get("X-Total-Count"));
  return {
    items: data,
    total: Number.isFinite(rawTotal) ? rawTotal : offset + data.length,
  };
}

export function fetchGuestDemoRoom(): Promise<GuestDemoRoom> {
  return requestJson("/api/v1/guest-requests/demo-room");
}

export function fetchGuestDemoRooms(): Promise<GuestDemoRoom[]> {
  return requestJson("/api/v1/guest-requests/demo-rooms");
}

export async function submitGuestRequest(payload: GuestRequestPayload): Promise<GuestRequestReceipt> {
  // The backend allows 25 seconds for inference, plus time to save and return the receipt.
  const response = await request<GuestRequestReceipt>(
    "/api/v1/guest-requests/demo",
    { method: "POST", body: JSON.stringify(payload) },
    35_000,
  );
  return response.data;
}

export function resolveGuestRequest(
  requestId: number,
  payload: GuestRequestResolvePayload,
): Promise<GuestRequest> {
  return requestJson<GuestRequest>(`/api/v1/guest-requests/${requestId}/resolve`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function resetDemoData(): Promise<DemoResetResponse> {
  return requestJson<DemoResetResponse>("/api/v1/demo/reset", {
    method: "POST",
    body: JSON.stringify({ confirm: true }),
  });
}
