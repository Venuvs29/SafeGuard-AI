import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertTriangle,
  Bell,
  Camera as CameraIcon,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  FileSpreadsheet,
  FileText,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { PageHeader } from "@/components/shared/PageHeader";
import { DashboardLoadingState, ErrorState } from "@/components/shared/StateFeedback";
import { IncidentStatusBadge, SafetyStatusBadge } from "@/components/shared/StatusBadge";
import { useSafetyData } from "@/context/SafetyDataContext";
import {
  api,
  type AnalyticsFilterParams,
  type AnalyticsRangePreset,
  type ApiAnalyticsActivities,
  type ApiAnalyticsDepartments,
  type ApiAnalyticsIncidents,
  type ApiAnalyticsOverview,
  type ApiAnalyticsPpe,
  type ApiAnalyticsSafetyZones,
  type ApiAnalyticsTrends,
} from "@/services/api";
import type { IncidentStatus, SafetyStatus } from "@/types/safety";

const PAGE_SIZE = 10;

function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "N/A";
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  if (seconds < 3600) return `${(seconds / 60).toFixed(1)}m`;
  return `${(seconds / 3600).toFixed(2)}h`;
}

function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatShortDate(ymd: string): string {
  const parts = ymd.split("-");
  if (parts.length !== 3) return ymd;
  return `${parts[1]}/${parts[2]}`;
}

