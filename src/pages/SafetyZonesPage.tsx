import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  Building2,
  Camera,
  Edit3,
  History,
  MapPin,
  Plus,
  ShieldAlert,
  Trash2,
  Users,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { DemoDataBanner } from "@/components/shared/DemoDataBanner";
import { PageHeader } from "@/components/shared/PageHeader";
import { PolygonZoneEditor } from "@/components/shared/PolygonZoneEditor";
import { EmptyState } from "@/components/shared/StateFeedback";
import { CameraStatusBadge, SafetyStatusBadge } from "@/components/shared/StatusBadge";
import { useSafetyData } from "@/context/SafetyDataContext";
import { ALL_PPE_OPTIONS } from "@/data/mockData";
import {
  api,
  type ApiPolygonPoint,
  type ApiSafetyZonePolygon,
  type ApiSafetyZoneStatus,
  type ApiZoneEventItem,
} from "@/services/api";
import { cn, formatShortDateTime } from "@/lib/utils";
import type { PpeItem, SafetyStatus, SafetyZone } from "@/types/safety";

export function SafetyZonesPage() {
  const { departments, zones, cameras, settings, addZone, updateZone } = useSafetyData();

  // Polygon Monitoring Zones state (Step 4.3)
  const [polyZones, setPolyZones] = useState<ApiSafetyZonePolygon[]>([]);
  const [zoneStatus, setZoneStatus] = useState<ApiSafetyZoneStatus | null>(null);
  const [polyError, setPolyError] = useState<string | null>(null);
  const [polyDialogOpen, setPolyDialogOpen] = useState(false);
  const [editingPoly, setEditingPoly] = useState<ApiSafetyZonePolygon | null>(null);
  const [historyZone, setHistoryZone] = useState<ApiSafetyZonePolygon | null>(null);
  const [historyEvents, setHistoryEvents] = useState<ApiZoneEventItem[]>([]);

  const [polyForm, setPolyForm] = useState({
    name: "",
    description: "",
    zone_type: "restricted" as "restricted" | "danger" | "warning",
    severity: "critical" as "warning" | "critical" | "emergency",
    department_id: Number(departments[0]?.id ?? 0),
    camera_id: Number(cameras[0]?.id ?? 0),
    active: true,
    polygon_points: [] as ApiPolygonPoint[],
  });

  // Facility Zones state (preserved from Step 2)
  const [deptFilter, setDeptFilter] = useState("all");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingZone, setEditingZone] = useState<SafetyZone | null>(null);
  const [form, setForm] = useState({
    name: "",
    code: "",
    departmentId: departments[0]?.id ?? "",
    riskLevel: "Moderate" as "Low" | "Moderate" | "High",
    warningRadiusMeters: 2.5,
    criticalRadiusMeters: 1.2,
    requiredPpe: ["Hard Hat", "Safety Vest", "Steel-Toe Boots"] as PpeItem[],
    status: "safe" as SafetyStatus,
    description: "",
  });

  const refreshPolyZones = useCallback(async () => {
    try {
      const [list, st] = await Promise.all([api.listSafetyZones(), api.safetyZoneStatus()]);
      setPolyZones(list);
      setZoneStatus(st);
      setPolyError(null);
    } catch (err) {
      setPolyError(err instanceof Error ? err.message : "Failed to load polygon safety zones.");
    }
  }, []);

  useEffect(() => {
    void refreshPolyZones();
  }, [refreshPolyZones]);

  const camsForPolyDept = useMemo(
    () => cameras.filter((c) => Number(c.departmentId) === polyForm.department_id),
    [cameras, polyForm.department_id],
  );

  const openAddPoly = () => {
    const defaultDept = Number(departments[0]?.id ?? 0);
    const defaultCam = Number(
      cameras.find((c) => Number(c.departmentId) === defaultDept)?.id ?? cameras[0]?.id ?? 0,
    );
    setEditingPoly(null);
    setPolyError(null);
    setPolyForm({
      name: "",
      description: "",
      zone_type: "restricted",
      severity: "critical",
      department_id: defaultDept,
      camera_id: defaultCam,
      active: true,
      polygon_points: [],
    });
    setPolyDialogOpen(true);
  };

  const openEditPoly = (sz: ApiSafetyZonePolygon) => {
    setEditingPoly(sz);
    setPolyError(null);
    setPolyForm({
      name: sz.name,
      description: sz.description,
      zone_type: sz.zone_type,
      severity: sz.severity,
      department_id: sz.department_id,
      camera_id: sz.camera_id,
      active: sz.active,
      polygon_points: sz.polygon_points,
    });
    setPolyDialogOpen(true);
  };

  const handlePolySubmit = async (e: FormEvent) => {
    e.preventDefault();
    setPolyError(null);
    if (!polyForm.name.trim()) {
      setPolyError("Zone name is required.");
      return;
    }
    if (polyForm.polygon_points.length < 3) {
      setPolyError("Draw at least 3 polygon boundary points before saving.");
      return;
    }
    try {
      if (editingPoly) {
        await api.updateSafetyZone(editingPoly.id, polyForm);
      } else {
        await api.createSafetyZone(polyForm);
      }
      setPolyDialogOpen(false);
      await refreshPolyZones();
    } catch (err) {
      setPolyError(err instanceof Error ? err.message : "Failed to save safety zone.");
    }
  };

  const handleToggleActive = async (sz: ApiSafetyZonePolygon, active: boolean) => {
    try {
      await api.updateSafetyZone(sz.id, { active });
      await refreshPolyZones();
    } catch (err) {
      setPolyError(err instanceof Error ? err.message : "Failed to update zone status.");
    }
  };

  const handleDeletePoly = async (sz: ApiSafetyZonePolygon) => {
    try {
      await api.deleteSafetyZone(sz.id, false);
      await refreshPolyZones();
    } catch (err) {
      setPolyError(err instanceof Error ? err.message : "Failed to delete safety zone.");
    }
  };

  const openHistory = async (sz: ApiSafetyZonePolygon) => {
    setHistoryZone(sz);
    try {
      const rows = await api.safetyZoneHistory(sz.id, 50);
      setHistoryEvents(rows);
    } catch {
      setHistoryEvents([]);
    }
  };

  const grouped = useMemo(() => {
    return departments
      .filter((d) => deptFilter === "all" || d.id === deptFilter)
      .map((dept) => ({
        dept,
        zones: zones.filter((z) => z.departmentId === dept.id),
      }))
      .filter((g) => g.zones.length > 0 || deptFilter === g.dept.id);
  }, [departments, zones, deptFilter]);

  const openAddFacility = () => {
    setEditingZone(null);
    setForm({
      name: "",
      code: `ZN-0${zones.length + 1}`,
      departmentId: deptFilter === "all" ? departments[0]?.id ?? "" : deptFilter,
      riskLevel: "Moderate",
      warningRadiusMeters: 2.5,
      criticalRadiusMeters: 1.2,
      requiredPpe: ["Hard Hat", "Safety Vest", "Steel-Toe Boots"],
      status: "safe",
      description: "",
    });
    setDialogOpen(true);
  };

  const openEditFacility = (zone: SafetyZone) => {
    setEditingZone(zone);
    setForm({
      name: zone.name,
      code: zone.code,
      departmentId: zone.departmentId,
      riskLevel: zone.riskLevel,
      warningRadiusMeters: zone.warningRadiusMeters,
      criticalRadiusMeters: zone.criticalRadiusMeters,
      requiredPpe: zone.requiredPpe,
      status: zone.status,
      description: zone.description,
    });
    setDialogOpen(true);
  };

  const togglePpe = (item: PpeItem) => {
    setForm((prev) => ({
      ...prev,
      requiredPpe: prev.requiredPpe.includes(item)
        ? prev.requiredPpe.filter((p) => p !== item)
        : [...prev.requiredPpe, item],
    }));
  };

  const [facilityError, setFacilityError] = useState<string | null>(null);

  const handleFacilitySubmit = async (e: FormEvent) => {
    e.preventDefault();
    setFacilityError(null);
    if (!form.name.trim() || !form.code.trim()) {
      setFacilityError("Both zone name and zone code are required.");
      return;
    }
    const dept = departments.find((d) => d.id === form.departmentId);
    const payload = {
      name: form.name.trim(),
      code: form.code.trim().toUpperCase(),
      departmentId: form.departmentId,
      departmentName: dept?.name ?? "Unassigned",
      type: "Machinery" as SafetyZone["type"],
      riskLevel: form.riskLevel,
      warningRadiusMeters: Number(form.warningRadiusMeters) || 2.5,
      criticalRadiusMeters: Number(form.criticalRadiusMeters) || 1.2,
      requiredPpe: form.requiredPpe,
      status: form.status,
      description: form.description.trim() || "Configured safety zone.",
    };
    try {
      if (editingZone) {
        await updateZone(editingZone.id, payload);
      } else {
        await addZone(payload);
      }
      setDialogOpen(false);
    } catch (err) {
      setFacilityError(err instanceof Error ? err.message : "Failed to save facility zone.");
    }
  };

  return (
    <div className="space-y-5">
      {settings.showDemoBanner && <DemoDataBanner />}

      <PageHeader
        title="Safety Zones"
        description="Configure normalized camera polygon safety zones (Restricted, Danger, Warning) and facility location zones."
        badgeText={`${polyZones.length} Polygon Zones`}
        actions={
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={openAddFacility}>
              Add Location Zone
            </Button>
            <Button size="sm" onClick={openAddPoly}>
              <Plus className="h-4 w-4" />
              New Polygon Zone
            </Button>
          </div>
        }
      />

      {polyError && (
        <div className="rounded-2xl bg-safety-emergency-bg px-4 py-2.5 text-xs text-safety-emergency">
          {polyError}
        </div>
      )}

      {/* Monitoring Status KPI Strip */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="p-4">
          <p className="text-[11px] text-muted-foreground">Active Polygon Zones</p>
          <p className="mt-1 text-2xl font-bold text-[#202B46] tabular-nums">
            {zoneStatus?.active_safety_zones ?? 0} / {zoneStatus?.total_safety_zones ?? 0}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-[11px] text-muted-foreground">Occupied Zones Now</p>
          <p className="mt-1 text-2xl font-bold text-[#209F9A] tabular-nums">
            {zoneStatus?.occupied_zones ?? 0}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-[11px] text-muted-foreground">Tracked People Inside</p>
          <p className="mt-1 text-2xl font-bold text-[#202B46] tabular-nums">
            {zoneStatus?.total_people_inside_zones ?? 0}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-[11px] text-muted-foreground">Recorded Zone Events</p>
          <p className="mt-1 text-2xl font-bold text-[#202B46] tabular-nums">
            {zoneStatus?.total_zone_events ?? 0}
          </p>
        </Card>
      </div>

      <Tabs defaultValue="polygons">
        <TabsList>
          <TabsTrigger value="polygons">
            Polygon Monitoring Zones ({polyZones.length})
          </TabsTrigger>
          <TabsTrigger value="facility">
            Facility Location Zones ({zones.length})
          </TabsTrigger>
        </TabsList>

        <TabsContent value="polygons" className="space-y-4">
          {polyZones.length === 0 ? (
            <EmptyState
              title="No polygon safety zones configured yet"
              description="Click 'New Polygon Zone' to draw a Restricted, Danger, or Warning boundary over a camera frame using normalized (0–1) coordinates."
              actionLabel="New Polygon Zone"
              onAction={openAddPoly}
            />
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {polyZones.map((sz) => (
                <Card key={sz.id}>
                  <CardContent className="p-5 space-y-3.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-start gap-2.5">
                        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#DDF6F8] text-[#209F9A]">
                          <ShieldAlert className="h-4 w-4" />
                        </div>
                        <div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <h3 className="text-sm font-bold text-[#202B46]">{sz.name}</h3>
                            <Badge variant="teal" className="text-[10px] capitalize">
                              {sz.zone_type}
                            </Badge>
                          </div>
                          <p className="text-[11px] text-muted-foreground">
                            {sz.department_name} · {sz.camera_code} ({sz.polygon_points.length} pts)
                          </p>
                        </div>
                      </div>
                      <SafetyStatusBadge
                        status={sz.severity as "warning" | "critical" | "emergency"}
                      />
                    </div>

                    {sz.description && (
                      <p className="text-xs text-muted-foreground">{sz.description}</p>
                    )}

                    {/* Mini SVG preview of normalized polygon */}
                    <div className="flex items-center justify-between gap-3 rounded-xl bg-[#F4F8F9] p-3">
                      <svg
                        viewBox="0 0 100 60"
                        className="h-14 w-24 shrink-0 rounded-lg bg-[#202B46]"
                      >
                        <polygon
                          points={sz.polygon_points
                            .map((p) => `${p.x * 100},${p.y * 60}`)
                            .join(" ")}
                          fill={
                            sz.zone_type === "restricted"
                              ? "rgba(224,82,82,0.4)"
                              : sz.zone_type === "danger"
                                ? "rgba(234,88,12,0.4)"
                                : "rgba(245,217,107,0.45)"
                          }
                          stroke={
                            sz.zone_type === "restricted"
                              ? "#e05252"
                              : sz.zone_type === "danger"
                                ? "#ea580c"
                                : "#F5D96B"
                          }
                          strokeWidth="1.5"
                        />
                      </svg>
                      <div className="flex-1 text-right space-y-1">
                        <p className="inline-flex items-center gap-1 text-xs font-semibold text-[#202B46]">
                          <Users className="h-3.5 w-3.5 text-[#209F9A]" />
                          {sz.current_occupant_count} inside now
                        </p>
                        <div className="flex items-center justify-end gap-2 text-[11px] text-muted-foreground">
                          <span>{sz.active ? "Active" : "Inactive"}</span>
                          <Switch
                            checked={sz.active}
                            onCheckedChange={(checked) => void handleToggleActive(sz, checked)}
                            aria-label={`Toggle ${sz.name}`}
                          />
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap justify-end gap-2">
                      <Button variant="outline" size="sm" onClick={() => void openHistory(sz)}>
                        <History className="h-3.5 w-3.5" />
                        History
                      </Button>
                      <Button variant="cyan" size="sm" onClick={() => openEditPoly(sz)}>
                        <Edit3 className="h-3.5 w-3.5" />
                        Edit Polygon
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="h-8 w-8 text-safety-emergency"
                        onClick={() => void handleDeletePoly(sz)}
                        aria-label={`Delete ${sz.name}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </TabsContent>

        <TabsContent value="facility" className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setDeptFilter("all")}
              className={cn(
                "rounded-full px-4 py-1.5 text-xs font-semibold transition-colors cursor-pointer",
                deptFilter === "all"
                  ? "bg-[#209F9A] text-white"
                  : "bg-white text-[#202B46] border border-[#dce8eb] hover:bg-[#DDF6F8]",
              )}
            >
              All Departments
            </button>
            {departments.map((d) => (
              <button
                key={d.id}
                type="button"
                onClick={() => setDeptFilter(d.id)}
                className={cn(
                  "rounded-full px-4 py-1.5 text-xs font-medium transition-colors cursor-pointer",
                  deptFilter === d.id
                    ? "bg-[#209F9A] text-white"
                    : "bg-white text-[#202B46] border border-[#dce8eb] hover:bg-[#DDF6F8]",
                )}
              >
                {d.name}
              </button>
            ))}
          </div>

          <div className="space-y-6">
            {grouped.map(({ dept, zones: deptZones }) => (
              <div key={dept.id} className="space-y-3">
                <div className="flex items-center gap-2">
                  <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#209F9A] text-white">
                    <Building2 className="h-4 w-4" />
                  </div>
                  <h2 className="text-base font-bold text-[#202B46]">{dept.name} Department</h2>
                  <Badge variant="teal">
                    {deptZones.length} Zone{deptZones.length === 1 ? "" : "s"}
                  </Badge>
                </div>

                <div className="grid gap-4 md:grid-cols-2">
                  {deptZones.map((zone) => {
                    const zoneCams = cameras.filter((c) => c.zoneId === zone.id);
                    return (
                      <Card key={zone.id}>
                        <CardContent className="p-5 space-y-4">
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex items-start gap-2.5">
                              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#DDF6F8] text-[#209F9A]">
                                <MapPin className="h-4 w-4" />
                              </div>
                              <div>
                                <p className="text-[11px] font-semibold text-[#18827E]">
                                  {zone.code} · {zone.riskLevel} Risk
                                </p>
                                <h3 className="text-sm font-bold text-[#202B46]">{zone.name}</h3>
                                <p className="text-xs text-muted-foreground">{zone.description}</p>
                              </div>
                            </div>
                            <SafetyStatusBadge status={zone.status} />
                          </div>

                          <div className="flex flex-wrap gap-1.5">
                            {zone.requiredPpe.map((item) => (
                              <Badge key={item} variant="teal" className="text-[10px]">
                                {item}
                              </Badge>
                            ))}
                          </div>

                          <div className="space-y-1.5">
                            <p className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                              <Camera className="h-3 w-3" />
                              Associated Cameras ({zoneCams.length})
                            </p>
                            {zoneCams.map((cam) => (
                              <div
                                key={cam.id}
                                className="flex items-center justify-between rounded-xl border border-[#edf3f5] px-3 py-1.5 text-xs"
                              >
                                <span className="font-medium text-[#202B46]">{cam.name}</span>
                                <CameraStatusBadge status={cam.status} short />
                              </div>
                            ))}
                          </div>

                          <div className="flex justify-end">
                            <Button variant="cyan" size="sm" onClick={() => openEditFacility(zone)}>
                              <Edit3 className="h-3.5 w-3.5" />
                              Configure Zone
                            </Button>
                          </div>
                        </CardContent>
                      </Card>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </TabsContent>
      </Tabs>

      {/* Polygon Safety Zone Create / Edit Dialog */}
      <Dialog open={polyDialogOpen} onOpenChange={setPolyDialogOpen}>
        <DialogContent className="max-w-3xl">
          <DialogHeader>
            <DialogTitle>
              {editingPoly ? "Edit Polygon Safety Zone" : "Create Polygon Safety Zone"}
            </DialogTitle>
            <DialogDescription>
              Draw normalized (0–1) boundary points on the camera frame. Requires at least 3 non-collinear points.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={(e) => void handlePolySubmit(e)} className="space-y-4 overflow-y-auto px-6 py-4">
            {polyError && (
              <div className="rounded-xl bg-safety-emergency-bg px-3 py-2 text-xs text-safety-emergency">
                {polyError}
              </div>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="pz-name">Zone Name *</Label>
                <Input
                  id="pz-name"
                  value={polyForm.name}
                  onChange={(e) => setPolyForm((f) => ({ ...f, name: e.target.value }))}
                  placeholder="e.g. Press Machine Perimeter"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="pz-desc">Description</Label>
                <Input
                  id="pz-desc"
                  value={polyForm.description}
                  onChange={(e) => setPolyForm((f) => ({ ...f, description: e.target.value }))}
                  placeholder="Optional zone description"
                />
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-4">
              <div className="space-y-1.5">
                <Label htmlFor="pz-type">Zone Type</Label>
                <select
                  id="pz-type"
                  value={polyForm.zone_type}
                  onChange={(e) =>
                    setPolyForm((f) => ({
                      ...f,
                      zone_type: e.target.value as "restricted" | "danger" | "warning",
                    }))
                  }
                  className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-2.5 text-xs text-[#202B46]"
                >
                  <option value="restricted">Restricted Zone</option>
                  <option value="danger">Danger Zone</option>
                  <option value="warning">Warning Zone</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="pz-sev">Severity</Label>
                <select
                  id="pz-sev"
                  value={polyForm.severity}
                  onChange={(e) =>
                    setPolyForm((f) => ({
                      ...f,
                      severity: e.target.value as "warning" | "critical" | "emergency",
                    }))
                  }
                  className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-2.5 text-xs text-[#202B46]"
                >
                  <option value="warning">Warning</option>
                  <option value="critical">Critical</option>
                  <option value="emergency">Emergency</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="pz-dept">Department</Label>
                <select
                  id="pz-dept"
                  value={polyForm.department_id}
                  onChange={(e) => {
                    const nextDept = Number(e.target.value);
                    const firstCam = cameras.find((c) => Number(c.departmentId) === nextDept);
                    setPolyForm((f) => ({
                      ...f,
                      department_id: nextDept,
                      camera_id: firstCam ? Number(firstCam.id) : 0,
                    }));
                  }}
                  className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-2.5 text-xs text-[#202B46]"
                >
                  {departments.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="pz-cam">Camera</Label>
                <select
                  id="pz-cam"
                  value={polyForm.camera_id}
                  onChange={(e) => setPolyForm((f) => ({ ...f, camera_id: Number(e.target.value) }))}
                  className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-2.5 text-xs text-[#202B46]"
                >
                  {camsForPolyDept.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.code} — {c.zoneName}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <PolygonZoneEditor
              cameraId={polyForm.camera_id || null}
              cameraLabel={
                cameras.find((c) => Number(c.id) === polyForm.camera_id)?.name ?? "Camera Frame"
              }
              zoneType={polyForm.zone_type}
              points={polyForm.polygon_points}
              onChange={(pts) => setPolyForm((f) => ({ ...f, polygon_points: pts }))}
            />

            <DialogFooter className="px-0 pb-0 pt-2 bg-transparent border-0">
              <Button type="button" variant="outline" onClick={() => setPolyDialogOpen(false)}>
                Cancel
              </Button>
              <Button type="submit">{editingPoly ? "Save Safety Zone" : "Create Safety Zone"}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Facility Location Zone Dialog (preserved) */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>{editingZone ? "Configure Location Zone" : "Add Location Zone"}</DialogTitle>
            <DialogDescription>
              Configure department location zone and required PPE checklist.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={(e) => void handleFacilitySubmit(e)} className="space-y-4 px-6 py-4">
            {facilityError && (
              <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                {facilityError}
              </div>
            )}
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="zn-code">Zone Code *</Label>
                <Input
                  id="zn-code"
                  value={form.code}
                  onChange={(e) => setForm((f) => ({ ...f, code: e.target.value }))}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="zn-name">Zone Name *</Label>
                <Input
                  id="zn-name"
                  value={form.name}
                  onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                />
              </div>
            </div>
            <div className="space-y-2">
              <Label>Required PPE</Label>
              <div className="flex flex-wrap gap-1.5">
                {ALL_PPE_OPTIONS.map((item) => (
                  <button
                    key={item}
                    type="button"
                    onClick={() => togglePpe(item)}
                    className={cn(
                      "rounded-full px-3 py-1 text-xs font-medium cursor-pointer",
                      form.requiredPpe.includes(item)
                        ? "bg-[#209F9A] text-white"
                        : "bg-[#F4F8F9] text-[#202B46]",
                    )}
                  >
                    {item}
                  </button>
                ))}
              </div>
            </div>
            <DialogFooter className="px-0 pb-0 pt-2 bg-transparent border-0">
              <Button type="button" variant="outline" onClick={() => setDialogOpen(false)}>
                Cancel
              </Button>
              <Button type="submit">{editingZone ? "Save Zone" : "Create Zone"}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Entry / Exit History Drawer */}
      <Sheet
        open={historyZone !== null}
        onOpenChange={(open) => {
          if (!open) setHistoryZone(null);
        }}
      >
        <SheetContent side="right" className="w-full max-w-md p-0 rounded-l-2xl">
          {historyZone && (
            <>
              <SheetHeader>
                <SheetTitle>{historyZone.name} — Event History</SheetTitle>
                <SheetDescription>
                  Real entry/exit events saved from ByteTrack person-in-zone evaluation
                </SheetDescription>
              </SheetHeader>
              <div className="flex-1 overflow-y-auto p-5 space-y-2.5">
                {historyEvents.length === 0 ? (
                  <p className="rounded-xl bg-[#F4F8F9] p-4 text-xs text-muted-foreground">
                    No real entry or exit events have occurred for this zone yet.
                  </p>
                ) : (
                  historyEvents.map((ev) => (
                    <div
                      key={ev.id ?? ev.event_id}
                      className="rounded-xl border border-[#edf3f5] p-3 space-y-1 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <SafetyStatusBadge
                          status={ev.severity as "warning" | "critical" | "emergency"}
                        />
                        <span className="text-[10px] text-muted-foreground tabular-nums">
                          {formatShortDateTime(ev.created_at)}
                        </span>
                      </div>
                      <p className="font-semibold text-[#202B46]">{ev.description}</p>
                      <p className="text-[10px] text-[#18827E]">
                        {ev.event_type} · Track #{ev.track_id ?? "—"} (worker identity unassigned)
                      </p>
                    </div>
                  ))
                )}
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>
    </div>
  );
}
