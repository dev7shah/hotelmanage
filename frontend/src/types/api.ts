export type RoomStatus = "occupied" | "dirty" | "ready";

export type TaskType =
  | "turnover_cleaning"
  | "stayover_cleaning"
  | "amenity_delivery"
  | "other_housekeeping";

export type TaskStatus = "pending" | "completed" | "cancelled";

export type GuestNoteType = "skip_cleaning" | "preference" | "general";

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

export interface RoomSummary {
  id: number;
  number: string;
  room_type: string;
  status: RoomStatus;
  current_stay_id: string | null;
  next_arrival_at: string | null;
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
}

export interface TaskCompleteResponse {
  task: Task;
  room_status: RoomStatus;
  room_number: string;
}
