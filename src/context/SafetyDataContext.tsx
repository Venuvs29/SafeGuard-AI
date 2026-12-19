import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useAuth } from "@/context/AuthContext";
import { INITIAL_SETTINGS } from "@/data/mockData";
import {
  api,
  type ApiAlert,
  type ApiCamera,
  type ApiCameraStats,
  type ApiDashboardStats,
  type ApiDepartment,
  type ApiDepartmentStats,
  type ApiHealth,
  type ApiIncident,
  type ApiIncidentStatistics,
  type ApiSafetyRule,
  type ApiTask,
  type ApiWorker,
  type ApiZone,
} from "@/services/api";
import type {
  AlertItem,
  AppSettings,
  CameraFeed,
  Department,
  Incident,
  IncidentStatus,
  PpeItem,
  SafetyRule,
  SafetyZone,
  TaskItem,
  Worker,
} from "@/types/safety";

function mapDepartment(d: ApiDepartment): Department {
  return {
    id: String(d.id),
    code: d.department_code,
    name: d.department_name,
    manager: d.status === "active" ? "Assigned Lead" : "Inactive",
    description: d.description,
    safetyScore: d.safety_score,
    safetyStatus: d.safety_status,
    createdAt: d.created_at,
  };
}

function mapZone(z: ApiZone): SafetyZone {
  const cfg = z.zone_configuration ?? {};
  const risk =
    cfg.risk_level === "High" || cfg.risk_level === "Moderate" || cfg.risk_level === "Low"
      ? cfg.risk_level
      : "Moderate";
  return {
    id: String(z.id),
    name: z.zone_name,
    code: z.zone_code,
    departmentId: String(z.department_id),
    departmentName: z.department_name,
    type:
      z.zone_type === "welding"
        ? "Welding"
        : z.zone_type === "assembly"
          ? "Assembly"
          : z.zone_type === "warehouse"
            ? "Warehouse"
            : z.zone_type === "loading_dock"
              ? "Loading Dock"
              : "Machinery",
    riskLevel: risk,
    requiredPpe: z.required_ppe as PpeItem[],
    warningRadiusMeters: Number(cfg.warning_radius_m ?? 2.5),
    criticalRadiusMeters: Number(cfg.critical_radius_m ?? 1.2),
    status: z.safety_status,
    description: z.description,
  };
}

function mapCamera(c: ApiCamera, previewFlags: Record<string, boolean>): CameraFeed {
  const idStr = String(c.id);
  return {
    id: idStr,
    code: c.camera_code,
    name: c.camera_name,
    departmentId: String(c.department_id),
    departmentName: c.department_name,
    zoneId: String(c.zone_id),
    zoneName: c.zone_name,
    status: c.status,
    previewActive: previewFlags[idStr] ?? false,
    resolution: "1920x1080",
    fps: 30,
    workerCount: c.worker_count,
    safetyStatus: c.safety_status,
    lastActivity: c.created_at,
    uptimePercent: c.status === "online" ? 99.0 : c.status === "maintenance" ? 85.0 : 60.0,
    note: `DB slot (${c.camera_source}) — physical camera stream & YOLO detection pending Step 3+.`,
  };
}

function mapTask(t: ApiTask): TaskItem {
  return {
    id: String(t.id),
    name: t.task_name,
    description: t.description,
    departmentId: String(t.department_id),
    departmentName: t.department_name,
    status: t.status,
    workerCount: t.worker_count,
  };
}

function mapWorker(w: ApiWorker): Worker {
  return {
    id: String(w.id),
    employeeCode: w.worker_code,
    name: w.name,
    role: w.task_name || "Plant Associate",
    departmentId: String(w.department_id),
    departmentName: w.department_name,
    zoneId: String(w.zone_id),
    zoneName: w.zone_name,
    taskId: w.task_id ? String(w.task_id) : null,
    assignedTask: w.task_name || "Unassigned",
    requiredPpe: w.required_ppe as PpeItem[],
    qrCodeId: w.qr_token,
    verificationStatus: w.verification_status,
    currentStatus: w.safety_status,
    shift: "Morning",
    safetyScore: w.safety_score,
  };
}

const SETTINGS_STORAGE_KEY = "safeguard_ui_settings_v1";

