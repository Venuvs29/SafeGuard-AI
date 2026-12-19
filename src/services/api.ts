/**
 * Centralized REST API client for the Worker Safety AI FastAPI backend.
 * Uses Vite dev proxy (/api -> http://127.0.0.1:8000/api) by default, or
 * VITE_API_BASE_URL when configured.
 */

import { buildCameraWsUrl } from "@/lib/wsUrl";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "/api";
const AUTH_TOKEN_STORAGE_KEY = "safeguard_access_token";

let inMemoryAuthToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

export function getAuthToken(): string | null {
  if (inMemoryAuthToken) return inMemoryAuthToken;
  try {
    return window.sessionStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string | null): void {
  inMemoryAuthToken = token;
  try {
    if (token) {
      window.sessionStorage.setItem(AUTH_TOKEN_STORAGE_KEY, token);
    } else {
      window.sessionStorage.removeItem(AUTH_TOKEN_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors in restricted contexts
  }
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export interface ApiAuthStatus {
  auth_required: boolean;
  auth_mode: "disabled" | "api_key" | "token" | "token_or_api_key" | "unconfigured";
  accounts_configured: boolean;
  token_auth_enabled: boolean;
  api_key_enabled: boolean;
}

export interface ApiAuthUser {
  username: string;
  role: string;
  auth_method?: string;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ApiHealth {
  status: string;
  service: string;
  environment: string;
  database: string;
  ai_modules: string;
}

export interface ApiDepartment {
  id: number;
  department_code: string;
  department_name: string;
  description: string;
  status: "active" | "inactive";
  created_at: string;
  zone_count: number;
  camera_count: number;
  online_camera_count: number;
  offline_camera_count: number;
  maintenance_camera_count: number;
  worker_count: number;
  open_event_count: number;
  safety_score: number;
  safety_status: "safe" | "warning" | "critical" | "emergency";
}

export interface ApiZone {
  id: number;
  zone_code: string;
  zone_name: string;
  department_id: number;
  department_name: string;
  description: string;
  zone_type: string;
  zone_configuration: Record<string, unknown>;
  camera_count: number;
  worker_count: number;
  required_ppe: string[];
  safety_status: "safe" | "warning" | "critical" | "emergency";
  created_at: string;
}

export interface ApiCamera {
  id: number;
  camera_code: string;
  camera_name: string;
  department_id: number;
  department_name: string;
  zone_id: number;
  zone_name: string;
  camera_type: string;
  camera_source: string;
  status: "online" | "offline" | "maintenance";
  worker_count: number;
  safety_status: "safe" | "warning" | "critical" | "emergency";
  created_at: string;
}

export interface ApiTask {
  id: number;
  task_name: string;
  description: string;
  department_id: number;
  department_name: string;
  status: "active" | "inactive";
  worker_count: number;
}

export interface ApiWorker {
  id: number;
  worker_code: string;
  name: string;
  department_id: number;
  department_name: string;
  zone_id: number;
  zone_name: string;
  task_id: number | null;
  task_name: string;
  qr_token: string;
  verification_status: "verified" | "pending" | "expired";
  required_ppe: string[];
  safety_status: "safe" | "warning" | "critical" | "emergency";
  safety_score: number;
  created_at: string;
}

export interface ApiSafetyRule {
  id: number;
  rule_name: string;
  violation_type: string;
  severity: "warning" | "critical" | "emergency";
  deduction_points: number;
  enabled: boolean;
  configuration: Record<string, unknown>;
}

export interface ApiSafetyEvent {
  id: number;
  worker_id: number | null;
  worker_code: string | null;
  worker_name: string | null;
  camera_id: number | null;
  camera_code: string | null;
  camera_name: string | null;
  department_id: number;
  department_name: string;
  zone_id: number;
  zone_name: string;
  violation_type: string;
  severity: "warning" | "critical" | "emergency";
  description: string;
  status: "open" | "acknowledged" | "resolved";
  source_type: string;
  created_at: string;
  resolved_at: string | null;
}

export interface ApiAlert {
  id: number;
  event_id: number;
  title?: string | null;
  message: string;
  alert_type: string;
  is_read?: boolean;
  read_at?: string | null;
  acknowledged: boolean;
  acknowledged_at?: string | null;
  created_at: string;
  department_name: string;
  zone_name: string;
  violation_type: string;
  severity: "warning" | "critical" | "emergency";
}

export interface ApiIncident {
  id: number;
  code: string;
  title: string;
  description: string;
  category: string;
  violation_type: string;
  severity: "warning" | "critical" | "emergency";
  status: "open" | "acknowledged" | "investigating" | "resolved" | "dismissed";
  source_type: string;
  camera_id: number | null;
  camera_code: string | null;
  camera_name: string | null;
  department_id: number;
  department_name: string;
  zone_id: number;
  zone_name: string;
  safety_zone_id: number | null;
  track_id: number | null;
  worker_id: number | null;
  worker_code: string | null;
  worker_name: string | null;
  confidence: number | null;
  event_metadata: Record<string, unknown>;
  dismissal_reason: string | null;
  status_history: Array<{ status: string; at: string; note?: string }>;
  created_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
}

export interface ApiIncidentStatistics {
  total_incidents: number;
  open_incidents: number;
  acknowledged_incidents: number;
  investigating_incidents: number;
  resolved_incidents: number;
  dismissed_incidents: number;
  critical_incidents: number;
  by_severity: Record<string, number>;
  by_category: Record<string, number>;
  unread_alerts: number;
}

export interface ApiDashboardStats {
  total_workers: number;
  total_departments: number;
  total_zones: number;
  total_cameras: number;
  online_cameras: number;
  offline_cameras: number;
  maintenance_cameras: number;
  safety_score: number;
  active_incidents: number;
  resolved_incidents?: number;
  dismissed_incidents?: number;
  unacknowledged_alerts: number;
  status_counts: {
    safe: number;
    warning: number;
    critical: number;
    emergency: number;
  };
  data_source: string;
}

export interface ApiDepartmentStats {
  department_id: number;
  department_code: string;
  department_name: string;
  worker_count: number;
  zone_count: number;
  camera_count: number;
  online_cameras: number;
  offline_cameras: number;
  maintenance_cameras: number;
  total_events: number;
  open_events: number;
  safety_score: number;
  safety_status: "safe" | "warning" | "critical" | "emergency";
}

export interface ApiCameraStats {
  total_cameras: number;
  online_cameras: number;
  offline_cameras: number;
  maintenance_cameras: number;
  by_department: Array<{
    department_id: number;
    department_name: string;
    total: number;
    online: number;
    offline: number;
    maintenance: number;
  }>;
}

export interface ApiBoundingBox {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  width: number;
  height: number;
}

export interface ApiDetectionItem {
  detection_id: number | null;
  track_id?: number | null;
  class_name: string;
  confidence: number;
  bounding_box: ApiBoundingBox;
  detected_at: string;
}

export interface ApiActiveTrackItem {
  track_id: number;
  class_name: string;
  confidence: number;
  bounding_box: ApiBoundingBox;
  frames_seen: number;
  status: string;
  first_seen_at: string;
  last_seen_at: string;
}

export interface ApiPpeDetectionItem {
  ppe_type: string;
  raw_class_name: string;
  confidence: number;
  bounding_box: ApiBoundingBox;
  track_id: number | null;
  association_status: string;
  association_score: number;
}

export interface ApiPpeItemAssessment {
  status: "compliant" | "violation" | "uncertain" | "not_visible" | "model_unavailable";
  confidence: number | null;
  visible: boolean;
  confirmed: boolean;
  confirmation_frames: number;
  required: boolean;
  reason: string;
}

export interface ApiPersonPpeComplianceItem {
  track_id: number | null;
  helmet_status: string;
  safety_vest_status: string;
  overall_status: string;
  helmet_confidence: number | null;
  safety_vest_confidence: number | null;
  gloves_status?: string;
  shoes_status?: string;
  reflective_jacket_status?: string;
  gloves_confidence?: number | null;
  shoes_confidence?: number | null;
  reflective_jacket_confidence?: number | null;
  items?: Record<string, ApiPpeItemAssessment>;
  confirmed_violations?: string[];
  visibility_status?: string;
  camera_id?: number | null;
  timestamp?: string | null;
  notes: string;
}

export interface ApiPpeModelInfo {
  status: "loaded" | "pending" | "unavailable";
  loaded: boolean;
  model_path: string | null;
  device: string;
  img_size: number;
  conf_threshold: number;
  confirm_frames?: number;
  target_ppe_classes: string[];
  target_ppe_items?: string[];
  required_model_classes?: string[];
  model_classes: string[];
  supported_ppe_classes: string[];
  unsupported_ppe_classes: string[];
  supported_ppe_items?: string[];
  unsupported_ppe_items?: string[];
  supported_model_classes?: string[];
  unsupported_model_classes?: string[];
  helmet_supported: boolean;
  safety_vest_supported: boolean;
  safety_helmet_supported?: boolean;
  safety_gloves_supported?: boolean;
  safety_shoes_supported?: boolean;
  reflective_safety_jacket_supported?: boolean;
  rejected_non_ppe_classes?: string[];
  assoc_min_containment: number;
  assoc_uncertain_margin: number;
  error: string | null;
}

export interface ApiPpeSummary {
  model_status: "loaded" | "pending" | "unavailable";
  model_loaded: boolean;
  supported_ppe_items: string[];
  unsupported_ppe_items: string[];
  total_records: number;
  compliant_records: number;
  non_compliant_records: number;
  uncertain_records: number;
  compliance_rate_percent: number | null;
  by_item: Record<
    string,
    { compliant: number; violation: number; uncertain: number; not_visible: number; model_unavailable: number }
  >;
}

export interface ApiPolygonPoint {
  x: number;
  y: number;
}

export interface ApiSafetyZonePolygon {
  id: number;
  name: string;
  description: string;
  zone_type: "restricted" | "danger" | "warning";
  severity: "warning" | "critical" | "emergency";
  department_id: number;
  department_name: string;
  location_zone_id: number | null;
  location_zone_name: string | null;
  camera_id: number;
  camera_code: string;
  camera_name: string;
  polygon_points: ApiPolygonPoint[];
  active: boolean;
  current_occupant_count: number;
  current_occupants: Array<{
    track_id: number;
    bottom_center: ApiPolygonPoint;
    entered_at: string;
    last_seen_at: string;
  }>;
  created_at: string;
  updated_at: string;
}

export interface ApiZoneEventItem {
  event_id?: number;
  id?: number;
  safety_zone_id: number;
  safety_zone_name?: string;
  zone_type?: string;
  camera_id: number;
  camera_code?: string;
  track_id: number | null;
  event_type: string;
  severity: string;
  description: string;
  created_at: string;
  metadata?: Record<string, unknown> | null;
}

export interface ApiSafetyZoneStatus {
  total_safety_zones: number;
  active_safety_zones: number;
  occupied_zones: number;
  total_people_inside_zones: number;
  total_zone_events: number;
  recent_events: ApiZoneEventItem[];
}

export interface ApiActivityDetectionItem {
  id: number | null;
  camera_id: number;
  track_id: number | null;
  activity_type: string;
  severity: "warning" | "critical" | "emergency";
  confidence: number;
  verification_status: "detected" | "suspected" | "unverified";
  evidence_metadata: Record<string, unknown>;
  detected_at: string;
  persisted?: boolean;
}

export interface ApiActivityRule {
  id: number;
  activity_type: string;
  display_name: string;
  enabled: boolean;
  severity: "warning" | "critical" | "emergency";
  cooldown_seconds: number;
  configuration: Record<string, unknown>;
  supported: boolean;
  updated_at: string;
}

export interface ApiActivityStatus {
  model_loaded: boolean;
  model_path: string | null;
  has_person_class: boolean;
  has_cell_phone_class: boolean;
  supported_activities: Array<{
    activity_type: string;
    display_name: string;
    status: string;
    evidence_basis: string;
  }>;
  unavailable_activities: Array<{
    activity_type: string;
    display_name: string;
    status: string;
    reason: string;
  }>;
  total_activity_detections: number;
  active_rule_count: number;
  auto_incident_escalation: string;
}

export interface ApiInferenceResponse {
  camera_id: number;
  camera_code: string;
  model_name: string;
  device: string;
  worker_count: number;
  detection_count: number;
  tracking_enabled?: boolean;
  tracker_name?: string;
  session_id?: string | null;
  active_person_count?: number;
  unique_person_count?: number;
  active_tracks?: ApiActiveTrackItem[];
  persisted_detection_count?: number;
  ppe_status?: "loaded" | "pending" | "unavailable";
  ppe_model_name?: string | null;
  ppe_detections?: ApiPpeDetectionItem[];
  person_ppe_compliance?: ApiPersonPpeComplianceItem[];
  safety_zones?: Array<{
    id: number;
    name: string;
    zone_type: "restricted" | "danger" | "warning";
    severity: "warning" | "critical" | "emergency";
    polygon_points: ApiPolygonPoint[];
    active: boolean;
  }>;
  zone_occupants?: Record<string, number[]>;
  zone_events?: ApiZoneEventItem[];
  activity_detections?: ApiActivityDetectionItem[];
  detections: ApiDetectionItem[];
  frame_width: number;
  frame_height: number;
  frame_timestamp: string;
  processing_time_ms: number;
  supported_classes: string[];
  unsupported_classes: string[];
}

export interface ApiModelInfo {
  loaded: boolean;
  model_path: string;
  device: string;
  img_size: number;
  default_conf: number;
  target_classes: string[];
  model_classes: string[];
  supported_target_classes: string[];
  unsupported_target_classes: string[];
  error: string | null;
}

export interface ApiCameraSessionStatus {
  camera_id: number;
  camera_code: string;
  active: boolean;
  connection_status: string;
  inference_status: string;
  source_type: string;
  source_masked: string;
  target_fps: number;
  frame_width: number;
  frame_height: number;
  last_worker_count: number;
  last_detection_count: number;
  last_unique_person_count?: number;
  active_track_count?: number;
  tracker_name?: string;
  tracking_session_id?: string | null;
  last_processing_time_ms: number;
  last_frame_at: string | null;
  last_error: string | null;
  unsupported_classes: string[];
}

export function getCameraWsUrl(cameraId: number, ticket?: string): string {
  return buildCameraWsUrl(API_BASE, cameraId, window.location, ticket);
}

export function getCameraStreamUrl(cameraId: number, ticket?: string): string {
  const base = `${API_BASE}/cameras/${cameraId}/stream`;
  if (ticket && ticket.trim()) {
    return `${base}?ticket=${encodeURIComponent(ticket.trim())}`;
  }
  return base;
}

function buildAuthHeaders(extra?: HeadersInit, includeJsonContentType = true): Headers {
  const headers = new Headers(extra);
  if (includeJsonContentType && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = getAuthToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return headers;
}

async function apiFetch(path: string, init?: RequestInit, includeJsonContentType = true): Promise<Response> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: buildAuthHeaders(init?.headers, includeJsonContentType),
  });
  if (res.status === 401 && path !== "/auth/login" && path !== "/auth/status") {
    unauthorizedHandler?.();
  }
  return res;
}

async function extractErrorDetail(res: Response, fallbackPrefix: string): Promise<string> {
  let detail = `${fallbackPrefix} (${res.status})`;
  try {
    const data = (await res.json()) as { detail?: string };
    if (typeof data?.detail === "string") detail = data.detail;
  } catch {
    // keep default detail
  }
  return detail;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(path, init, true);

  if (!res.ok) {
    throw new Error(await extractErrorDetail(res, "Request failed"));
  }

  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  health: () => request<ApiHealth>("/health"),

  // Batch 2: Authentication & short-lived WS/stream tickets
  authStatus: () => request<ApiAuthStatus>("/auth/status"),
  login: (username: string, password: string) =>
    request<{ access_token: string; token_type: string; expires_in: number; user: ApiAuthUser }>(
      "/auth/login",
      { method: "POST", body: JSON.stringify({ username, password }) },
    ),
  me: () =>
    request<{ auth_required: boolean; username: string; role: string; auth_method: string }>("/auth/me"),
  logout: () => request<{ logged_out: boolean }>("/auth/logout", { method: "POST" }),
  issueWsTicket: (cameraId: number, purpose: "ws" | "stream" = "ws") =>
    request<{ ticket: string; expires_in: number; camera_id: number; purpose: "ws" | "stream" }>(
      "/auth/ws-ticket",
      { method: "POST", body: JSON.stringify({ camera_id: cameraId, purpose }) },
    ),

  // Departments
  listDepartments: () => request<Paginated<ApiDepartment>>("/departments?page_size=200"),
  createDepartment: (payload: {
    department_code: string;
    department_name: string;
    description: string;
    status?: "active" | "inactive";
  }) => request<ApiDepartment>("/departments", { method: "POST", body: JSON.stringify(payload) }),
  updateDepartment: (
    id: number,
    payload: Partial<{
      department_code: string;
      department_name: string;
      description: string;
      status: "active" | "inactive";
    }>,
  ) => request<ApiDepartment>(`/departments/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteDepartment: (id: number) => request<void>(`/departments/${id}`, { method: "DELETE" }),

  // Zones
  listZones: () => request<Paginated<ApiZone>>("/zones?page_size=200"),
  createZone: (payload: {
    zone_code: string;
    zone_name: string;
    department_id: number;
    description: string;
    zone_type: string;
    zone_configuration: Record<string, unknown>;
  }) => request<ApiZone>("/zones", { method: "POST", body: JSON.stringify(payload) }),
  updateZone: (
    id: number,
    payload: Partial<{
      zone_code: string;
      zone_name: string;
      department_id: number;
      description: string;
      zone_type: string;
      zone_configuration: Record<string, unknown>;
    }>,
  ) => request<ApiZone>(`/zones/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteZone: (id: number) => request<void>(`/zones/${id}`, { method: "DELETE" }),

  // Cameras
  listCameras: (params?: { department_id?: number; zone_id?: number; status?: string }) => {
    const qs = new URLSearchParams({ page_size: "200" });
    if (params?.department_id) qs.set("department_id", String(params.department_id));
    if (params?.zone_id) qs.set("zone_id", String(params.zone_id));
    if (params?.status) qs.set("status", params.status);
    return request<Paginated<ApiCamera>>(`/cameras?${qs.toString()}`);
  },
  updateCamera: (
    id: number,
    payload: Partial<{ status: "online" | "offline" | "maintenance"; camera_name: string }>,
  ) => request<ApiCamera>(`/cameras/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteCamera: (id: number) => request<void>(`/cameras/${id}`, { method: "DELETE" }),

  // Tasks
  listTasks: () => request<Paginated<ApiTask>>("/tasks?page_size=200"),

  // Workers
  listWorkers: () => request<Paginated<ApiWorker>>("/workers?page_size=200"),
  createWorker: (payload: {
    worker_code: string;
    name: string;
    department_id: number;
    zone_id: number;
    task_id: number | null;
    verification_status: "verified" | "pending" | "expired";
  }) => request<ApiWorker>("/workers", { method: "POST", body: JSON.stringify(payload) }),
  updateWorker: (
    id: number,
    payload: Partial<{
      worker_code: string;
      name: string;
      department_id: number;
      zone_id: number;
      task_id: number | null;
      verification_status: "verified" | "pending" | "expired";
    }>,
  ) => request<ApiWorker>(`/workers/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  deleteWorker: (id: number) => request<void>(`/workers/${id}`, { method: "DELETE" }),

  // Safety Rules
  listSafetyRules: () => request<ApiSafetyRule[]>("/safety-rules"),
  updateSafetyRule: (
    id: number,
    payload: Partial<{
      rule_name: string;
      severity: "warning" | "critical" | "emergency";
      deduction_points: number;
      enabled: boolean;
      configuration: Record<string, unknown>;
    }>,
  ) => request<ApiSafetyRule>(`/safety-rules/${id}`, { method: "PUT", body: JSON.stringify(payload) }),

  // Events & Alerts (Step 4.5 enhanced)
  listEvents: () => request<Paginated<ApiSafetyEvent>>("/events?page_size=200"),
  updateEvent: (
    id: number,
    payload: Partial<{ status: "open" | "acknowledged" | "resolved"; severity: "warning" | "critical" | "emergency" }>,
  ) => request<ApiSafetyEvent>(`/events/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  listIncidents: () => request<Paginated<ApiIncident>>("/incidents?page_size=200"),
  incidentStatistics: () => request<ApiIncidentStatistics>("/incidents/statistics"),
  acknowledgeIncident: (id: number, note = "") =>
    request<ApiIncident>(`/incidents/${id}/acknowledge`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  investigateIncident: (id: number, note = "") =>
    request<ApiIncident>(`/incidents/${id}/investigate`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  resolveIncident: (id: number, note = "") =>
    request<ApiIncident>(`/incidents/${id}/resolve`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  dismissIncident: (id: number, reason: string) =>
    request<ApiIncident>(`/incidents/${id}/dismiss`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  listAlerts: () => request<ApiAlert[]>("/alerts"),
  unreadAlertCount: () =>
    request<{ unread_count: number; unacknowledged_count: number }>("/alerts/unread-count"),
  markAlertRead: (id: number) => request<ApiAlert>(`/alerts/${id}/read`, { method: "POST" }),
  markAllAlertsRead: () =>
    request<{ marked_read: number }>("/alerts/read-all", { method: "POST" }),
  acknowledgeAlert: (id: number) =>
    request<ApiAlert>(`/alerts/${id}/acknowledge`, { method: "POST" }),

  // Dashboard
  dashboardStats: () => request<ApiDashboardStats>("/dashboard/stats"),
  departmentStats: () => request<ApiDepartmentStats[]>("/dashboard/department-stats"),
  cameraStats: () => request<ApiCameraStats>("/dashboard/camera-stats"),

  // Step 3: Vision & Camera Session Control
  modelInfo: (load = true) => request<ApiModelInfo>(`/vision/model-info?load=${load}`),
  inferFrame: async (
    cameraId: number,
    blob: Blob,
    conf?: number,
    track = true,
  ): Promise<ApiInferenceResponse> => {
    const form = new FormData();
    form.append("camera_id", String(cameraId));
    form.append("frame", blob, "frame.jpg");
    form.append("track", String(track));
    if (conf !== undefined) form.append("conf", String(conf));
    const res = await apiFetch("/vision/infer", { method: "POST", body: form }, false);
    if (!res.ok) {
      throw new Error(await extractErrorDetail(res, "Inference failed"));
    }
    return (await res.json()) as ApiInferenceResponse;
  },
  listDetections: (cameraId?: number, limit = 30) => {
    const qs = new URLSearchParams({ limit: String(limit) });
    if (cameraId !== undefined) qs.set("camera_id", String(cameraId));
    return request<
      Array<{
        id: number;
        camera_id: number;
        worker_id: number | null;
        class_name: string;
        confidence: number;
        bounding_box: ApiBoundingBox;
        detected_at: string;
      }>
    >(`/vision/detections?${qs.toString()}`);
  },
  startCameraSession: (
    cameraId: number,
    payload: { source_override?: string; inference_fps?: number; run_inference?: boolean } = {},
  ) =>
    request<ApiCameraSessionStatus>(`/cameras/${cameraId}/start`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  stopCameraSession: (cameraId: number) =>
    request<ApiCameraSessionStatus>(`/cameras/${cameraId}/stop`, { method: "POST" }),
  cameraSessionStatus: (cameraId: number) =>
    request<ApiCameraSessionStatus>(`/cameras/${cameraId}/status`),
  resetCameraTracking: (cameraId: number) =>
    request<{ camera_id: number; camera_code: string; tracker_name: string; reset: boolean; next_session_id: string }>(
      `/cameras/${cameraId}/tracking/reset`,
      { method: "POST" },
    ),
  getCameraTracks: (cameraId: number, limit = 50) =>
    request<{
      camera_id: number;
      camera_code: string;
      tracker_name: string;
      session_id: string | null;
      active_track_count: number;
      unique_person_count: number;
      active_tracks: ApiActiveTrackItem[];
    }>(`/cameras/${cameraId}/tracks?limit=${limit}`),

  // Step 4.2: Custom PPE model endpoints
  ppeModelInfo: (load = true) => request<ApiPpeModelInfo>(`/ppe/model-info?load=${load}`),
  ppeHealth: () =>
    request<{
      service: string;
      status: "loaded" | "pending" | "unavailable";
      loaded: boolean;
      supported_ppe_classes: string[];
      unsupported_ppe_classes: string[];
      supported_ppe_items?: string[];
      unsupported_ppe_items?: string[];
      supported_model_classes?: string[];
      unsupported_model_classes?: string[];
      error: string | null;
    }>("/ppe/health"),
  ppeSummary: (params?: { camera_id?: number; department_id?: number }) => {
    const qs = new URLSearchParams();
    if (params?.camera_id !== undefined) qs.set("camera_id", String(params.camera_id));
    if (params?.department_id !== undefined) qs.set("department_id", String(params.department_id));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<ApiPpeSummary>(`/ppe/summary${suffix}`);
  },

  // Step 4.3: Safety Zone Monitoring (Polygon Zones)
  listSafetyZones: (params?: { department_id?: number; camera_id?: number; active?: boolean }) => {
    const qs = new URLSearchParams();
    if (params?.department_id !== undefined) qs.set("department_id", String(params.department_id));
    if (params?.camera_id !== undefined) qs.set("camera_id", String(params.camera_id));
    if (params?.active !== undefined) qs.set("active", String(params.active));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<ApiSafetyZonePolygon[]>(`/safety-zones${suffix}`);
  },
  safetyZoneStatus: () => request<ApiSafetyZoneStatus>("/safety-zones/status"),
  createSafetyZone: (payload: {
    name: string;
    description: string;
    zone_type: "restricted" | "danger" | "warning";
    severity: "warning" | "critical" | "emergency";
    department_id: number;
    location_zone_id?: number | null;
    camera_id: number;
    polygon_points: ApiPolygonPoint[];
    active: boolean;
  }) =>
    request<ApiSafetyZonePolygon>("/safety-zones", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateSafetyZone: (
    id: number,
    payload: Partial<{
      name: string;
      description: string;
      zone_type: "restricted" | "danger" | "warning";
      severity: "warning" | "critical" | "emergency";
      department_id: number;
      location_zone_id: number | null;
      camera_id: number;
      polygon_points: ApiPolygonPoint[];
      active: boolean;
    }>,
  ) =>
    request<ApiSafetyZonePolygon>(`/safety-zones/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteSafetyZone: (id: number, deactivate = false) =>
    request<{ id: number; deleted?: boolean; deactivated?: boolean }>(
      `/safety-zones/${id}?deactivate=${deactivate}`,
      { method: "DELETE" },
    ),
  safetyZoneHistory: (id: number, limit = 50) =>
    request<ApiZoneEventItem[]>(`/safety-zones/${id}/history?limit=${limit}`),

  // Step 4.4: Unsafe Activity Detection
  activityStatus: (load = true) => request<ApiActivityStatus>(`/activities/status?load=${load}`),
  listActivityRules: () => request<ApiActivityRule[]>("/activities/rules"),
  updateActivityRule: (
    activityType: string,
    payload: Partial<{
      enabled: boolean;
      severity: "warning" | "critical" | "emergency";
      cooldown_seconds: number;
      configuration: Record<string, unknown>;
    }>,
  ) =>
    request<ApiActivityRule>(`/activities/rules/${activityType}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  listActivityHistory: (limit = 50) =>
    request<ApiActivityDetectionItem[]>(`/activities/history?limit=${limit}`),

  // Step 5: Reports & Analytics + Exports
  analyticsOverview: (params: AnalyticsFilterParams) =>
    request<ApiAnalyticsOverview>(`/analytics/overview${buildAnalyticsQuery(params)}`),
  analyticsTrends: (params: AnalyticsFilterParams) =>
    request<ApiAnalyticsTrends>(`/analytics/trends${buildAnalyticsQuery(params)}`),
  analyticsDepartments: (params: AnalyticsFilterParams) =>
    request<ApiAnalyticsDepartments>(`/analytics/departments${buildAnalyticsQuery(params)}`),
  analyticsSafetyZones: (params: AnalyticsFilterParams & { zone_type?: string; page?: number; page_size?: number }) =>
    request<ApiAnalyticsSafetyZones>(`/analytics/safety-zones${buildAnalyticsQuery(params)}`),
  analyticsActivities: (params: AnalyticsFilterParams) =>
    request<ApiAnalyticsActivities>(`/analytics/activities${buildAnalyticsQuery(params)}`),
  analyticsPpe: (params: AnalyticsFilterParams) =>
    request<ApiAnalyticsPpe>(`/analytics/ppe${buildAnalyticsQuery(params)}`),
  analyticsIncidents: (
    params: AnalyticsFilterParams & { severity?: string; status?: string; page?: number; page_size?: number },
  ) => request<ApiAnalyticsIncidents>(`/analytics/incidents${buildAnalyticsQuery(params)}`),
  downloadAnalyticsExport: async (
    format: "csv" | "xlsx" | "pdf",
    section: "overview" | "departments" | "safety-zones" | "activities" | "ppe" | "incidents",
    params: AnalyticsFilterParams & { zone_type?: string; severity?: string; status?: string },
  ): Promise<{ blob: Blob; filename: string }> => {
    const qs = new URLSearchParams();
    qs.set("format", format);
    qs.set("section", section);
    if (params.range) qs.set("range", params.range);
    if (params.start_date) qs.set("start_date", params.start_date);
    if (params.end_date) qs.set("end_date", params.end_date);
    if (params.department_id !== undefined) qs.set("department_id", String(params.department_id));
    if (params.camera_id !== undefined) qs.set("camera_id", String(params.camera_id));
    if (params.zone_type) qs.set("zone_type", params.zone_type);
    if (params.severity) qs.set("severity", params.severity);
    if (params.status) qs.set("status", params.status);

    const res = await apiFetch(`/analytics/export?${qs.toString()}`, undefined, false);
    if (!res.ok) {
      throw new Error(await extractErrorDetail(res, "Export failed"));
    }
    const disposition = res.headers.get("Content-Disposition") ?? "";
    const match = disposition.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
    const filename = match?.[1] ?? `worker_safety_report_${section}.${format}`;
    return { blob: await res.blob(), filename };
  },
};

export type AnalyticsRangePreset = "today" | "7d" | "30d" | "90d" | "custom";

export interface AnalyticsFilterParams {
  range?: AnalyticsRangePreset;
  start_date?: string;
  end_date?: string;
  department_id?: number;
  camera_id?: number;
  zone_type?: string;
  severity?: string;
  status?: string;
  page?: number;
  page_size?: number;
}

function buildAnalyticsQuery(params: AnalyticsFilterParams): string {
  const qs = new URLSearchParams();
  if (params.range) qs.set("range", params.range);
  if (params.start_date) qs.set("start_date", params.start_date);
  if (params.end_date) qs.set("end_date", params.end_date);
  if (params.department_id !== undefined) qs.set("department_id", String(params.department_id));
  if (params.camera_id !== undefined) qs.set("camera_id", String(params.camera_id));
  if (params.zone_type) qs.set("zone_type", params.zone_type);
  if (params.severity) qs.set("severity", params.severity);
  if (params.status) qs.set("status", params.status);
  if (params.page !== undefined) qs.set("page", String(params.page));
  if (params.page_size !== undefined) qs.set("page_size", String(params.page_size));
  const str = qs.toString();
  return str ? `?${str}` : "";
}

export interface ApiAnalyticsDateRange {
  preset: string;
  start_date: string;
  end_date: string;
}

export interface ApiAnalyticsOverview {
  date_range: ApiAnalyticsDateRange;
  filters: { department_id: number | null; camera_id: number | null };
  data_source: string;
  incidents: {
    total: number;
    open: number;
    acknowledged: number;
    investigating: number;
    resolved: number;
    dismissed: number;
    critical_active: number;
    by_severity: { warning: number; critical: number; emergency: number };
  };
  alerts: { total: number; unread: number; unacknowledged: number };
  detections: {
    total_ai_detections: number;
    total_activity_detections: number;
    confirmed_activity_detections: number;
    suspected_activity_detections: number;
  };
  safety_zones: {
    total_violations: number;
    restricted_entries: number;
    danger_entries: number;
    warning_entries: number;
    exits: number;
  };
  activities: {
    mobile_phone_usage_total: number;
    mobile_phone_usage_confirmed: number;
    running_total: number;
    running_confirmed: number;
  };
  ppe: {
    model_status: string;
    model_loaded: boolean;
    model_path: string | null;
    supported_ppe_classes: string[];
    has_data: boolean;
    total_evaluations: number;
    compliant_count: number;
    non_compliant_count: number;
    uncertain_count: number;
    helmet_detected: number;
    helmet_missing: number;
    safety_vest_detected: number;
    safety_vest_missing: number;
    helmet_compliance_pct: number | null;
    safety_vest_compliance_pct: number | null;
    overall_compliance_pct: number | null;
    message: string | null;
  };
  cameras: { total: number; active_online: number; offline: number; maintenance: number };
  departments_count: number;
}

export type ApiAnalyticsTrendPoint = ApiAnalyticsTrends["series"][number];

export interface ApiAnalyticsTrends {
  date_range: ApiAnalyticsDateRange;
  series: Array<{
    date: string;
    incidents: number;
    warning: number;
    critical: number;
    emergency: number;
    zone_entries: number;
    activity_detections: number;
    mobile_phone_usage: number;
    running: number;
    alerts: number;
  }>;
}

export interface ApiAnalyticsDepartments {
  date_range: ApiAnalyticsDateRange;
  items: Array<{
    department_id: number;
    department_code: string;
    department_name: string;
    camera_count: number;
    online_cameras: number;
    total_incidents: number;
    open_incidents: number;
    resolved_incidents: number;
    dismissed_incidents: number;
    critical_incidents: number;
    safety_zone_violations: number;
    unsafe_activity_detections: number;
    confirmed_activity_detections: number;
    ppe_evaluations: number;
    ppe_compliance_pct: number | null;
  }>;
}

export interface ApiAnalyticsSafetyZones {
  date_range: ApiAnalyticsDateRange;
  zones: Array<{
    safety_zone_id: number;
    zone_name: string;
    zone_type: string;
    severity: string;
    active: boolean;
    department_id: number;
    department_name: string;
    camera_id: number;
    camera_code: string;
    camera_name: string;
    entry_events: number;
    exit_events: number;
    total_violations: number;
    severity_distribution: { warning: number; critical: number; emergency: number };
  }>;
  summary: {
    total_zones: number;
    total_entries: number;
    total_exits: number;
    total_violations: number;
  };
  incident_history: Paginated<{
    id: number;
    code: string;
    safety_zone_id: number | null;
    zone_name: string;
    zone_type: string;
    department_name: string;
    camera_code: string;
    track_id: number | null;
    violation_type: string;
    severity: string;
    status: string;
    created_at: string;
  }>;
}

export interface ApiAnalyticsActivities {
  date_range: ApiAnalyticsDateRange;
  supported_activities: Array<{
    activity_type: string;
    display_name: string;
    support_status: string;
    total_detections: number;
    confirmed_detections: number;
    suspected_detections: number;
    severity_distribution: { warning: number; critical: number; emergency: number };
  }>;
  unavailable_activities: Array<{
    activity_type: string;
    display_name: string;
    status: string;
    reason: string;
  }>;
  by_department: Array<{
    department_id: number;
    department_name: string;
    total: number;
    confirmed: number;
    suspected: number;
  }>;
  by_camera: Array<{
    camera_id: number;
    camera_code: string;
    camera_name: string;
    total: number;
    confirmed: number;
  }>;
  trends: Array<{
    date: string;
    mobile_phone_usage: number;
    running: number;
    confirmed: number;
    suspected: number;
  }>;
}

export interface ApiAnalyticsPpe {
  date_range: ApiAnalyticsDateRange;
  model_status: string;
  model_loaded: boolean;
  model_path: string | null;
  supported_ppe_classes: string[];
  has_data: boolean;
  total_evaluations: number;
  compliant_count: number;
  non_compliant_count: number;
  uncertain_count: number;
  helmet_detected: number;
  helmet_missing: number;
  safety_vest_detected: number;
  safety_vest_missing: number;
  helmet_compliance_pct: number | null;
  safety_vest_compliance_pct: number | null;
  overall_compliance_pct: number | null;
  message: string | null;
  by_department: Array<{
    department_id: number;
    department_name: string;
    total_evaluations: number;
    compliant: number;
    non_compliant: number;
    overall_compliance_pct: number | null;
    helmet_compliance_pct: number | null;
    safety_vest_compliance_pct: number | null;
  }>;
  by_camera: Array<{
    camera_id: number;
    camera_code: string;
    camera_name: string;
    total_evaluations: number;
    violations: number;
    helmet_missing: number;
    safety_vest_missing: number;
  }>;
  trends: Array<{
    date: string;
    compliant: number;
    non_compliant: number;
    helmet_missing: number;
    safety_vest_missing: number;
  }>;
}

export interface ApiAnalyticsIncidents {
  date_range: ApiAnalyticsDateRange;
  total_incidents: number;
  resolved_incidents: number;
  dismissed_incidents: number;
  by_category: Array<{ category: string; count: number }>;
  by_severity: { warning: number; critical: number; emergency: number };
  by_status: {
    open: number;
    acknowledged: number;
    investigating: number;
    resolved: number;
    dismissed: number;
  };
  by_department: Array<{ department_id: number; department_name: string; count: number }>;
  by_camera: Array<{ camera_id: number; camera_code: string; camera_name: string; count: number }>;
  timing: {
    acknowledged_sample_count: number;
    avg_acknowledgement_seconds: number | null;
    resolved_sample_count: number;
    avg_resolution_seconds: number | null;
  };
  records: Paginated<{
    id: number;
    code: string;
    title: string;
    category: string;
    violation_type: string;
    severity: string;
    status: string;
    department_name: string;
    zone_name: string;
    camera_code: string;
    track_id: number | null;
    confidence: number | null;
    created_at: string;
    acknowledged_at: string | null;
    resolved_at: string | null;
    acknowledgement_time_seconds: number | null;
    resolution_time_seconds: number | null;
  }>;
}
