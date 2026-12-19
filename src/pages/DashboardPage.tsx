import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  Building2,
  Camera,
  CheckCheck,
  Download,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Users,
  Video,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { MetricCard } from "@/components/shared/MetricCard";
import { PageHeader } from "@/components/shared/PageHeader";
import {
  DashboardLoadingState,
  EmptyState,
  ErrorState,
} from "@/components/shared/StateFeedback";
import {
  IncidentStatusBadge,
  SafetyStatusBadge,
  VerificationBadge,
} from "@/components/shared/StatusBadge";
import { useSafetyData } from "@/context/SafetyDataContext";
import { api, type ApiAnalyticsTrendPoint } from "@/services/api";
import { cn, formatShortTime } from "@/lib/utils";
import type { SafetyStatus } from "@/types/safety";

type StatusFilter = "all" | Exclude<SafetyStatus, "safe">;

export function DashboardPage() {
  const {
    departments,
    cameras,
    workers,
    incidents,
    alerts,
    dashboardStats,
    isLoading,
    isBackendConnected,
    apiError,
    acknowledgeAlert,
    updateIncidentStatus,
    refreshAll,
  } = useSafetyData();

  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [refreshing, setRefreshing] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [trendPoints, setTrendPoints] = useState<ApiAnalyticsTrendPoint[]>([]);
  const [trendError, setTrendError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .analyticsTrends({ range: "30d" })
      .then((res) => {
        if (!active) return;
        setTrendPoints(res.series ?? []);
        setTrendError(null);
      })
      .catch((err) => {
        if (!active) return;
        setTrendPoints([]);
        setTrendError(err instanceof Error ? err.message : "Trend analytics unavailable.");
      });
    return () => {
      active = false;
    };
  }, [incidents.length]);

  const unreadAlertsCount = useMemo(() => alerts.filter((a) => !a.isRead).length, [alerts]);
  const unackAlertsCount = useMemo(() => alerts.filter((a) => !a.acknowledged).length, [alerts]);

  const onlineCameras = useMemo(
    () => cameras.filter((c) => c.status === "online").length,
    [cameras],
  );

  const activeIncidents = useMemo(
    () => incidents.filter((i) => i.status !== "resolved" && i.status !== "dismissed"),
    [incidents],
  );

  const avgSafetyScore = useMemo(() => {
    if (dashboardStats) return dashboardStats.safety_score;
    if (departments.length === 0) return 100;
    const total = departments.reduce((sum, d) => sum + d.safetyScore, 0);
    return Math.round(total / departments.length);
  }, [dashboardStats, departments]);

  const statusCounts = useMemo(
    () =>
      dashboardStats?.status_counts
        ? {
            safe: dashboardStats.status_counts.safe ?? 0,
            warning: dashboardStats.status_counts.warning ?? 0,
            critical: dashboardStats.status_counts.critical ?? 0,
            emergency: dashboardStats.status_counts.emergency ?? 0,
          }
        : {
            safe: workers.filter((w) => w.currentStatus === "safe").length,
            warning: activeIncidents.filter((i) => i.severity === "warning").length,
            critical: activeIncidents.filter((i) => i.severity === "critical").length,
            emergency: activeIncidents.filter((i) => i.severity === "emergency").length,
          },
    [dashboardStats, workers, activeIncidents],
  );

  const realTrendSeries = useMemo(
    () =>
      trendPoints.map((pt, idx) => ({
        date: pt.date,
        score: pt.incidents,
        isToday: idx === trendPoints.length - 1,
      })),
    [trendPoints],
  );

  const violationsByDepartment = useMemo(() => {
    const counts = departments.map((dept) => ({
      name: dept.name,
      violations: incidents.filter((i) => i.departmentId === dept.id).length,
      score: dept.safetyScore,
    }));
    const maxVal = Math.max(...counts.map((c) => c.violations), 0);
    return counts.map((c) => ({ ...c, isHighest: maxVal > 0 && c.violations === maxVal }));
  }, [departments, incidents]);

  const deptCameraStatus = useMemo(
    () =>
      departments.map((dept) => {
        const deptCams = cameras.filter((c) => c.departmentId === dept.id);
        return {
          id: dept.id,
          name: dept.name,
          total: deptCams.length,
          online: deptCams.filter((c) => c.status === "online").length,
          standby: deptCams.filter((c) => c.status === "maintenance").length,
          offline: deptCams.filter((c) => c.status === "offline").length,
          status: dept.safetyStatus,
          score: dept.safetyScore,
        };
      }),
    [departments, cameras],
  );

  const displayedIncidents = useMemo(() => {
    if (statusFilter === "all") return incidents.slice(0, 5);
    return incidents.filter((i) => i.severity === statusFilter).slice(0, 5);
  }, [incidents, statusFilter]);

  const handleRefresh = async () => {
    setActionError(null);
    setRefreshing(true);
    await refreshAll();
    setRefreshing(false);
  };

  const handleResolveIncident = async (id: string) => {
    setActionError(null);
    try {
      await updateIncidentStatus(id, "resolved");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to resolve incident.");
    }
  };

  const handleAcknowledgeAlert = async (id: string) => {
    setActionError(null);
    try {
      await acknowledgeAlert(id);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to acknowledge alert.");
    }
  };

  const effectiveView = isLoading && !refreshing && departments.length === 0
    ? "loading"
    : !isBackendConnected && apiError && departments.length === 0
      ? "error"
      : departments.length === 0 && cameras.length === 0 && workers.length === 0
        ? "empty"
        : "ready";

  return (
    <div className="space-y-5">
      <PageHeader
        title="Safety Dashboard"
        description="Live overview of workers, departments, camera hierarchy, and safety compliance from the backend database."
        badgeText={isBackendConnected ? "Live Database" : "Disconnected"}
        actions={
          <>
            <Button variant="outline" size="sm" onClick={handleRefresh} disabled={refreshing}>
              <RefreshCw className={cn("h-3.5 w-3.5", refreshing && "animate-spin")} />
              Refresh
            </Button>
            <Button asChild size="sm">
              <Link to="/reports">
                <Download className="h-3.5 w-3.5" />
                View Reports
              </Link>
            </Button>
          </>
        }
      />

      {actionError && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-800">
          {actionError}
        </div>
      )}

      {effectiveView === "loading" && <DashboardLoadingState />}

      {effectiveView === "empty" && (
        <EmptyState
          title="No safety records available"
          description="No departments, cameras, or workers were returned by the backend database."
          actionLabel="Refresh"
          onAction={() => void handleRefresh()}
        />
      )}

      {effectiveView === "error" && (
        <ErrorState
          title="Unable to load safety overview"
          description={apiError ?? "Failed to connect to the FastAPI backend."}
          onRetry={() => void handleRefresh()}
        />
      )}

      {effectiveView === "ready" && (
        <>
          {/* 6 Top KPI Cards */}
          <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            <MetricCard
              title="Total Workers"
              value={dashboardStats?.total_workers ?? workers.length}
              subtitle="Registered roster"
              icon={Users}
              iconBgClass="bg-[#DDF6F8]"
              iconColorClass="text-[#209F9A]"
            />
            <MetricCard
              title="Total Departments"
              value={departments.length}
              subtitle="Active plant units"
              icon={Building2}
              iconBgClass="bg-[#DDF6F8]"
              iconColorClass="text-[#18827E]"
            />
            <MetricCard
              title="Total Cameras"
              value={cameras.length}
              subtitle="Grouped by zone"
              icon={Camera}
              iconBgClass="bg-[#F4F8F9]"
              iconColorClass="text-[#202B46]"
            />
            <MetricCard
              title="Online Cameras"
              value={onlineCameras}
              subtitle={`${cameras.length - onlineCameras} maint / offline`}
              icon={Video}
              iconBgClass="bg-safety-safe-bg"
              iconColorClass="text-safety-safe"
            />
            <MetricCard
              title="Safety Score"
              value={`${avgSafetyScore}%`}
              subtitle="Avg across depts"
              icon={ShieldCheck}
              iconBgClass="bg-[#fef7db]"
              iconColorClass="text-[#8a6105]"
            />
            <MetricCard
              title="Active Incidents"
              value={dashboardStats?.active_incidents ?? activeIncidents.length}
              subtitle={`${dashboardStats?.resolved_incidents ?? incidents.filter((i) => i.status === "resolved").length} resolved · ${dashboardStats?.dismissed_incidents ?? incidents.filter((i) => i.status === "dismissed").length} dismissed`}
              icon={AlertTriangle}
              iconBgClass="bg-safety-emergency-bg"
              iconColorClass="text-safety-emergency"
            />
          </section>

          {/* 4 Safety Status Summary Cards */}
          <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <button
              type="button"
              onClick={() => setStatusFilter("all")}
              className="text-left cursor-pointer rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#209F9A]"
            >
              <Card
                className={cn(
                  "p-4 flex items-center justify-between transition-colors",
                  statusFilter === "all" && "ring-2 ring-[#178f6d]/25",
                )}
              >
                <div>
                  <p className="text-xs font-medium text-muted-foreground">Safe</p>
                  <p className="mt-1 text-2xl font-bold text-safety-safe tabular-nums">
                    {statusCounts.safe}
                  </p>
                  <p className="text-[11px] text-muted-foreground">Workers compliant</p>
                </div>
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-safety-safe-bg text-safety-safe">
                  <ShieldCheck className="h-5 w-5" />
                </div>
              </Card>
            </button>

            <button
              type="button"
              onClick={() =>
                setStatusFilter((prev) => (prev === "warning" ? "all" : "warning"))
              }
              className="text-left cursor-pointer rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#209F9A]"
            >
              <Card
                className={cn(
                  "p-4 flex items-center justify-between transition-colors",
                  statusFilter === "warning" && "ring-2 ring-[#F5D96B]",
                )}
              >
                <div>
                  <p className="text-xs font-medium text-muted-foreground">Warning</p>
                  <p className="mt-1 text-2xl font-bold text-safety-warning tabular-nums">
                    {statusCounts.warning}
                  </p>
                  <p className="text-[11px] text-muted-foreground">Click to filter</p>
                </div>
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-safety-warning-bg text-safety-warning">
                  <AlertTriangle className="h-5 w-5" />
                </div>
              </Card>
            </button>

            <button
              type="button"
              onClick={() =>
                setStatusFilter((prev) => (prev === "critical" ? "all" : "critical"))
              }
              className="text-left cursor-pointer rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#209F9A]"
            >
              <Card
                className={cn(
                  "p-4 flex items-center justify-between transition-colors",
                  statusFilter === "critical" && "ring-2 ring-safety-critical/40",
                )}
              >
                <div>
                  <p className="text-xs font-medium text-muted-foreground">Critical</p>
                  <p className="mt-1 text-2xl font-bold text-safety-critical tabular-nums">
                    {statusCounts.critical}
                  </p>
                  <p className="text-[11px] text-muted-foreground">Click to filter</p>
                </div>
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-safety-critical-bg text-safety-critical">
                  <ShieldAlert className="h-5 w-5" />
                </div>
              </Card>
            </button>

            <button
              type="button"
              onClick={() =>
                setStatusFilter((prev) => (prev === "emergency" ? "all" : "emergency"))
              }
              className="text-left cursor-pointer rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#209F9A]"
            >
              <Card
                className={cn(
                  "p-4 flex items-center justify-between transition-colors",
                  statusFilter === "emergency" && "ring-2 ring-safety-emergency/40",
                )}
              >
                <div>
                  <p className="text-xs font-medium text-muted-foreground">Emergency</p>
                  <p className="mt-1 text-2xl font-bold text-safety-emergency tabular-nums">
                    {statusCounts.emergency}
                  </p>
                  <p className="text-[11px] text-muted-foreground">Click to filter</p>
                </div>
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-safety-emergency-bg text-safety-emergency">
                  <AlertOctagon className="h-5 w-5" />
                </div>
              </Card>
            </button>
          </section>

          {/* Charts Row (Reference-inspired Cyan Bars + Yellow Highlight) */}
          <section className="grid gap-4 lg:grid-cols-12">
            <Card className="lg:col-span-7">
              <CardHeader className="flex flex-row items-start justify-between pb-2">
                <div>
                  <CardTitle className="text-base">Incident Trend (30 Days)</CardTitle>
                  <CardDescription>
                    Real daily incident counts from backend analytics
                  </CardDescription>
                </div>
                <div className="flex items-center gap-3 text-[11px] text-muted-foreground">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-full bg-[#209F9A]" />
                    Incidents
                  </span>
                </div>
              </CardHeader>
              <CardContent className="pt-2">
                {trendError ? (
                  <div className="flex h-[250px] items-center justify-center text-xs text-muted-foreground">
                    Trend analytics unavailable: {trendError}
                  </div>
                ) : realTrendSeries.length === 0 ? (
                  <div className="flex h-[250px] items-center justify-center text-xs text-muted-foreground">
                    No trend data recorded for the selected period.
                  </div>
                ) : (
                <div className="h-[250px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart
                      data={realTrendSeries}
                      margin={{ top: 10, right: 12, left: -18, bottom: 0 }}
                    >
                      <defs>
                        <linearGradient id="tealScoreGrad" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#209F9A" stopOpacity={0.28} />
                          <stop offset="95%" stopColor="#DDF6F8" stopOpacity={0.05} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#edf3f5" vertical={false} />
                      <XAxis
                        dataKey="date"
                        tick={{ fontSize: 11, fill: "#6b7891" }}
                        axisLine={false}
                        tickLine={false}
                      />
                      <YAxis
                        allowDecimals={false}
                        tick={{ fontSize: 11, fill: "#6b7891" }}
                        axisLine={false}
                        tickLine={false}
                      />
                      <Tooltip
                        contentStyle={{
                          borderRadius: "14px",
                          border: "1px solid #e6eff1",
                          fontSize: "12px",
                          boxShadow: "0 10px 25px rgba(32,43,70,0.08)",
                        }}
                        formatter={(value: number) => [value, "Incidents"]}
                      />
                      <Area
                        type="monotone"
                        dataKey="safetyScore"
                        stroke="#209F9A"
                        strokeWidth={2.5}
                        fill="url(#tealScoreGrad)"
                        dot={(dotProps) => {
                          const { cx, cy, payload } = dotProps;
                          if (!payload?.isToday || cx == null || cy == null) return <g key={payload?.date} />;
                          return (
                            <circle
                              key="today-dot"
                              cx={cx}
                              cy={cy}
                              r={6}
                              fill="#F5D96B"
                              stroke="#202B46"
                              strokeWidth={2}
                            />
                          );
                        }}
                        activeDot={{ r: 5, fill: "#209F9A", stroke: "#ffffff", strokeWidth: 2 }}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
                )}
              </CardContent>
            </Card>

            <Card className="lg:col-span-5">
              <CardHeader className="flex flex-row items-start justify-between pb-2">
                <div>
                  <CardTitle className="text-base">Violations by Department</CardTitle>
                  <CardDescription>
                    Highest count highlighted in yellow
                  </CardDescription>
                </div>
                <Badge variant="yellow">Focus Dept</Badge>
              </CardHeader>
              <CardContent className="pt-2">
                <div className="h-[250px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={violationsByDepartment}
                      margin={{ top: 10, right: 8, left: -24, bottom: 0 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#edf3f5" vertical={false} />
                      <XAxis
                        dataKey="name"
                        tick={{ fontSize: 11, fill: "#6b7891" }}
                        axisLine={false}
                        tickLine={false}
                      />
                      <YAxis
                        allowDecimals={false}
                        tick={{ fontSize: 11, fill: "#6b7891" }}
                        axisLine={false}
                        tickLine={false}
                      />
                      <Tooltip
                        cursor={{ fill: "#F4F8F9", radius: 8 }}
                        contentStyle={{
                          borderRadius: "14px",
                          border: "1px solid #e6eff1",
                          fontSize: "12px",
                          boxShadow: "0 10px 25px rgba(32,43,70,0.08)",
                        }}
                        formatter={(value: number) => [value, "Sample Incidents"]}
                      />
                      <Bar dataKey="violations" radius={[10, 10, 4, 4]} maxBarSize={38}>
                        {violationsByDepartment.map((entry) => (
                          <Cell
                            key={entry.name}
                            fill={entry.isHighest ? "#F5D96B" : "#C5EFF3"}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </CardContent>
            </Card>
          </section>

          {/* Department-wise Camera Status + Reference Highlight Card */}
          <section className="grid gap-4 lg:grid-cols-12">
            <Card className="lg:col-span-8">
              <CardHeader className="flex flex-row items-center justify-between pb-3 border-b border-[#edf3f5]">
                <div>
                  <CardTitle className="text-base">Department-Wise Camera Status</CardTitle>
                  <CardDescription>
                    Grouped monitoring readiness (placeholder slots)
                  </CardDescription>
                </div>
                <Button asChild variant="ghost" size="sm" className="text-[#209F9A]">
                  <Link to="/live-monitoring">
                    Open Monitoring
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </Button>
              </CardHeader>
              <CardContent className="p-0">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Department</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Cameras</TableHead>
                      <TableHead className="hidden sm:table-cell">Online / Maint. / Offline</TableHead>
                      <TableHead className="text-right">Score</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {deptCameraStatus.map((dept) => (
                      <TableRow key={dept.id}>
                        <TableCell className="font-semibold text-[#202B46]">{dept.name}</TableCell>
                        <TableCell>
                          <SafetyStatusBadge status={dept.status} />
                        </TableCell>
                        <TableCell className="tabular-nums text-xs">{dept.total}</TableCell>
                        <TableCell className="hidden sm:table-cell">
                          <div className="flex items-center gap-1.5 text-[11px] tabular-nums">
                            <span className="rounded-full bg-[#DDF6F8] px-2 py-0.5 font-medium text-[#18827E]">
                              {dept.online} online
                            </span>
                            {dept.standby > 0 && (
                              <span className="rounded-full bg-[#fef7db] px-2 py-0.5 font-medium text-[#8a6105]">
                                {dept.standby} maint.
                              </span>
                            )}
                            {dept.offline > 0 && (
                              <span className="rounded-full bg-[#feecec] px-2 py-0.5 font-medium text-[#c93b3b]">
                                {dept.offline} offline
                              </span>
                            )}
                          </div>
                        </TableCell>
                        <TableCell className="text-right font-semibold tabular-nums">
                          {dept.score}%
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>

            {/* Reference-inspired Light Cyan Promo / Quick Action Card */}
            <div className="lg:col-span-4 rounded-2xl bg-[#DDF6F8] p-6 flex flex-col justify-between app-card-shadow">
              <div className="space-y-3">
                <span className="inline-flex items-center rounded-full bg-white/80 px-3 py-1 text-[11px] font-semibold text-[#18827E]">
                  Quick Walkthrough
                </span>
                <h2 className="text-xl font-bold text-[#202B46] leading-snug">
                  Organize cameras by department &amp; zone
                </h2>
                <p className="text-xs leading-relaxed text-[#202B46]/80">
                  Browse expandable department trees (Production, Welding, Assembly, Warehouse,
                  Maintenance) with zone-grouped camera placeholders and Start/Stop UI controls.
                </p>
              </div>
              <div className="mt-6 flex flex-wrap gap-2">
                <Button asChild variant="yellow" size="sm">
                  <Link to="/live-monitoring">Explore Cameras</Link>
                </Button>
                <Button asChild variant="outline" size="sm" className="bg-white/90 border-0">
                  <Link to="/departments">Manage Depts</Link>
                </Button>
              </div>
            </div>
          </section>

          {/* Recent Incidents + Recent Alerts */}
          <section className="grid gap-4 lg:grid-cols-12">
            <Card className="lg:col-span-8">
              <CardHeader className="flex flex-row items-center justify-between border-b border-[#edf3f5] pb-3">
                <div>
                  <CardTitle className="text-base">Recent Safety Incidents</CardTitle>
                  <CardDescription>
                    {statusFilter === "all"
                      ? "Showing latest sample events"
                      : `Filtered by ${statusFilter} severity`}
                  </CardDescription>
                </div>
                <div className="flex items-center gap-2">
                  {statusFilter !== "all" && (
                    <Button variant="secondary" size="sm" onClick={() => setStatusFilter("all")}>
                      Clear filter
                    </Button>
                  )}
                  <Button asChild variant="ghost" size="sm" className="text-[#209F9A]">
                    <Link to="/incidents">
                      Show all
                      <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="p-0">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Incident</TableHead>
                      <TableHead>Department</TableHead>
                      <TableHead>Severity</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead className="text-right">Action</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {displayedIncidents.map((inc) => (
                      <TableRow key={inc.id}>
                        <TableCell className="min-w-[200px]">
                          <p className="font-medium text-[#202B46] line-clamp-1">{inc.title}</p>
                          <p className="text-[11px] text-muted-foreground">
                            {inc.workerName} · {inc.cameraCode} · {formatShortTime(inc.timestamp)}
                          </p>
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                          {inc.departmentName}
                        </TableCell>
                        <TableCell>
                          <SafetyStatusBadge status={inc.severity} />
                        </TableCell>
                        <TableCell>
                          <IncidentStatusBadge status={inc.status} />
                        </TableCell>
                        <TableCell className="text-right">
                          {inc.status !== "resolved" && inc.status !== "dismissed" ? (
                            <Button
                              variant="cyan"
                              size="sm"
                              className="h-7 px-2.5 text-[11px]"
                              onClick={() => void handleResolveIncident(inc.id)}
                            >
                              Resolve
                            </Button>
                          ) : (
                            <span className="text-[11px] text-safety-safe font-medium capitalize">
                              {inc.status}
                            </span>
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>

            <Card className="lg:col-span-4 flex flex-col">
              <CardHeader className="border-b border-[#edf3f5] pb-3">
                <CardTitle className="text-base">Recent Alerts</CardTitle>
                <CardDescription>
                  {unreadAlertsCount} unread · {unackAlertsCount} unacknowledged
                </CardDescription>
              </CardHeader>
              <CardContent className="p-0 flex-1 divide-y divide-[#edf3f5]">
                {alerts.slice(0, 4).map((alert) => (
                  <div
                    key={alert.id}
                    className={cn(
                      "p-4 space-y-1.5",
                      !alert.isRead && "bg-[#DDF6F8]/25",
                    )}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <SafetyStatusBadge status={alert.severity} />
                      <span className="text-[11px] text-muted-foreground tabular-nums">
                        {formatShortTime(alert.timestamp)}
                      </span>
                    </div>
                    <p className="text-xs font-semibold text-[#202B46]">{alert.title}</p>
                    <p className="text-[11px] text-muted-foreground">{alert.message}</p>
                    <div className="flex items-center justify-between pt-1">
                      <span className="text-[10px] font-medium text-[#18827E]">
                        {alert.departmentName}
                      </span>
                      {alert.acknowledged ? (
                        <span className="inline-flex items-center gap-1 text-[11px] text-safety-safe font-medium">
                          <CheckCheck className="h-3 w-3" />
                          Acknowledged
                        </span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => void handleAcknowledgeAlert(alert.id)}
                          className="text-[11px] font-semibold text-[#209F9A] hover:underline cursor-pointer"
                        >
                          Acknowledge
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </CardContent>
            </Card>
          </section>

          {/* Worker Safety Overview */}
          <section>
            <Card>
              <CardHeader className="flex flex-row items-center justify-between border-b border-[#edf3f5] pb-3">
                <div>
                  <CardTitle className="text-base">Worker Safety Overview</CardTitle>
                  <CardDescription>
                    Registered workforce compliance scores and QR verification status
                  </CardDescription>
                </div>
                <Button asChild variant="ghost" size="sm" className="text-[#209F9A]">
                  <Link to="/workers">
                    Manage Workers
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </Button>
              </CardHeader>
              <CardContent className="p-0">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Worker</TableHead>
                      <TableHead>Department</TableHead>
                      <TableHead className="hidden md:table-cell">Assigned Zone</TableHead>
                      <TableHead>Verification</TableHead>
                      <TableHead>Safety Status</TableHead>
                      <TableHead className="text-right">Score</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {workers.slice(0, 5).map((worker) => (
                      <TableRow key={worker.id}>
                        <TableCell>
                          <p className="font-semibold text-[#202B46]">{worker.name}</p>
                          <p className="text-[11px] text-muted-foreground">{worker.employeeCode}</p>
                        </TableCell>
                        <TableCell className="text-xs">{worker.departmentName}</TableCell>
                        <TableCell className="hidden md:table-cell text-xs text-muted-foreground">
                          {worker.zoneName}
                        </TableCell>
                        <TableCell>
                          <VerificationBadge status={worker.verificationStatus} />
                        </TableCell>
                        <TableCell>
                          <SafetyStatusBadge status={worker.currentStatus} />
                        </TableCell>
                        <TableCell className="text-right font-semibold tabular-nums">
                          {worker.safetyScore}%
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          </section>
        </>
      )}
    </div>
  );
}