function loadPersistedSettings(): AppSettings {
  try {
    const raw = window.localStorage.getItem(SETTINGS_STORAGE_KEY);
    if (!raw) return INITIAL_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<AppSettings>;
    return { ...INITIAL_SETTINGS, ...parsed };
  } catch {
    return INITIAL_SETTINGS;
  }
}

function mapCategory(ev: ApiIncident): Incident["category"] {
  const cat = ev.category?.toLowerCase();
  if (cat === "safety_zone") return "Restricted Zone";
  if (cat === "ppe_violation") return "PPE Violation";
  if (cat === "unsafe_activity") return "Unsafe Activity";
  const vtype = ev.violation_type.toLowerCase();
  if (vtype.includes("helmet") || vtype.includes("vest") || vtype.includes("ppe")) return "PPE Violation";
  if (vtype.includes("proximity")) return "Machine Proximity";
  if (vtype.includes("fire") || vtype.includes("smoke")) return "Fire / Smoke";
  return "Restricted Zone";
}

function mapIncident(ev: ApiIncident): Incident {
  return {
    id: String(ev.id),
    code: ev.code,
    title: ev.title,
    category: mapCategory(ev),
    severity: ev.severity,
    status: ev.status,
    departmentId: String(ev.department_id),
    departmentName: ev.department_name,
    workerName: ev.worker_name ?? "Unknown / Tracked",
    workerCode: ev.worker_code ?? (ev.track_id != null ? `Track #${ev.track_id}` : "—"),
    zoneName: ev.zone_name,
    cameraCode: ev.camera_code ?? "—",
    cameraName: ev.camera_name ?? "—",
    timestamp: ev.created_at,
    description: ev.description,
    recommendedAction: `Review ${ev.violation_type.replace(/_/g, " ")} policy compliance and confirm clearance.`,
    sourceType: ev.source_type,
    trackId: ev.track_id,
    confidence: ev.confidence,
    safetyZoneId: ev.safety_zone_id,
    dismissalReason: ev.dismissal_reason,
    eventMetadata: ev.event_metadata,
    statusHistory: ev.status_history,
    acknowledgedAt: ev.acknowledged_at,
    resolvedAt: ev.resolved_at,
  };
}

function mapAlert(a: ApiAlert): AlertItem {
  return {
    id: String(a.id),
    eventId: String(a.event_id),
    title: a.title || `${a.severity.charAt(0).toUpperCase() + a.severity.slice(1)}: ${a.violation_type.replace(/_/g, " ")}`,
    message: a.message,
    severity: a.severity,
    departmentName: a.department_name,
    zoneName: a.zone_name,
    timestamp: a.created_at,
    isRead: Boolean(a.is_read),
    acknowledged: a.acknowledged,
  };
}

function mapRule(r: ApiSafetyRule): SafetyRule {
  const cfg = r.configuration ?? {};
  const cat =
    cfg.category === "PPE" || cfg.category === "Proximity" || cfg.category === "Hazard"
      ? cfg.category
      : "PPE";
  return {
    id: String(r.id),
    key: r.violation_type,
    title: r.rule_name,
    category: cat,
    description: String(cfg.description ?? "Configured backend safety policy rule."),
    enabled: r.enabled,
    severity: r.severity,
    scoreDeduction: r.deduction_points,
    warningThresholdMeters:
      cfg.warning_threshold_m != null ? Number(cfg.warning_threshold_m) : undefined,
    criticalThresholdMeters:
      cfg.critical_threshold_m != null ? Number(cfg.critical_threshold_m) : undefined,
  };
}

interface SafetyDataContextValue {
  departments: Department[];
  zones: SafetyZone[];
  cameras: CameraFeed[];
  tasks: TaskItem[];
  workers: Worker[];
  incidents: Incident[];
  alerts: AlertItem[];
  rules: SafetyRule[];
  settings: AppSettings;
  dashboardStats: ApiDashboardStats | null;
  departmentStats: ApiDepartmentStats[];
  cameraStats: ApiCameraStats | null;
  incidentStats: ApiIncidentStatistics | null;
  backendHealth: ApiHealth | null;
  isLoading: boolean;
  isBackendConnected: boolean;
  apiError: string | null;
  refreshAll: () => Promise<void>;

  // Departments
  addDepartment: (dept: Omit<Department, "id" | "createdAt">) => Promise<void>;
  updateDepartment: (id: string, patch: Partial<Department>) => Promise<void>;
  deleteDepartment: (id: string) => Promise<void>;

