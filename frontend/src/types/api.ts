export type RoomStatus = "occupied" | "dirty" | "ready";

export type TaskType =
  | "turnover_cleaning"
  | "stayover_cleaning"
  | "amenity_delivery"
  | "other_housekeeping";

export type ServiceTaskType = Exclude<TaskType, "turnover_cleaning">;

export type TaskStatus = "pending" | "completed" | "cancelled";

export type GuestNoteType = "skip_cleaning" | "preference" | "general";

export type GuestRequestStatus = "received" | "processed" | "needs_review" | "resolved";

export type ProcessingState =
  | "processing"
  | "interrupted"
  | "needs_review"
  | "processed"
  | "resolved";

export interface Cleaner {
  id: number;
  name: string;
}

export interface Task {
  id: number;
  room_id: number;
  stay_id: string | null;
  assigned_cleaner_id: number | null;
  assigned_cleaner_name: string | null;
  source_request_id: number | null;
  type: TaskType;
  description: string;
  quantity: number | null;
  status: TaskStatus;
  created_at: string;
  completed_at: string | null;
}

export interface GuestNote {
  id: number;
  room_id: number;
  stay_id: string;
  source_request_id: number | null;
  type: GuestNoteType;
  content: string;
  valid_until: string | null;
  created_at: string;
}

export interface RoomGuestRequest {
  id: number;
  stay_id: string;
  original_message: string;
  status: GuestRequestStatus;
  review_reason: string | null;
  created_at: string;
}

export interface RoomSummary {
  id: number;
  number: string;
  room_type: string;
  status: RoomStatus;
  current_stay_id: string | null;
  next_arrival_at: string | null;
  is_arriving_today: boolean;
  arrival_label: string | null;
  updated_at: string;
  active_turnover_task: Task | null;
  assigned_cleaner: Cleaner | null;
  pending_tasks: Task[];
  pending_task_count: number;
  active_notes: GuestNote[];
  unresolved_request_count: number;
}

export interface RoomDetail extends RoomSummary {
  tasks: Task[];
  guest_requests?: RoomGuestRequest[];
}

export interface TaskCompleteResponse {
  task: Task;
  room_status: RoomStatus;
  room_number: string;
}

export interface ExtractedTaskPayload {
  type: ServiceTaskType;
  description: string;
  quantity: number | null;
  source_excerpt?: string;
}

export interface ExtractedNotePayload {
  type: GuestNoteType;
  content: string;
  duration: "today" | "stay" | null;
  source_excerpt?: string;
}

export interface ExtractedPayload {
  tasks?: ExtractedTaskPayload[];
  notes?: ExtractedNotePayload[];
  needs_review?: boolean;
  review_reason?: string | null;
}

export interface GuestRequest {
  id: number;
  room_id: number;
  room_number: string;
  room_type: string;
  stay_id: string;
  is_current_stay: boolean;
  processing_state: ProcessingState;
  channel: string;
  external_message_id: string | null;
  original_message: string;
  status: GuestRequestStatus;
  review_reason: string | null;
  extracted_payload: ExtractedPayload | null;
  failure_reason: string | null;
  resolution_note: string | null;
  created_at: string;
  processed_at: string | null;
  reviewed_at: string | null;
  tasks: Task[];
  notes: GuestNote[];
}

export type QuickAction = "towels" | "pillows" | "blankets" | "toiletries" | "clean_room" | "skip_cleaning";
export type GuestRequestDraft =
  | { kind: "quick"; action: QuickAction; quantity?: number }
  | { kind: "message"; message: string };
export type PortalRequestPayload = GuestRequestDraft & { request_id: string };

export interface GuestReceipt {
  id: number;
  message: string;
  created_at: string;
  processing: "received" | "reviewing" | "recorded";
  fulfillment: "waiting" | "queued" | "in_progress" | "completed" | "preference_saved" | "closed";
}

export interface GuestPortal {
  room_number: string;
  demo: boolean;
  hotel_timezone: string;
  server_time: string;
  requests: GuestReceipt[];
}

export interface ResolveTaskInput {
  type: ServiceTaskType;
  description: string;
  quantity: number | null;
}

export interface ResolveNoteInput {
  type: GuestNoteType;
  content: string;
  duration: "today" | "stay" | null;
}

export interface GuestRequestResolvePayload {
  action: "approve" | "dismiss";
  tasks?: ResolveTaskInput[];
  notes?: ResolveNoteInput[];
  resolution_note?: string | null;
}

export interface DemoResetResponse {
  status: "reset";
  rooms_seeded: number;
  cleaners_seeded: number;
  reset_at: string;
}
