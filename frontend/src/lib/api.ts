import type {
  Cleaner,
  DemoResetResponse,
  GuestRequest,
  GuestRequestCreatePayload,
  GuestRequestResolvePayload,
  RoomDetail,
  RoomStatus,
  RoomSummary,
  Task,
  TaskCompleteResponse,
} from "@/types/api";

const API_BASE = (
  import.meta.env.VITE_API_URL?.trim() || (import.meta.env.DEV ? "http://127.0.0.1:8000" : "")
).replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  if (!API_BASE) {
    throw new ApiError(503, "API_NOT_CONFIGURED", "The dashboard API URL is not configured.");
  }
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 20000);

  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...init,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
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
      throw new ApiError(res.status, code, detail);
    }

    return (await res.json()) as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError(504, "TIMEOUT", "Server took too long to respond. Please retry.");
    }
    throw new ApiError(
      503,
      "NETWORK_ERROR",
      "Unable to reach the housekeeping server. Check your connection and retry.",
    );
  } finally {
    window.clearTimeout(timeout);
  }
}

export function fetchRooms(status?: RoomStatus): Promise<RoomSummary[]> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return requestJson<RoomSummary[]>(`/api/v1/rooms${qs}`);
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

export function fetchGuestRequests(statusFilter?: string): Promise<GuestRequest[]> {
  const qs =
    statusFilter && statusFilter !== "all"
      ? `?status=${encodeURIComponent(statusFilter)}`
      : "";
  return requestJson<GuestRequest[]>(`/api/v1/guest-requests${qs}`);
}

export function fetchGuestRequest(requestId: number): Promise<GuestRequest> {
  return requestJson<GuestRequest>(`/api/v1/guest-requests/${requestId}`);
}

export function submitGuestRequest(payload: GuestRequestCreatePayload): Promise<GuestRequest> {
  return requestJson<GuestRequest>("/api/v1/guest-requests", {
    method: "POST",
    body: JSON.stringify(payload),
  });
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