  // Cameras (DB status update + local placeholder preview flag)
  toggleCameraPreview: (id: string, active: boolean) => Promise<void>;

  // Workers
  addWorker: (worker: Omit<Worker, "id" | "qrCodeId">) => Promise<void>;
  updateWorker: (id: string, patch: Partial<Worker>) => Promise<void>;
  deleteWorker: (id: string) => Promise<void>;

  // Zones
  addZone: (zone: Omit<SafetyZone, "id">) => Promise<void>;
  updateZone: (id: string, patch: Partial<SafetyZone>) => Promise<void>;
  deleteZone: (id: string) => Promise<void>;

  // Incidents & Alerts
  updateIncidentStatus: (id: string, status: IncidentStatus) => Promise<void>;
  acknowledgeIncident: (id: string, note?: string) => Promise<void>;
  investigateIncident: (id: string, note?: string) => Promise<void>;
  resolveIncident: (id: string, note?: string) => Promise<void>;
  dismissIncident: (id: string, reason: string) => Promise<void>;
  markAlertRead: (id: string) => Promise<void>;
  markAllAlertsRead: () => Promise<void>;
  acknowledgeAlert: (id: string) => Promise<void>;
  acknowledgeAllAlerts: () => Promise<void>;

  // Safety Rules
  updateRule: (id: string, patch: Partial<SafetyRule>) => Promise<void>;

  // Settings
  updateSettings: (patch: Partial<AppSettings>) => void;
  resetDemoData: () => void;

  unreadAlertCount: number;
}

const SafetyDataContext = createContext<SafetyDataContextValue | null>(null);

