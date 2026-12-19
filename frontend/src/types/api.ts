export type RoomStatus = "occupied" | "dirty" | "ready";

export type TaskType =
  | "turnover_cleaning"
  | "stayover_cleaning"
  | "amenity_delivery"
  | "other_housekeeping";

export type ServiceTaskType = Exclude<TaskType, "turnover_cleaning">;

export type TaskStatus = "pending" | "completed" | "cancelled";

export type PriorityLevel = "urgent" | "high" | "normal" | "low";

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
  stay_id?: string | null;
  assigned_cleaner_id: number | null;
  assigned_cleaner_name: string | null;
  source_request_id?: number | null;
  type: TaskType;
  description: string;
  quantity: number | null;
  estimated_minutes?: number | null;
  due_at?: string | null;
  status: TaskStatus;
  created_at: string;
  completed_at?: string | null;
}

export interface GuestNote {
  id: number;
  room_id?: number;
  stay_id?: string;
  source_request_id?: number | null;
  type: GuestNoteType;
  content: string;
  valid_until: string | null;
  created_at?: string;
}

export interface RoomGuestRequest {
  id: number;
  stay_id?: string;
  original_message: string;
  status: GuestRequestStatus;
  review_reason?: string | null;
  created_at: string;
}

export interface RoomSummary {
  id: number;
  number: string;
  floor: number;
  room_type: string;
  status: RoomStatus;
  current_stay_id: string | null;
  next_arrival_at: string | null;
  is_arriving_today: boolean;
  arrival_label: string | null;
  updated_at?: string;
  active_turnover_task: Task | null;
  assigned_cleaner: Cleaner | null;
  pending_tasks: Task[];
  pending_task_count?: number;
  active_notes: GuestNote[];
  unresolved_request_count: number;
}

export interface RoomDetail extends RoomSummary {
  tasks: Task[];
  tasks_total?: number;
  guest_requests?: RoomGuestRequest[];
}

export interface FloorSummary {
  floor: number;
  total: number;
  occupied: number;
  dirty: number;
  ready: number;
  overdue: number;
  unassigned_dirty: number;
  arrivals_today: number;
  pending_tasks: number;
}

export interface HotelOverview {
  total_rooms: number;
  occupied_rooms: number;
  dirty_rooms: number;
  ready_rooms: number;
  arrivals_today: number;
  overdue_rooms: number;
  unassigned_dirty_rooms: number;
  pending_tasks: number;
  unresolved_requests: number;
  floors: FloorSummary[];
}

export interface RoomTile {
  id: number;
  number: string;
  floor: number;
  room_type: string;
  status: RoomStatus;
  current_stay_id: string | null;
  next_arrival_at: string | null;
  is_arriving_today: boolean;
  arrival_label: string | null;
  assigned_cleaner_id: number | null;
  assigned_cleaner_name: string | null;
  turnover_task_id: number | null;
  turnover_created_at: string | null;
  pending_task_count: number;
  service_task_count: number;
  has_unassigned_cleaning: boolean;
  has_pending_guest_request: boolean;
  unresolved_request_count: number;
  has_guest_preferences: boolean;
  has_skip_cleaning: boolean;
  is_overdue: boolean;
  is_due_soon: boolean;
  priority_tier: PriorityLevel;
}

export interface RoomBoardResponse {
  rooms: RoomTile[];
  total: number;
  floors: FloorSummary[];
}

export interface RoomListItem extends RoomTile {
  priority_rank: number;
  priority_reason: string;
}

export interface RoomListPage {
  items: RoomListItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface TaskSummary {
  total_pending: number;
  unassigned: number;
  assigned: number;
  completed_today: number;
  urgent: number;
}

export interface TaskBoardItem extends Task {
  room_number: string;
  room_floor: number;
  room_type: string;
  room_status: RoomStatus;
  arrival_deadline: string | null;
  priority_tier: PriorityLevel;
  priority_rank: number;
  priority_reason: string;
  guest_notes: GuestNote[];
  has_skip_cleaning: boolean;
}

export interface TaskPage {
  items: TaskBoardItem[];
  total: number;
  limit: number;
  offset: number;
  summary: TaskSummary;
}

export interface BulkTaskAssignPayload {
  task_ids: number[];
  cleaner_id: number | null;
}

export interface BulkTaskAssignResponse {
  updated_count: number;
  cleaner: Cleaner | null;
  tasks: Task[];
}

export interface CleanerWorkloadItem {
  id: number;
  name: string;
  pending_count: number;
  turnover_pending_count: number;
  service_pending_count: number;
  urgent_pending_count: number;
  completed_today_count: number;
  floors: number[];
}

export interface UnassignedWorkload {
  total_pending: number;
  turnover_pending: number;
  service_pending: number;
  urgent_pending: number;
}

export interface CleanerWorkloadResponse {
  cleaners: CleanerWorkloadItem[];
  unassigned: UnassignedWorkload;
  average_pending_per_cleaner: number;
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
  room_floor: number;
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

export interface DemoResetResponse {
  status: "reset";
  rooms_seeded: number;
  cleaners_seeded: number;
  reset_at: string;
}
