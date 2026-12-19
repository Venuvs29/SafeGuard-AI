import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertOctagon,
  CheckCheck,
  Eye,
  MailOpen,
  Search,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DemoDataBanner } from "@/components/shared/DemoDataBanner";
import { PageHeader } from "@/components/shared/PageHeader";
import { EmptyState } from "@/components/shared/StateFeedback";
import { IncidentStatusBadge, SafetyStatusBadge } from "@/components/shared/StatusBadge";
import { useSafetyData } from "@/context/SafetyDataContext";
import { cn, formatShortDateTime } from "@/lib/utils";
import type { Incident, IncidentStatus, SafetyStatus } from "@/types/safety";

export function IncidentsAlertsPage() {
  const {
    departments,
    incidents,
    alerts,
    incidentStats,
    settings,
    acknowledgeIncident,
    investigateIncident,
    resolveIncident,
    dismissIncident,
    markAlertRead,
    markAllAlertsRead,
    acknowledgeAlert,
  } = useSafetyData();
  const [searchParams] = useSearchParams();

  const [searchQuery, setSearchQuery] = useState("");
  const [severityFilter, setSeverityFilter] = useState<"all" | Exclude<SafetyStatus, "safe">>("all");
  const [statusFilter, setStatusFilter] = useState<"all" | IncidentStatus>("all");
  const [deptFilter, setDeptFilter] = useState("all");
  const [alertSeverityFilter, setAlertSeverityFilter] = useState<"all" | Exclude<SafetyStatus, "safe">>("all");
  const [alertReadFilter, setAlertReadFilter] = useState<"all" | "unread" | "read">("all");
  const [selectedIncident, setSelectedIncident] = useState<Incident | null>(null);
  const [dismissReason, setDismissReason] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);

  // Open linked incident directly when navigating from Notification Bell (?incident=id)
  useEffect(() => {
    const incId = searchParams.get("incident");
    if (!incId) return;
    const match = incidents.find((i) => i.id === incId);
    if (match) setSelectedIncident(match);
  }, [searchParams, incidents]);

  // Keep drawer synced with latest refreshed data
  const activeIncident = selectedIncident
    ? incidents.find((i) => i.id === selectedIncident.id) ?? selectedIncident
    : null;

  const filteredIncidents = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return incidents.filter((inc) => {
      if (severityFilter !== "all" && inc.severity !== severityFilter) return false;
      if (statusFilter !== "all" && inc.status !== statusFilter) return false;
      if (deptFilter !== "all" && inc.departmentId !== deptFilter) return false;
      if (!q) return true;
      return (
        inc.title.toLowerCase().includes(q) ||
        inc.code.toLowerCase().includes(q) ||
        inc.workerName.toLowerCase().includes(q) ||
        inc.cameraCode.toLowerCase().includes(q) ||
        inc.departmentName.toLowerCase().includes(q) ||
        inc.category.toLowerCase().includes(q)
      );
    });
  }, [incidents, searchQuery, severityFilter, statusFilter, deptFilter]);

  const filteredAlerts = useMemo(() => {
    return alerts.filter((a) => {
      if (alertSeverityFilter !== "all" && a.severity !== alertSeverityFilter) return false;
      if (alertReadFilter === "unread" && a.isRead) return false;
      if (alertReadFilter === "read" && !a.isRead) return false;
      return true;
    });
  }, [alerts, alertSeverityFilter, alertReadFilter]);

  const handleAction = async (fn: () => Promise<void>) => {
    setActionError(null);
    try {
      await fn();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Action failed.");
    }
  };

  return (
    <div className="space-y-5">
      {settings.showDemoBanner && <DemoDataBanner />}

      <PageHeader
        title="Incidents & Alerts"
        description="Automatic validated safety incidents from zone monitoring, confirmed unsafe activities, and in-app alert triage."
        badgeText="In-App Alerts Only"
      />

      {/* Real Backend Incident Statistics Strip */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="p-4 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-medium text-muted-foreground">Total Incidents</p>
            <p className="mt-1 text-2xl font-bold text-[#202B46] tabular-nums">
              {incidentStats?.total_incidents ?? incidents.length}
            </p>
          </div>
          <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-[#DDF6F8] text-[#209F9A]">
            <ShieldAlert className="h-5 w-5" />
          </div>
        </Card>
        <Card className="p-4 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-medium text-muted-foreground">Open Incidents</p>
            <p className="mt-1 text-2xl font-bold text-safety-warning tabular-nums">
              {incidentStats?.open_incidents ?? incidents.filter((i) => i.status === "open").length}
            </p>
          </div>
          <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-safety-warning-bg text-safety-warning">
            <AlertOctagon className="h-5 w-5" />
          </div>
        </Card>
        <Card className="p-4 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-medium text-muted-foreground">Critical / Emergency</p>
            <p className="mt-1 text-2xl font-bold text-safety-emergency tabular-nums">
              {incidentStats?.critical_incidents ?? 0}
            </p>
          </div>
          <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-safety-emergency-bg text-safety-emergency">
            <AlertOctagon className="h-5 w-5" />
          </div>
        </Card>
        <Card className="p-4 flex items-center justify-between">
          <div>
            <p className="text-[11px] font-medium text-muted-foreground">Resolved</p>
            <p className="mt-1 text-2xl font-bold text-safety-safe tabular-nums">
              {incidentStats?.resolved_incidents ??
                incidents.filter((i) => i.status === "resolved").length}
            </p>
          </div>
          <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-safety-safe-bg text-safety-safe">
            <ShieldCheck className="h-5 w-5" />
          </div>
        </Card>
      </div>

      <Tabs defaultValue="incidents">
        <TabsList>
          <TabsTrigger value="incidents">Incidents ({incidents.length})</TabsTrigger>
          <TabsTrigger value="alerts">
            Alerts ({alerts.filter((a) => !a.isRead).length} unread)
          </TabsTrigger>
        </TabsList>

        <TabsContent value="incidents" className="space-y-4">
          <Card className="p-4">
            <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
              <div className="relative flex-1 max-w-sm">
                <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#8693ab]" />
                <Input
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search incident, ID, camera, category..."
                  className="pl-9"
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={deptFilter}
                  onChange={(e) => setDeptFilter(e.target.value)}
                  aria-label="Filter by department"
                  className="h-9 rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-xs text-[#202B46]"
                >
                  <option value="all">All Departments</option>
                  {departments.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value as "all" | IncidentStatus)}
                  aria-label="Filter by status"
                  className="h-9 rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-xs text-[#202B46]"
                >
                  <option value="all">All Statuses</option>
                  <option value="open">Open</option>
                  <option value="acknowledged">Acknowledged</option>
                  <option value="investigating">Investigating</option>
                  <option value="resolved">Resolved</option>
                  <option value="dismissed">Dismissed</option>
                </select>
                {(["all", "warning", "critical", "emergency"] as const).map((sev) => (
                  <button
                    key={sev}
                    type="button"
                    onClick={() => setSeverityFilter(sev)}
                    className={cn(
                      "rounded-full px-3 py-1.5 text-xs font-medium capitalize cursor-pointer",
                      severityFilter === sev
                        ? "bg-[#209F9A] text-white"
                        : "bg-[#F4F8F9] text-[#202B46] hover:bg-[#DDF6F8]",
                    )}
                  >
                    {sev}
                  </button>
                ))}
              </div>
            </div>
          </Card>

          {filteredIncidents.length === 0 ? (
            <EmptyState
              title="No matching incidents"
              description="Reset your filters to view backend incident records."
              actionLabel="Reset Filters"
              onAction={() => {
                setSearchQuery("");
                setSeverityFilter("all");
                setStatusFilter("all");
                setDeptFilter("all");
              }}
            />
          ) : (
            <Card className="overflow-hidden">
              <CardContent className="p-0">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Incident</TableHead>
                      <TableHead>Severity</TableHead>
                      <TableHead className="hidden md:table-cell">Dept / Camera</TableHead>
                      <TableHead className="hidden lg:table-cell">Track / Conf</TableHead>
                      <TableHead className="hidden sm:table-cell">Timestamp</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead className="text-right">Details</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {filteredIncidents.map((inc) => (
                      <TableRow
                        key={inc.id}
                        className="cursor-pointer"
                        onClick={() => {
                          setSelectedIncident(inc);
                          setDismissReason("");
                          setActionError(null);
                        }}
                      >
                        <TableCell className="min-w-[200px]">
                          <p className="font-semibold text-[#202B46] line-clamp-1">{inc.title}</p>
                          <p className="text-[11px] text-muted-foreground">
                            {inc.code} · {inc.category}
                          </p>
                        </TableCell>
                        <TableCell>
                          <SafetyStatusBadge status={inc.severity} />
                        </TableCell>
                        <TableCell className="hidden md:table-cell text-xs whitespace-nowrap">
                          <p className="font-medium text-[#202B46]">{inc.departmentName}</p>
                          <p className="text-[11px] text-muted-foreground">{inc.cameraCode}</p>
                        </TableCell>
                        <TableCell className="hidden lg:table-cell text-xs whitespace-nowrap tabular-nums">
                          {inc.trackId != null ? `Track #${inc.trackId}` : "—"}
                          {inc.confidence != null ? ` · ${(inc.confidence * 100).toFixed(0)}%` : ""}
                        </TableCell>
                        <TableCell className="hidden sm:table-cell text-[11px] whitespace-nowrap text-muted-foreground tabular-nums">
                          {formatShortDateTime(inc.timestamp)}
                        </TableCell>
                        <TableCell>
                          <IncidentStatusBadge status={inc.status} />
                        </TableCell>
                        <TableCell className="text-right">
                          <Button variant="cyan" size="sm" className="h-7 px-2.5 text-[11px]">
                            <Eye className="h-3.5 w-3.5" />
                            Inspect
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )}
        </TabsContent>

        <TabsContent value="alerts" className="space-y-4">
          <Card className="p-4 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {(["all", "unread", "read"] as const).map((rf) => (
                <button
                  key={rf}
                  type="button"
                  onClick={() => setAlertReadFilter(rf)}
                  className={cn(
                    "rounded-full px-3 py-1 text-xs font-medium capitalize cursor-pointer",
                    alertReadFilter === rf
                      ? "bg-[#209F9A] text-white"
                      : "bg-[#F4F8F9] text-[#202B46]",
                  )}
                >
                  {rf}
                </button>
              ))}
              <select
                value={alertSeverityFilter}
                onChange={(e) =>
                  setAlertSeverityFilter(e.target.value as "all" | Exclude<SafetyStatus, "safe">)
                }
                aria-label="Filter alerts by severity"
                className="h-8 rounded-full border border-[#dce8eb] bg-white px-3 text-xs text-[#202B46]"
              >
                <option value="all">All Severities</option>
                <option value="warning">Warning</option>
                <option value="critical">Critical</option>
                <option value="emergency">Emergency</option>
              </select>
            </div>
            <Button variant="cyan" size="sm" onClick={() => void markAllAlertsRead()}>
              <MailOpen className="h-3.5 w-3.5" />
              Mark All Read
            </Button>
          </Card>

          <Card>
            <div className="divide-y divide-[#edf3f5]">
              {filteredAlerts.length === 0 ? (
                <p className="p-6 text-center text-xs text-muted-foreground">
                  No alerts match your current filter.
                </p>
              ) : (
                filteredAlerts.map((alert) => (
                  <div
                    key={alert.id}
                    className={cn(
                      "flex flex-wrap items-start justify-between gap-3 p-4",
                      !alert.isRead && "bg-[#DDF6F8]/30",
                    )}
                  >
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <SafetyStatusBadge status={alert.severity} />
                        {!alert.isRead && <Badge variant="yellow">Unread</Badge>}
                        <span className="text-xs font-semibold text-[#202B46]">{alert.title}</span>
                      </div>
                      <p className="text-xs text-muted-foreground">{alert.message}</p>
                      <p className="text-[11px] text-[#18827E]">
                        {alert.departmentName} · {alert.zoneName} ·{" "}
                        {formatShortDateTime(alert.timestamp)}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {!alert.isRead && (
                        <Button
                          variant="outline"
                          size="sm"
                          className="h-7 text-[11px]"
                          onClick={() => void markAlertRead(alert.id)}
                        >
                          Mark Read
                        </Button>
                      )}
                      {alert.acknowledged ? (
                        <span className="inline-flex items-center gap-1 text-xs font-medium text-safety-safe px-2">
                          <CheckCheck className="h-3.5 w-3.5" />
                          Acknowledged
                        </span>
                      ) : (
                        <Button
                          variant="cyan"
                          size="sm"
                          className="h-7 text-[11px]"
                          onClick={() => void acknowledgeAlert(alert.id)}
                        >
                          Acknowledge
                        </Button>
                      )}
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-7 text-[11px] text-[#209F9A]"
                        onClick={() => {
                          const target = incidents.find((i) => i.id === alert.eventId);
                          if (target) setSelectedIncident(target);
                        }}
                      >
                        View Incident
                      </Button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </Card>
        </TabsContent>
      </Tabs>

      {/* Incident Details & Workflow Drawer */}
      <Sheet
        open={activeIncident !== null}
        onOpenChange={(open) => {
          if (!open) setSelectedIncident(null);
        }}
      >
        <SheetContent side="right" className="w-full max-w-md p-0 rounded-l-2xl">
          {activeIncident && (
            <>
              <SheetHeader>
                <div className="flex items-center gap-2 mb-1">
                  <SafetyStatusBadge status={activeIncident.severity} />
                  <IncidentStatusBadge status={activeIncident.status} />
                </div>
                <SheetTitle className="pr-8">{activeIncident.title}</SheetTitle>
                <SheetDescription>
                  {activeIncident.code} · {activeIncident.category}
                </SheetDescription>
              </SheetHeader>
              <div className="flex-1 overflow-y-auto p-5 space-y-4 text-xs">
                {actionError && (
                  <div className="rounded-xl bg-safety-emergency-bg px-3 py-2 text-safety-emergency">
                    {actionError}
                  </div>
                )}

                <p className="text-sm text-[#202B46] leading-relaxed">
                  {activeIncident.description}
                </p>

                <div className="grid grid-cols-2 gap-3 rounded-xl bg-[#F4F8F9] p-3.5">
                  <div>
                    <p className="text-muted-foreground">Department / Zone</p>
                    <p className="font-semibold text-[#202B46]">
                      {activeIncident.departmentName} · {activeIncident.zoneName}
                    </p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Camera</p>
                    <p className="font-semibold text-[#202B46]">{activeIncident.cameraCode}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Track / Identity</p>
                    <p className="font-semibold text-[#202B46]">
                      {activeIncident.trackId != null
                        ? `Track #${activeIncident.trackId} (unidentified)`
                        : activeIncident.workerName}
                    </p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Confidence</p>
                    <p className="font-semibold text-[#202B46] tabular-nums">
                      {activeIncident.confidence != null
                        ? `${(activeIncident.confidence * 100).toFixed(1)}%`
                        : "N/A"}
                    </p>
                  </div>
                </div>

                {/* Workflow Buttons */}
                <div className="space-y-2">
                  <p className="font-semibold uppercase tracking-wider text-muted-foreground">
                    Workflow Actions
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant="yellow"
                      size="sm"
                      onClick={() => void handleAction(() => acknowledgeIncident(activeIncident.id))}
                    >
                      Acknowledge
                    </Button>
                    <Button
                      variant="cyan"
                      size="sm"
                      onClick={() => void handleAction(() => investigateIncident(activeIncident.id))}
                    >
                      Investigate
                    </Button>
                    <Button
                      variant="default"
                      size="sm"
                      onClick={() => void handleAction(() => resolveIncident(activeIncident.id))}
                    >
                      Resolve
                    </Button>
                  </div>
                </div>

                {/* Dismiss with Required Reason */}
                <div className="space-y-2 rounded-xl border border-[#edf3f5] p-3">
                  <Label htmlFor="dismiss-reason">Dismiss Incident (Reason Required)</Label>
                  <Input
                    id="dismiss-reason"
                    value={dismissReason}
                    onChange={(e) => setDismissReason(e.target.value)}
                    placeholder="e.g. False positive or authorized maintenance"
                    className="h-8 text-xs"
                  />
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={dismissReason.trim().length < 3}
                    onClick={() =>
                      void handleAction(async () => {
                        await dismissIncident(activeIncident.id, dismissReason.trim());
                        setDismissReason("");
                      })
                    }
                  >
                    Dismiss with Reason
                  </Button>
                </div>

                {activeIncident.dismissalReason && (
                  <div className="rounded-xl bg-[#F4F8F9] p-3">
                    <p className="font-semibold text-[#202B46]">Dismissal Reason</p>
                    <p className="text-muted-foreground mt-0.5">{activeIncident.dismissalReason}</p>
                  </div>
                )}

                {/* Status Audit History */}
                {activeIncident.statusHistory && activeIncident.statusHistory.length > 0 && (
                  <div className="space-y-1.5">
                    <p className="font-semibold uppercase tracking-wider text-muted-foreground">
                      Status History
                    </p>
                    {activeIncident.statusHistory.map((h, i) => (
                      <div
                        key={`${h.status}-${h.at}-${i}`}
                        className="flex items-start justify-between gap-2 rounded-lg bg-[#F4F8F9] px-3 py-2"
                      >
                        <div>
                          <span className="font-semibold capitalize text-[#202B46]">{h.status}</span>
                          {h.note && <p className="text-[11px] text-muted-foreground">{h.note}</p>}
                        </div>
                        <span className="text-[10px] text-muted-foreground tabular-nums shrink-0">
                          {formatShortDateTime(h.at)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}

                <p className="text-[10px] text-muted-foreground border-t border-[#edf3f5] pt-2">
                  Note: In-application alerts only — SMS, email, WhatsApp, and push delivery are not
                  integrated in Step 4.5.
                </p>
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>
    </div>
  );
}