export function ReportsAnalyticsPage() {
  const { departments, cameras } = useSafetyData();

  const [rangePreset, setRangePreset] = useState<AnalyticsRangePreset>("30d");
  const [startDate, setStartDate] = useState<string>("");
  const [endDate, setEndDate] = useState<string>("");
  const [departmentId, setDepartmentId] = useState<string>("");
  const [cameraId, setCameraId] = useState<string>("");
  const [zoneType, setZoneType] = useState<string>("");

  const [zonePage, setZonePage] = useState(1);
  const [incPage, setIncPage] = useState(1);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState<"csv" | "xlsx" | "pdf" | null>(null);
  const [exportMessage, setExportMessage] = useState<string | null>(null);

  const [overview, setOverview] = useState<ApiAnalyticsOverview | null>(null);
  const [trends, setTrends] = useState<ApiAnalyticsTrends | null>(null);
  const [deptData, setDeptData] = useState<ApiAnalyticsDepartments | null>(null);
  const [zoneData, setZoneData] = useState<ApiAnalyticsSafetyZones | null>(null);
  const [actData, setActData] = useState<ApiAnalyticsActivities | null>(null);
  const [ppeData, setPpeData] = useState<ApiAnalyticsPpe | null>(null);
  const [incData, setIncData] = useState<ApiAnalyticsIncidents | null>(null);

  const availableCameras = useMemo(() => {
    if (!departmentId) return cameras;
    return cameras.filter((c) => String(c.departmentId) === departmentId);
  }, [cameras, departmentId]);

  const baseFilterParams = useMemo<AnalyticsFilterParams | null>(() => {
    if (rangePreset === "custom") {
      if (!startDate || !endDate) return null;
      return {
        range: "custom",
        start_date: startDate,
        end_date: endDate,
        department_id: departmentId ? Number(departmentId) : undefined,
        camera_id: cameraId ? Number(cameraId) : undefined,
      };
    }
    return {
      range: rangePreset,
      department_id: departmentId ? Number(departmentId) : undefined,
      camera_id: cameraId ? Number(cameraId) : undefined,
    };
  }, [rangePreset, startDate, endDate, departmentId, cameraId]);

  const loadAnalytics = useCallback(async () => {
    if (!baseFilterParams) {
      if (rangePreset === "custom") {
        setError(
          startDate && endDate && startDate > endDate
            ? "Start date cannot be after end date."
            : "Select both start and end dates for a custom date range.",
        );
        setLoading(false);
      }
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [ov, tr, dp, zn, ac, pp, inc] = await Promise.all([
        api.analyticsOverview(baseFilterParams),
        api.analyticsTrends(baseFilterParams),
        api.analyticsDepartments({
          range: baseFilterParams.range,
          start_date: baseFilterParams.start_date,
          end_date: baseFilterParams.end_date,
          department_id: baseFilterParams.department_id,
        }),
        api.analyticsSafetyZones({
          ...baseFilterParams,
          zone_type: zoneType || undefined,
          page: zonePage,
          page_size: PAGE_SIZE,
        }),
        api.analyticsActivities(baseFilterParams),
        api.analyticsPpe(baseFilterParams),
        api.analyticsIncidents({
          ...baseFilterParams,
          page: incPage,
          page_size: PAGE_SIZE,
        }),
      ]);
      setOverview(ov);
      setTrends(tr);
      setDeptData(dp);
      setZoneData(zn);
      setActData(ac);
      setPpeData(pp);
      setIncData(inc);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load analytics from backend.");
    } finally {
      setLoading(false);
    }
  }, [baseFilterParams, rangePreset, zoneType, zonePage, incPage]);

  useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics]);

  const handleDepartmentChange = (val: string) => {
    setDepartmentId(val);
    setCameraId("");
    setZonePage(1);
    setIncPage(1);
  };

  const [exportSection, setExportSection] = useState<
    "overview" | "departments" | "safety-zones" | "activities" | "ppe" | "incidents"
  >("overview");
  const [exportIsError, setExportIsError] = useState(false);

  const handleExport = async (format: "csv" | "xlsx" | "pdf") => {
    if (!baseFilterParams) {
      setExportIsError(true);
      setExportMessage("Please select a valid date range before exporting.");
      return;
    }
    setExporting(format);
    setExportMessage(null);
    setExportIsError(false);
    try {
      const { blob, filename } = await api.downloadAnalyticsExport(format, exportSection, {
        ...baseFilterParams,
        zone_type: zoneType || undefined,
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setExportIsError(false);
      setExportMessage(`Downloaded ${filename}`);
    } catch (err) {
      setExportIsError(true);
      setExportMessage(err instanceof Error ? err.message : "Export failed.");
    } finally {
      setExporting(null);
    }
  };

  const severityChartData = useMemo(() => {
    if (!overview) return [];
    const s = overview.incidents.by_severity;
    return [
      { label: "Warning", count: s.warning, fill: "#F5D96B" },
      { label: "Critical", count: s.critical, fill: "#e07a3f" },
      { label: "Emergency", count: s.emergency, fill: "#c93b3b" },
    ];
  }, [overview]);

  const statusChartData = useMemo(() => {
    if (!incData) return [];
    const st = incData.by_status;
    return [
      { label: "Open", count: st.open, fill: "#e07a3f" },
      { label: "Acknowledged", count: st.acknowledged, fill: "#F5D96B" },
      { label: "Investigating", count: st.investigating, fill: "#3b82f6" },
      { label: "Resolved", count: st.resolved, fill: "#209F9A" },
      { label: "Dismissed", count: st.dismissed, fill: "#94a3b8" },
    ];
  }, [incData]);

  const activityChartData = useMemo(() => {
    if (!actData) return [];
    return actData.supported_activities.map((a) => ({
      name: a.display_name,
      confirmed: a.confirmed_detections,
      suspected: a.suspected_detections,
    }));
  }, [actData]);

  const zoneChartData = useMemo(() => {
    if (!zoneData) return [];
    return zoneData.zones.map((z) => ({
      name: z.zone_name,
      entries: z.entry_events,
      exits: z.exit_events,
    }));
  }, [zoneData]);

  const totalZonePages = zoneData ? Math.max(1, Math.ceil(zoneData.incident_history.total / PAGE_SIZE)) : 1;
  const totalIncPages = incData ? Math.max(1, Math.ceil(incData.records.total / PAGE_SIZE)) : 1;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Reports & Analytics"
        description="Live database-backed safety analytics across incidents, detections, alerts, safety zones, unsafe activities, and PPE compliance."
        badgeText="SQLite Live Data"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => void loadAnalytics()}
              disabled={loading}
            >
              <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleExport("csv")}
              disabled={exporting !== null || !baseFilterParams}
            >
              <Download className="mr-1.5 h-3.5 w-3.5" />
              {exporting === "csv" ? "Exporting..." : "CSV"}
            </Button>
            <select
              aria-label="Export section"
              value={exportSection}
              onChange={(e) =>
                setExportSection(
                  e.target.value as "overview" | "departments" | "safety-zones" | "activities" | "ppe" | "incidents",
                )
              }
              className="h-9 rounded-lg border border-input bg-white px-2.5 text-xs text-[#202B46]"
            >
              <option value="overview">Export: Overview</option>
              <option value="departments">Export: Departments</option>
              <option value="safety-zones">Export: Safety Zones</option>
              <option value="activities">Export: Activities</option>
              <option value="ppe">Export: PPE</option>
              <option value="incidents">Export: Incidents</option>
            </select>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleExport("xlsx")}
              disabled={exporting !== null || !baseFilterParams}
            >
              <FileSpreadsheet className="mr-1.5 h-3.5 w-3.5" />
              {exporting === "xlsx" ? "Exporting..." : "Excel"}
            </Button>
            <Button
              size="sm"
              className="bg-[#209F9A] text-white hover:bg-[#198782]"
              onClick={() => void handleExport("pdf")}
              disabled={exporting !== null || !baseFilterParams}
            >
              <FileText className="mr-1.5 h-3.5 w-3.5" />
              {exporting === "pdf" ? "Exporting..." : "PDF Report"}
            </Button>
          </div>
        }
      />

      {exportMessage && (
        <div
          className={
            exportIsError
              ? "rounded-xl border border-red-200 bg-red-50 px-4 py-2 text-xs text-red-800"
              : "rounded-xl border border-[#209F9A]/25 bg-[#DDF6F8]/50 px-4 py-2 text-xs text-[#202B46]"
          }
        >
          {exportMessage}
        </div>
      )}

      {/* Filter Bar */}
      <Card>
        <CardContent className="p-4">
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label className="mb-1 block text-[11px] font-medium text-muted-foreground">
                Date Range
              </label>
              <div className="flex flex-wrap gap-1.5">
                {(
                  [
                    { id: "today", label: "Today" },
                    { id: "7d", label: "7 Days" },
                    { id: "30d", label: "30 Days" },
                    { id: "90d", label: "90 Days" },
                    { id: "custom", label: "Custom" },
                  ] as const
                ).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      setRangePreset(item.id);
                      setZonePage(1);
                      setIncPage(1);
                    }}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                      rangePreset === item.id
                        ? "bg-[#209F9A] text-white"
                        : "bg-[#F4F8F9] text-[#202B46] hover:bg-[#DDF6F8]"
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>

            {rangePreset === "custom" && (
              <>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-muted-foreground">
                    Start Date
                  </label>
                  <Input
                    type="date"
                    value={startDate}
                    onChange={(e) => {
                      setStartDate(e.target.value);
                      setZonePage(1);
                      setIncPage(1);
                    }}
                    className="h-8 w-[145px] text-xs"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-muted-foreground">
                    End Date
                  </label>
                  <Input
                    type="date"
                    value={endDate}
                    onChange={(e) => {
                      setEndDate(e.target.value);
                      setZonePage(1);
                      setIncPage(1);
                    }}
                    className="h-8 w-[145px] text-xs"
                  />
                </div>
              </>
            )}

            <div>
              <label className="mb-1 block text-[11px] font-medium text-muted-foreground">
                Department
              </label>
              <select
                value={departmentId}
                onChange={(e) => handleDepartmentChange(e.target.value)}
                className="h-8 rounded-md border border-input bg-white px-2.5 text-xs text-[#202B46]"
              >
                <option value="">All Departments</option>
                {departments.map((d) => (
                  <option key={d.id} value={String(d.id)}>
                    {d.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-muted-foreground">
                Camera
              </label>
              <select
                value={cameraId}
                onChange={(e) => {
                  setCameraId(e.target.value);
                  setZonePage(1);
                  setIncPage(1);
                }}
                className="h-8 rounded-md border border-input bg-white px-2.5 text-xs text-[#202B46]"
              >
                <option value="">All Cameras</option>
                {availableCameras.map((c) => (
                  <option key={c.id} value={String(c.id)}>
                    {c.code} — {c.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-muted-foreground">
                Zone Type
              </label>
              <select
                value={zoneType}
                onChange={(e) => {
                  setZoneType(e.target.value);
                  setZonePage(1);
                }}
                className="h-8 rounded-md border border-input bg-white px-2.5 text-xs text-[#202B46]"
              >
                <option value="">All Zone Types</option>
                <option value="restricted">Restricted</option>
                <option value="danger">Danger</option>
                <option value="warning">Warning</option>
              </select>
            </div>
          </div>
          {overview && (
            <p className="mt-2.5 text-[11px] text-muted-foreground">
              Showing persisted records from <strong>{overview.date_range.start_date}</strong> to{" "}
              <strong>{overview.date_range.end_date}</strong> (UTC). Detections, incidents, and alerts are counted separately.
            </p>
          )}
        </CardContent>
      </Card>

      {error && (
        <ErrorState
          title="Unable to Load Analytics"
          description={error}
          onRetry={() => void loadAnalytics()}
        />
      )}

      {loading && !overview && <DashboardLoadingState />}

      {overview && (
        <>
          {/* KPI Summary Strip — clearly distinguishing Incidents, Detections, and Alerts */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Card className="p-4">
              <div className="flex items-center justify-between">
                <p className="text-xs font-medium text-muted-foreground">Total Incidents</p>
                <ShieldAlert className="h-4 w-4 text-[#202B46]" />
              </div>
              <p className="mt-1 text-2xl font-bold text-[#202B46] tabular-nums">
                {overview.incidents.total}
              </p>
              <p className="text-[11px] text-muted-foreground">
                Open: {overview.incidents.open} · Resolved: {overview.incidents.resolved} (excl. {overview.incidents.dismissed} dismissed)
              </p>
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between">
                <p className="text-xs font-medium text-muted-foreground">Active Critical Incidents</p>
                <AlertTriangle className="h-4 w-4 text-[#d45d1f]" />
              </div>
              <p className="mt-1 text-2xl font-bold text-[#d45d1f] tabular-nums">
                {overview.incidents.critical_active}
              </p>
              <p className="text-[11px] text-muted-foreground">
                Critical/Emergency not resolved or dismissed
              </p>
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between">
                <p className="text-xs font-medium text-muted-foreground">Safety-Zone Violations</p>
                <ShieldCheck className="h-4 w-4 text-[#209F9A]" />
              </div>
              <p className="mt-1 text-2xl font-bold text-[#209F9A] tabular-nums">
                {overview.safety_zones.total_violations}
              </p>
              <p className="text-[11px] text-muted-foreground">
                R: {overview.safety_zones.restricted_entries} · D: {overview.safety_zones.danger_entries} · W: {overview.safety_zones.warning_entries}
              </p>
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between">
                <p className="text-xs font-medium text-muted-foreground">Active Online Cameras</p>
                <CameraIcon className="h-4 w-4 text-[#209F9A]" />
              </div>
              <p className="mt-1 text-2xl font-bold text-[#202B46] tabular-nums">
                {overview.cameras.active_online} / {overview.cameras.total}
              </p>
              <p className="text-[11px] text-muted-foreground">
                Offline: {overview.cameras.offline} · Maintenance: {overview.cameras.maintenance}
              </p>
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between">
                <p className="text-xs font-medium text-muted-foreground">AI Detections (Raw)</p>
                <ShieldCheck className="h-4 w-4 text-[#6b7891]" />
              </div>
              <p className="mt-1 text-2xl font-bold text-[#202B46] tabular-nums">
                {overview.detections.total_ai_detections}
              </p>
              <p className="text-[11px] text-muted-foreground">
                Separate from incidents &amp; alerts
              </p>
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between">
                <p className="text-xs font-medium text-muted-foreground">Activity Detections</p>
                <AlertTriangle className="h-4 w-4 text-[#d9a406]" />
              </div>
              <p className="mt-1 text-2xl font-bold text-[#202B46] tabular-nums">
                {overview.detections.total_activity_detections}
              </p>
              <p className="text-[11px] text-muted-foreground">
                Phone: {overview.activities.mobile_phone_usage_total} · Running: {overview.activities.running_total}
              </p>
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between">
                <p className="text-xs font-medium text-muted-foreground">Alerts (In-App)</p>
                <Bell className="h-4 w-4 text-[#209F9A]" />
              </div>
              <p className="mt-1 text-2xl font-bold text-[#202B46] tabular-nums">
                {overview.alerts.total}
              </p>
              <p className="text-[11px] text-muted-foreground">
                Unread: {overview.alerts.unread} · Unack: {overview.alerts.unacknowledged}
              </p>
            </Card>

            <Card className="p-4">
              <div className="flex items-center justify-between">
                <p className="text-xs font-medium text-muted-foreground">Avg Resolution Time</p>
                <Clock className="h-4 w-4 text-[#209F9A]" />
              </div>
              <p className="mt-1 text-2xl font-bold text-[#202B46] tabular-nums">
                {formatDuration(incData?.timing.avg_resolution_seconds)}
              </p>
              <p className="text-[11px] text-muted-foreground">
                Avg Ack: {formatDuration(incData?.timing.avg_acknowledgement_seconds)} · {incData?.timing.resolved_sample_count ?? 0} resolved
              </p>
            </Card>
          </div>

          {/* Trend & Severity Charts */}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Incident Trend Over Time</CardTitle>
                <CardDescription>Daily incidents by severity (from persisted safety_events)</CardDescription>
              </CardHeader>
              <CardContent className="pt-2">
                <div className="h-[260px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={trends?.series ?? []} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#edf3f5" vertical={false} />
                      <XAxis dataKey="date" tickFormatter={formatShortDate} tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={{ borderRadius: "12px", border: "1px solid #e6eff1", fontSize: "12px" }} />
                      <Legend wrapperStyle={{ fontSize: "11px" }} />
                      <Area type="monotone" dataKey="warning" name="Warning" stackId="1" stroke="#d9a406" fill="#fef7db" />
                      <Area type="monotone" dataKey="critical" name="Critical" stackId="1" stroke="#d45d1f" fill="#fff1e8" />
                      <Area type="monotone" dataKey="emergency" name="Emergency" stackId="1" stroke="#c93b3b" fill="#feecec" />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Severity Distribution</CardTitle>
                <CardDescription>Incidents grouped by severity level</CardDescription>
              </CardHeader>
              <CardContent className="pt-2">
                <div className="h-[260px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={severityChartData} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#edf3f5" vertical={false} />
                      <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={{ borderRadius: "12px", border: "1px solid #e6eff1", fontSize: "12px" }} />
                      <Bar dataKey="count" name="Incidents" radius={[8, 8, 2, 2]} maxBarSize={48}>
                        {severityChartData.map((entry) => (
                          <Cell key={entry.label} fill={entry.fill} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Department Comparison & Incident Status */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Department Safety Comparison</CardTitle>
                <CardDescription>Incidents, zone violations, and unsafe activity detections</CardDescription>
              </CardHeader>
              <CardContent className="pt-2">
                {deptData && deptData.items.length > 0 ? (
                  <div className="h-[250px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={deptData.items} margin={{ top: 8, right: 10, left: -20, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#edf3f5" vertical={false} />
                        <XAxis dataKey="department_name" tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                        <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                        <Tooltip contentStyle={{ borderRadius: "12px", border: "1px solid #e6eff1", fontSize: "12px" }} />
                        <Legend wrapperStyle={{ fontSize: "11px" }} />
                        <Bar dataKey="total_incidents" name="Incidents" fill="#202B46" radius={[6, 6, 0, 0]} maxBarSize={24} />
                        <Bar dataKey="safety_zone_violations" name="Zone Violations" fill="#209F9A" radius={[6, 6, 0, 0]} maxBarSize={24} />
                        <Bar dataKey="unsafe_activity_detections" name="Activity Detections" fill="#F5D96B" radius={[6, 6, 0, 0]} maxBarSize={24} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <p className="py-12 text-center text-xs text-muted-foreground">No department records match the current filters.</p>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Incident Status Breakdown</CardTitle>
                <CardDescription>Dismissed incidents are excluded from resolved totals</CardDescription>
              </CardHeader>
              <CardContent className="pt-2">
                <div className="h-[250px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={statusChartData} margin={{ top: 8, right: 10, left: -20, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#edf3f5" vertical={false} />
                      <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={{ borderRadius: "12px", border: "1px solid #e6eff1", fontSize: "12px" }} />
                      <Bar dataKey="count" name="Incidents" radius={[8, 8, 2, 2]} maxBarSize={38}>
                        {statusChartData.map((entry) => (
                          <Cell key={entry.label} fill={entry.fill} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Safety Zones & Unsafe Activities */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Safety-Zone Entries &amp; Exits</CardTitle>
                <CardDescription>
                  {zoneData ? `${zoneData.summary.total_zones} zones · ${zoneData.summary.total_entries} entries · ${zoneData.summary.total_exits} exits` : "Polygon zone analytics"}
                </CardDescription>
              </CardHeader>
              <CardContent className="pt-2">
                {zoneChartData.length > 0 ? (
                  <div className="h-[240px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={zoneChartData} margin={{ top: 8, right: 10, left: -20, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#edf3f5" vertical={false} />
                        <XAxis dataKey="name" tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                        <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                        <Tooltip contentStyle={{ borderRadius: "12px", border: "1px solid #e6eff1", fontSize: "12px" }} />
                        <Legend wrapperStyle={{ fontSize: "11px" }} />
                        <Bar dataKey="entries" name="Entries (Violations)" fill="#209F9A" radius={[6, 6, 0, 0]} maxBarSize={28} />
                        <Bar dataKey="exits" name="Exits" fill="#94a3b8" radius={[6, 6, 0, 0]} maxBarSize={28} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <p className="py-12 text-center text-xs text-muted-foreground">
                    No configured safety zones match the selected filters.
                  </p>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Unsafe Activity Detections</CardTitle>
                <CardDescription>Supported activities only (confirmed vs suspected)</CardDescription>
              </CardHeader>
              <CardContent className="pt-2">
                <div className="h-[200px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={activityChartData} margin={{ top: 8, right: 10, left: -20, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#edf3f5" vertical={false} />
                      <XAxis dataKey="name" tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={{ borderRadius: "12px", border: "1px solid #e6eff1", fontSize: "12px" }} />
                      <Legend wrapperStyle={{ fontSize: "11px" }} />
                      <Bar dataKey="confirmed" name="Confirmed" fill="#209F9A" radius={[6, 6, 0, 0]} maxBarSize={36} />
                      <Bar dataKey="suspected" name="Suspected" fill="#F5D96B" radius={[6, 6, 0, 0]} maxBarSize={36} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                {actData && actData.unavailable_activities.length > 0 && (
                  <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50/70 p-2.5 text-[11px] text-[#202B46]">
                    <span className="font-semibold">Unavailable activities (not counted): </span>
                    {actData.unavailable_activities.map((u) => u.display_name).join(", ")}.
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* PPE Compliance Section (honest state when pending / unavailable / no data) */}
          <Card>
            <CardHeader className="pb-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base">PPE Compliance Analytics</CardTitle>
                  <CardDescription>Computed exclusively from persisted custom PPE model evaluations</CardDescription>
                </div>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                    ppeData?.has_data
                      ? "bg-[#DDF6F8] text-[#209F9A]"
                      : "bg-amber-100 text-amber-800"
                  }`}
                >
                  Model: {ppeData?.model_status ?? "unknown"}
                </span>
              </div>
            </CardHeader>
            <CardContent>
              {!ppeData?.has_data ? (
                <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-4 text-xs text-[#202B46]">
                  <p className="font-semibold">No Verified PPE Compliance Data Available</p>
                  <p className="mt-1 text-muted-foreground">
                    {ppeData?.message ??
                      "PPE model is pending or unavailable. Compliance percentages are intentionally hidden rather than fabricated."}
                  </p>
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="grid gap-3 sm:grid-cols-4">
                    <div className="rounded-xl bg-[#F4F8F9] p-3">
                      <p className="text-[11px] text-muted-foreground">Overall Compliance</p>
                      <p className="text-xl font-bold text-[#209F9A] tabular-nums">
                        {ppeData.overall_compliance_pct !== null ? `${ppeData.overall_compliance_pct}%` : "N/A"}
                      </p>
                    </div>
                    <div className="rounded-xl bg-[#F4F8F9] p-3">
                      <p className="text-[11px] text-muted-foreground">Helmet Compliance</p>
                      <p className="text-xl font-bold text-[#202B46] tabular-nums">
                        {ppeData.helmet_compliance_pct !== null ? `${ppeData.helmet_compliance_pct}%` : "N/A"}
                      </p>
                    </div>
                    <div className="rounded-xl bg-[#F4F8F9] p-3">
                      <p className="text-[11px] text-muted-foreground">Safety Vest Compliance</p>
                      <p className="text-xl font-bold text-[#202B46] tabular-nums">
                        {ppeData.safety_vest_compliance_pct !== null ? `${ppeData.safety_vest_compliance_pct}%` : "N/A"}
                      </p>
                    </div>
                    <div className="rounded-xl bg-[#F4F8F9] p-3">
                      <p className="text-[11px] text-muted-foreground">Total Evaluations</p>
                      <p className="text-xl font-bold text-[#202B46] tabular-nums">
                        {ppeData.total_evaluations}
                      </p>
                    </div>
                  </div>
                  {ppeData.by_department.length > 0 && (
                    <div className="h-[220px] w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={ppeData.by_department} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#edf3f5" vertical={false} />
                          <XAxis dataKey="department_name" tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                          <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#6b7891" }} axisLine={false} tickLine={false} />
                          <Tooltip contentStyle={{ borderRadius: "12px", border: "1px solid #e6eff1", fontSize: "12px" }} />
                          <Legend wrapperStyle={{ fontSize: "11px" }} />
                          <Bar dataKey="overall_compliance_pct" name="Overall %" fill="#209F9A" radius={[6, 6, 0, 0]} maxBarSize={28} />
                          <Bar dataKey="helmet_compliance_pct" name="Helmet %" fill="#202B46" radius={[6, 6, 0, 0]} maxBarSize={28} />
                          <Bar dataKey="safety_vest_compliance_pct" name="Vest %" fill="#F5D96B" radius={[6, 6, 0, 0]} maxBarSize={28} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Department Breakdown Table */}
          <Card className="overflow-hidden">
            <CardHeader className="border-b border-[#edf3f5] pb-3">
              <CardTitle className="text-base">Department Performance Summary</CardTitle>
              <CardDescription>Aggregated directly via SQLAlchemy queries</CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Department</TableHead>
                    <TableHead className="text-right">Cameras (Online)</TableHead>
                    <TableHead className="text-right">Incidents</TableHead>
                    <TableHead className="text-right">Open</TableHead>
                    <TableHead className="text-right">Resolved</TableHead>
                    <TableHead className="text-right">Critical</TableHead>
                    <TableHead className="text-right">Zone Viol.</TableHead>
                    <TableHead className="text-right">Activity Det.</TableHead>
                    <TableHead className="text-right">PPE %</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {deptData && deptData.items.length > 0 ? (
                    deptData.items.map((d) => (
                      <TableRow key={d.department_id}>
                        <TableCell className="font-semibold text-[#202B46]">
                          {d.department_name}
                          <span className="ml-1.5 text-[10px] font-normal text-muted-foreground">
                            {d.department_code}
                          </span>
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {d.camera_count} ({d.online_cameras})
                        </TableCell>
                        <TableCell className="text-right font-semibold tabular-nums">{d.total_incidents}</TableCell>
                        <TableCell className="text-right tabular-nums">{d.open_incidents}</TableCell>
                        <TableCell className="text-right tabular-nums text-[#209F9A]">{d.resolved_incidents}</TableCell>
                        <TableCell className="text-right tabular-nums text-[#d45d1f]">{d.critical_incidents}</TableCell>
                        <TableCell className="text-right tabular-nums">{d.safety_zone_violations}</TableCell>
                        <TableCell className="text-right tabular-nums">{d.unsafe_activity_detections}</TableCell>
                        <TableCell className="text-right tabular-nums">
                          {d.ppe_compliance_pct !== null ? `${d.ppe_compliance_pct}%` : "N/A"}
                        </TableCell>
                      </TableRow>
                    ))
                  ) : (
                    <TableRow>
                      <TableCell colSpan={9} className="py-8 text-center text-xs text-muted-foreground">
                        No department data found for the selected filters.
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          {/* Safety Zone Incident History (Paginated) */}
          <Card className="overflow-hidden">
            <CardHeader className="border-b border-[#edf3f5] pb-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base">Safety-Zone Incident History</CardTitle>
                  <CardDescription>
                    {zoneData ? `${zoneData.incident_history.total} persisted zone events` : "Zone history"}
                  </CardDescription>
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={zonePage <= 1}
                    onClick={() => setZonePage((p) => Math.max(1, p - 1))}
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                  </Button>
                  <span className="text-xs text-muted-foreground tabular-nums">
                    {zonePage} / {totalZonePages}
                  </span>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={zonePage >= totalZonePages}
                    onClick={() => setZonePage((p) => p + 1)}
                  >
                    <ChevronRight className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            </CardHeader>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Code</TableHead>
                    <TableHead>Zone</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Department / Camera</TableHead>
                    <TableHead>Track ID</TableHead>
                    <TableHead>Severity</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Timestamp</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {zoneData && zoneData.incident_history.items.length > 0 ? (
                    zoneData.incident_history.items.map((h) => (
                      <TableRow key={h.id}>
                        <TableCell className="font-mono text-xs font-semibold text-[#202B46]">{h.code}</TableCell>
                        <TableCell className="text-xs">{h.zone_name || "—"}</TableCell>
                        <TableCell className="text-xs capitalize">{h.zone_type || "—"}</TableCell>
                        <TableCell className="text-xs">
                          {h.department_name}
                          {h.camera_code ? ` · ${h.camera_code}` : ""}
                        </TableCell>
                        <TableCell className="text-xs tabular-nums">{h.track_id !== null ? `#${h.track_id}` : "—"}</TableCell>
                        <TableCell>
                          <SafetyStatusBadge status={h.severity as SafetyStatus} />
                        </TableCell>
                        <TableCell>
                          <IncidentStatusBadge status={h.status as IncidentStatus} />
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">{formatDateTime(h.created_at)}</TableCell>
                      </TableRow>
                    ))
                  ) : (
                    <TableRow>
                      <TableCell colSpan={8} className="py-8 text-center text-xs text-muted-foreground">
                        No safety-zone events recorded in this date range.
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>

          {/* Incident Records & Response Timing (Paginated) */}
          <Card className="overflow-hidden">
            <CardHeader className="border-b border-[#edf3f5] pb-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-base">Incident Records &amp; Resolution Timing</CardTitle>
                  <CardDescription>
                    {incData ? `${incData.records.total} incidents in selected range` : "Incident records"}
                  </CardDescription>
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={incPage <= 1}
                    onClick={() => setIncPage((p) => Math.max(1, p - 1))}
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                  </Button>
                  <span className="text-xs text-muted-foreground tabular-nums">
                    {incPage} / {totalIncPages}
                  </span>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={incPage >= totalIncPages}
                    onClick={() => setIncPage((p) => p + 1)}
                  >
                    <ChevronRight className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            </CardHeader>
            <CardContent className="p-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Code</TableHead>
                    <TableHead>Category / Violation</TableHead>
                    <TableHead>Department / Camera</TableHead>
                    <TableHead>Severity</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Ack Time</TableHead>
                    <TableHead className="text-right">Res Time</TableHead>
                    <TableHead>Created</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {incData && incData.records.items.length > 0 ? (
                    incData.records.items.map((r) => (
                      <TableRow key={r.id}>
                        <TableCell className="font-mono text-xs font-semibold text-[#202B46]">{r.code}</TableCell>
                        <TableCell className="text-xs">
                          <span className="font-medium text-[#202B46]">{r.category}</span>
                          <span className="block text-[10px] text-muted-foreground">{r.violation_type}</span>
                        </TableCell>
                        <TableCell className="text-xs">
                          {r.department_name}
                          {r.camera_code ? ` · ${r.camera_code}` : ""}
                        </TableCell>
                        <TableCell>
                          <SafetyStatusBadge status={r.severity as SafetyStatus} />
                        </TableCell>
                        <TableCell>
                          <IncidentStatusBadge status={r.status as IncidentStatus} />
                        </TableCell>
                        <TableCell className="text-right text-xs tabular-nums">
                          {formatDuration(r.acknowledgement_time_seconds)}
                        </TableCell>
                        <TableCell className="text-right text-xs tabular-nums">
                          {formatDuration(r.resolution_time_seconds)}
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">{formatDateTime(r.created_at)}</TableCell>
                      </TableRow>
                    ))
                  ) : (
                    <TableRow>
                      <TableCell colSpan={8} className="py-8 text-center text-xs text-muted-foreground">
                        No incidents recorded in this date range.
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
