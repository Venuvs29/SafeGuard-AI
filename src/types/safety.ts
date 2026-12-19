export type SafetyStatus = "safe" | "warning" | "critical" | "emergency";

export type IncidentStatus = "open" | "acknowledged" | "investigating" | "resolved" | "dismissed";

export type CameraStatus = "online" | "offline" | "maintenance";

export type VerificationStatus = "verified" | "pending" | "expired";

export type PpeItem =
  | "Hard Hat"
  | "Safety Vest"
  | "Safety Goggles"
  | "Gloves"
  | "Steel-Toe Boots"
  | "Ear Protection"
  | "Respirator";

export interface Department {
  id: string;
  code: string;
  name: string;
  manager: string;
  description: string;
  safetyScore: number;
  safetyStatus: SafetyStatus;
  createdAt: string;
}

export interface SafetyZone {
  id: string;
  name: string;
  code: string;
  departmentId: string;
  departmentName: string;
  type: "Machinery" | "Assembly" | "Warehouse" | "Welding" | "Maintenance" | "Loading Dock";
  riskLevel: "Low" | "Moderate" | "High";
  requiredPpe: PpeItem[];
  warningRadiusMeters: number;
  criticalRadiusMeters: number;
  status: SafetyStatus;
  description: string;
}

export interface CameraFeed {
  id: string;
  code: string;
  name: string;
  departmentId: string;
  departmentName: string;
  zoneId: string;
  zoneName: string;
  status: CameraStatus;
  previewActive: boolean;
  resolution: string;
  fps: number;
  workerCount: number;
  safetyStatus: SafetyStatus;
  lastActivity: string;
  uptimePercent: number;
  note: string;
}

export interface TaskItem {
  id: string;
  name: string;
  description: string;
  departmentId: string;
  departmentName: string;
  status: "active" | "inactive";
  workerCount: number;
}

export interface Worker {
  id: string;
  employeeCode: string;
  name: string;
  role: string;
  departmentId: string;
  departmentName: string;
  zoneId: string;
  zoneName: string;
  taskId?: string | null;
  assignedTask: string;
  requiredPpe: PpeItem[];
  qrCodeId: string;
  verificationStatus: VerificationStatus;
  currentStatus: SafetyStatus;
  shift: "Morning" | "Afternoon" | "Night";
  safetyScore: number;
}

export interface Incident {
  id: string;
  code: string;
  title: string;
  category:
    | "PPE Violation"
    | "Machine Proximity"
    | "Fire / Smoke"
    | "Restricted Zone"
    | "Ergonomic / Fall Risk"
    | "Unsafe Activity";
  severity: Exclude<SafetyStatus, "safe">;
  status: IncidentStatus;
  departmentId: string;
  departmentName: string;
  workerName: string;
  workerCode: string;
  zoneName: string;
  cameraCode: string;
  cameraName: string;
  timestamp: string;
  description: string;
  recommendedAction: string;
  sourceType?: string;
  trackId?: number | null;
  confidence?: number | null;
  safetyZoneId?: number | null;
  dismissalReason?: string | null;
  eventMetadata?: Record<string, unknown>;
  statusHistory?: Array<{ status: string; at: string; note?: string }>;
  acknowledgedAt?: string | null;
  resolvedAt?: string | null;
}

export interface AlertItem {
  id: string;
  eventId: string;
  title: string;
  message: string;
  severity: Exclude<SafetyStatus, "safe">;
  departmentName: string;
  zoneName: string;
  timestamp: string;
  isRead: boolean;
  acknowledged: boolean;
}

export interface SafetyTrendPoint {
  date: string;
  label: string;
  safetyScore: number;
  safe: number;
  warning: number;
  critical: number;
  emergency: number;
  isToday?: boolean;
}

export interface SafetyRule {
  id: string;
  key: string;
  title: string;
  category: "PPE" | "Proximity" | "Hazard";
  description: string;
  enabled: boolean;
  severity: Exclude<SafetyStatus, "safe">;
  scoreDeduction: number;
  warningThresholdMeters?: number;
  criticalThresholdMeters?: number;
}

export interface VirtualScenario {
  id: string;
  title: string;
  type:
    | "missing_helmet"
    | "missing_vest"
    | "machine_warning"
    | "machine_critical"
    | "fire"
    | "smoke"
    | "corrective_action";
  severity: SafetyStatus;
  departmentName: string;
  zoneName: string;
  cameraCode: string;
  scoreImpact: number;
  summary: string;
  simulatedTrigger: string;
  recommendedAction: string;
  steps: string[];
}

export interface AppSettings {
  facilityName: string;
  plantCode: string;
  defaultShift: "Morning" | "Afternoon" | "Night";
  emailAlertsEnabled: boolean;
  soundAlertsEnabled: boolean;
  autoAcknowledgeInfo: boolean;
  showDemoBanner: boolean;
}

export type TimeRange = "7d" | "14d" | "30d";

export type ViewDataMode = "ready" | "loading" | "empty" | "error";
