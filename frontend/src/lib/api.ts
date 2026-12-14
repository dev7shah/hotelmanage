import type {
  Cleaner,
  GuestRequest,
  GuestDemoRoom,
  GuestRequestPayload,
  GuestRequestReceipt,
  GuestRequestResolvePayload,
  RoomDetail,
  RoomSummary,
  Task,
  TaskCompleteResponse,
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

export async function fetchBoard() {
  const { data: rooms, headers } = await request<RoomSummary[]>("/api/v1/rooms");
  const serverTime = Date.parse(headers.get("X-Server-Time") ?? "");
  const clock: ClockAnchor | null = Number.isFinite(serverTime)
    ? { serverTime, receivedAt: Date.now() }
    : null;
  const snapshotTime = Date.parse(headers.get("X-Board-Snapshot-Time") ?? "");

  return {
    rooms,
    clock,
    snapshotTime: Number.isFinite(snapshotTime) ? snapshotTime : clock?.serverTime,
    hotelTimezone: headers.get("X-Hotel-Timezone"),
    checkinTime: headers.get("X-Hotel-Checkin-Time"),
    checkoutTime: headers.get("X-Hotel-Checkout-Time"),
  };
}

export function fetchRoomDetail(roomId: number): Promise<RoomDetail> {
  return requestJson<RoomDetail>(`/api/v1/rooms/${roomId}`);
}

export function fetchCleaners(): Promise<Cleaner[]> {
  return requestJson<Cleaner[]>("/api/v1/cleaners");
}

export function checkoutRoom(roomId: number, stayId: string): Promise<RoomSummary> {
  return requestJson<RoomSummary>(`/api/v1/rooms/${roomId}/checkout`, {
    method: "POST",
    body: JSON.stringify({ stay_id: stayId }),
  });
}

export function assignTaskCleaner(taskId: number, cleanerId: number | null): Promise<Task> {
  return requestJson<Task>(`/api/v1/tasks/${taskId}/assignment`, {
    method: "PATCH",
    body: JSON.stringify({ cleaner_id: cleanerId }),
  });
}

export function completeTask(taskId: number): Promise<TaskCompleteResponse> {
  return requestJson<TaskCompleteResponse>(`/api/v1/tasks/${taskId}/complete`, {
    method: "POST",
  });
}

export function fetchGuestRequests(statusFilter: string, limit: number, offset: number): Promise<GuestRequest[]> {
  const query = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (statusFilter !== "all") query.set("status", statusFilter);
  return requestJson<GuestRequest[]>(`/api/v1/guest-requests?${query}`);
}

export function fetchGuestDemoRoom(): Promise<GuestDemoRoom> {
  return requestJson("/api/v1/guest-requests/demo-room");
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

export function resetDemoData() {
  return requestJson("/api/v1/demo/reset", {
    method: "POST",
    body: JSON.stringify({ confirm: true }),
  });
}
