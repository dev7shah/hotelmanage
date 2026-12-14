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
  assigned_cleaner_id: number | null;
  assigned_cleaner_name: string | null;
  type: TaskType;
  description: string;
  quantity: number | null;
  status: TaskStatus;
  created_at: string;
}

export interface GuestNote {
  id: number;
  type: GuestNoteType;
  content: string;
  valid_until: string | null;
}

export interface RoomGuestRequest {
  id: number;
  original_message: string;
  status: GuestRequestStatus;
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
  active_turnover_task: Task | null;
  assigned_cleaner: Cleaner | null;
  pending_tasks: Task[];
  active_notes: GuestNote[];
  unresolved_request_count: number;
}

export interface RoomDetail extends RoomSummary {
  tasks: Task[];
  guest_requests?: RoomGuestRequest[];
}

export interface TaskCompleteResponse {
  task: Task;
  room_number: string;
}

export interface ExtractedTaskPayload {
  type: ServiceTaskType;
  description: string;
  quantity: number | null;
}

export interface ExtractedNotePayload {
  type: GuestNoteType;
  content: string;
  duration: "today" | "stay" | null;
}

export interface ExtractedPayload {
  tasks?: ExtractedTaskPayload[];
  notes?: ExtractedNotePayload[];
}

export interface GuestRequest {
  id: number;
  room_id: number;
  room_number: string;
  room_type: string;
  is_current_stay: boolean;
  processing_state: ProcessingState;
  channel: string;
  original_message: string;
  status: GuestRequestStatus;
  review_reason: string | null;
  extracted_payload: ExtractedPayload | null;
  failure_reason: string | null;
  resolution_note: string | null;
  created_at: string;
  processed_at: string | null;
  tasks: Task[];
  notes: GuestNote[];
}

export interface GuestDemoRoom {
  room_id: number;
  number: string;
  stay_id: string;
}

export type GuestRequestReceipt = Pick<GuestRequest, "processing_state">;

export interface GuestRequestPayload {
  room_id: number;
  stay_id: string;
  message: string;
  external_message_id: string;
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