export function SafetyDataProvider({ children }: { children: ReactNode }) {
  const [departments, setDepartments] = useState<Department[]>([]);
  const [zones, setZones] = useState<SafetyZone[]>([]);
  const [cameras, setCameras] = useState<CameraFeed[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [workers, setWorkers] = useState<Worker[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [rules, setRules] = useState<SafetyRule[]>([]);
  const [settings, setSettings] = useState<AppSettings>(() => loadPersistedSettings());
  const [dashboardStats, setDashboardStats] = useState<ApiDashboardStats | null>(null);
  const [departmentStats, setDepartmentStats] = useState<ApiDepartmentStats[]>([]);
  const [cameraStats, setCameraStats] = useState<ApiCameraStats | null>(null);
  const [incidentStats, setIncidentStats] = useState<ApiIncidentStatistics | null>(null);
  const [backendHealth, setBackendHealth] = useState<ApiHealth | null>(null);

  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isBackendConnected, setIsBackendConnected] = useState<boolean>(false);
  const [apiError, setApiError] = useState<string | null>(null);
  const [previewFlags, setPreviewFlags] = useState<Record<string, boolean>>({});
  const previewFlagsRef = useRef<Record<string, boolean>>({});
  useEffect(() => {
    previewFlagsRef.current = previewFlags;
  }, [previewFlags]);

  const refreshAll = useCallback(async () => {
    setIsLoading(true);
    try {
      const [
        health,
        deptRes,
        zoneRes,
        camRes,
        taskRes,
        workerRes,
        ruleRes,
        incRes,
        incStats,
        alertRes,
        dashStats,
        deptStats,
        camStats,
      ] = await Promise.all([
        api.health(),
        api.listDepartments(),
        api.listZones(),
        api.listCameras(),
        api.listTasks(),
        api.listWorkers(),
        api.listSafetyRules(),
        api.listIncidents(),
        api.incidentStatistics(),
        api.listAlerts(),
        api.dashboardStats(),
        api.departmentStats(),
        api.cameraStats(),
      ]);

      setBackendHealth(health);
      setDepartments(deptRes.items.map(mapDepartment));
      setZones(zoneRes.items.map(mapZone));
      setCameras(camRes.items.map((c) => mapCamera(c, previewFlagsRef.current)));
      setTasks(taskRes.items.map(mapTask));
      setWorkers(workerRes.items.map(mapWorker));
      setRules(ruleRes.map(mapRule));
      setIncidents(incRes.items.map(mapIncident));
      setIncidentStats(incStats);
      setAlerts(alertRes.map(mapAlert));
      setDashboardStats(dashStats);
      setDepartmentStats(deptStats);
      setCameraStats(camStats);
      setIsBackendConnected(true);
      setApiError(null);
    } catch (err) {
      setIsBackendConnected(false);
      setApiError(err instanceof Error ? err.message : "Failed to connect to FastAPI backend");
    } finally {
      setIsLoading(false);
    }
  }, []);

  const { authReady, isAuthenticated } = useAuth();

  useEffect(() => {
    if (!authReady || !isAuthenticated) return;
    void refreshAll();
    // Periodically refresh incident/alert counts without full page reload
    const timer = window.setInterval(() => {
      void Promise.all([api.listAlerts(), api.incidentStatistics()])
        .then(([list, stats]) => {
          setAlerts(list.map(mapAlert));
          setIncidentStats(stats);
          setIsBackendConnected(true);
        })
        .catch((err) => {
          setIsBackendConnected(false);
          setApiError(err instanceof Error ? err.message : "Backend polling failed.");
        });
    }, 15000);
    return () => window.clearInterval(timer);
  }, [authReady, isAuthenticated, refreshAll]);

  const addDepartment = async (dept: Omit<Department, "id" | "createdAt">) => {
    await api.createDepartment({
      department_code: dept.code,
      department_name: dept.name,
      description: dept.description,
      status: "active",
    });
    await refreshAll();
  };

  const updateDepartment = async (id: string, patch: Partial<Department>) => {
    await api.updateDepartment(Number(id), {
      department_code: patch.code,
      department_name: patch.name,
      description: patch.description,
    });
    await refreshAll();
  };

  const deleteDepartment = async (id: string) => {
    await api.deleteDepartment(Number(id));
    await refreshAll();
  };

  const toggleCameraPreview = async (id: string, active: boolean) => {
    const prevValue = previewFlagsRef.current[id];
    setPreviewFlags((prev) => ({ ...prev, [id]: active }));
    const target = cameras.find((c) => c.id === id);
    if (target) {
      const nextStatus = active ? "online" : target.status === "offline" ? "offline" : "maintenance";
      try {
        await api.updateCamera(Number(id), { status: nextStatus });
        await refreshAll();
      } catch (err) {
        setPreviewFlags((prev) => {
          const next = { ...prev };
          if (prevValue === undefined) {
            delete next[id];
          } else {
            next[id] = prevValue;
          }
          return next;
        });
        setApiError(err instanceof Error ? err.message : "Failed to update camera status");
        throw err;
      }
    }
  };

  const addWorker = async (worker: Omit<Worker, "id" | "qrCodeId">) => {
    await api.createWorker({
      worker_code: worker.employeeCode,
      name: worker.name,
      department_id: Number(worker.departmentId),
      zone_id: Number(worker.zoneId),
      task_id: worker.taskId ? Number(worker.taskId) : null,
      verification_status: worker.verificationStatus,
    });
    await refreshAll();
  };

  const updateWorker = async (id: string, patch: Partial<Worker>) => {
    await api.updateWorker(Number(id), {
      worker_code: patch.employeeCode,
      name: patch.name,
      department_id: patch.departmentId ? Number(patch.departmentId) : undefined,
      zone_id: patch.zoneId ? Number(patch.zoneId) : undefined,
      task_id: patch.taskId !== undefined ? (patch.taskId ? Number(patch.taskId) : null) : undefined,
      verification_status: patch.verificationStatus,
    });
    await refreshAll();
  };

  const deleteWorker = async (id: string) => {
    await api.deleteWorker(Number(id));
    await refreshAll();
  };

  const addZone = async (zone: Omit<SafetyZone, "id">) => {
    await api.createZone({
      zone_code: zone.code,
      zone_name: zone.name,
      department_id: Number(zone.departmentId),
      description: zone.description,
      zone_type: zone.type.toLowerCase().replace(" ", "_"),
      zone_configuration: {
        warning_radius_m: zone.warningRadiusMeters,
        critical_radius_m: zone.criticalRadiusMeters,
        risk_level: zone.riskLevel,
      },
    });
    await refreshAll();
  };

  const updateZone = async (id: string, patch: Partial<SafetyZone>) => {
    const existing = zones.find((z) => z.id === id);
    await api.updateZone(Number(id), {
      zone_code: patch.code,
      zone_name: patch.name,
      department_id: patch.departmentId ? Number(patch.departmentId) : undefined,
      description: patch.description,
      zone_configuration: {
        warning_radius_m: patch.warningRadiusMeters ?? existing?.warningRadiusMeters ?? 2.5,
        critical_radius_m: patch.criticalRadiusMeters ?? existing?.criticalRadiusMeters ?? 1.2,
        risk_level: patch.riskLevel ?? existing?.riskLevel ?? "Moderate",
      },
    });
    await refreshAll();
  };

  const deleteZone = async (id: string) => {
    await api.deleteZone(Number(id));
    await refreshAll();
  };

  const updateIncidentStatus = async (id: string, status: IncidentStatus) => {
    if (status === "acknowledged") await api.acknowledgeIncident(Number(id));
    else if (status === "investigating") await api.investigateIncident(Number(id));
    else if (status === "resolved") await api.resolveIncident(Number(id));
    else await api.updateEvent(Number(id), { status: "open" });
    await refreshAll();
  };

  const acknowledgeIncident = async (id: string, note = "") => {
    await api.acknowledgeIncident(Number(id), note);
    await refreshAll();
  };

  const investigateIncident = async (id: string, note = "") => {
    await api.investigateIncident(Number(id), note);
    await refreshAll();
  };

  const resolveIncident = async (id: string, note = "") => {
    await api.resolveIncident(Number(id), note);
    await refreshAll();
  };

  const dismissIncident = async (id: string, reason: string) => {
    await api.dismissIncident(Number(id), reason);
    await refreshAll();
  };

  const markAlertRead = async (id: string) => {
    await api.markAlertRead(Number(id));
    await refreshAll();
  };

  const markAllAlertsRead = async () => {
    await api.markAllAlertsRead();
    await refreshAll();
  };

  const acknowledgeAlert = async (id: string) => {
    await api.acknowledgeAlert(Number(id));
    await refreshAll();
  };

  const acknowledgeAllAlerts = async () => {
    const unread = alerts.filter((a) => !a.acknowledged);
    await Promise.all(unread.map((a) => api.acknowledgeAlert(Number(a.id))));
    await refreshAll();
  };

  const updateRule = async (id: string, patch: Partial<SafetyRule>) => {
    const existing = rules.find((r) => r.id === id);
    await api.updateSafetyRule(Number(id), {
      rule_name: patch.title,
      severity: patch.severity,
      deduction_points: patch.scoreDeduction,
      enabled: patch.enabled,
      configuration: {
        category: existing?.category ?? "PPE",
        description: existing?.description ?? "",
        warning_threshold_m: patch.warningThresholdMeters ?? existing?.warningThresholdMeters,
        critical_threshold_m: patch.criticalThresholdMeters ?? existing?.criticalThresholdMeters,
      },
    });
    await refreshAll();
  };

  const updateSettings = (patch: Partial<AppSettings>) => {
    setSettings((prev) => {
      const next = { ...prev, ...patch };
      try {
        window.localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  const resetDemoData = () => {
    setSettings(INITIAL_SETTINGS);
    try {
      window.localStorage.removeItem(SETTINGS_STORAGE_KEY);
    } catch {
      // ignore storage errors
    }
    void refreshAll();
  };

  const unreadAlertCount = useMemo(
    () => alerts.filter((a) => !a.isRead).length,
    [alerts],
  );

  return (
    <SafetyDataContext.Provider
      value={{
        departments,
        zones,
        cameras,
        tasks,
        workers,
        incidents,
        alerts,
        rules,
        settings,
        dashboardStats,
        departmentStats,
        cameraStats,
        incidentStats,
        backendHealth,
        isLoading,
        isBackendConnected,
        apiError,
        refreshAll,
        addDepartment,
        updateDepartment,
        deleteDepartment,
        toggleCameraPreview,
        addWorker,
        updateWorker,
        deleteWorker,
        addZone,
        updateZone,
        deleteZone,
        updateIncidentStatus,
        acknowledgeIncident,
        investigateIncident,
        resolveIncident,
        dismissIncident,
        markAlertRead,
        markAllAlertsRead,
        acknowledgeAlert,
        acknowledgeAllAlerts,
        updateRule,
        updateSettings,
        resetDemoData,
        unreadAlertCount,
      }}
    >
      {children}
    </SafetyDataContext.Provider>
  );
}

export function useSafetyData() {
  const ctx = useContext(SafetyDataContext);
  if (!ctx) {
    throw new Error("useSafetyData must be used inside SafetyDataProvider");
  }
  return ctx;
}
