import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Building2,
  Camera,
  ChevronDown,
  ChevronRight,
  Eye,
  MapPin,
  Maximize2,
  Play,
  Search,
  Square,
  Users,
  VideoOff,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { DemoDataBanner } from "@/components/shared/DemoDataBanner";
import { LiveCameraWorkspace } from "@/components/shared/LiveCameraWorkspace";
import { PageHeader } from "@/components/shared/PageHeader";
import { EmptyState } from "@/components/shared/StateFeedback";
import { CameraStatusBadge, SafetyStatusBadge } from "@/components/shared/StatusBadge";
import { useSafetyData } from "@/context/SafetyDataContext";
import { api, type ApiModelInfo } from "@/services/api";
import { cn, formatShortDateTime, formatShortTime } from "@/lib/utils";
import type { CameraFeed, CameraStatus } from "@/types/safety";

const HIERARCHY_STEPS = [
  "Factory",
  "Department",
  "Zone",
  "Camera",
  "Worker Detection",
  "Safety Events",
];

export function LiveMonitoringPage() {
  const { departments, zones, cameras, incidents, settings, toggleCameraPreview } =
    useSafetyData();
  const [searchParams] = useSearchParams();

  const [selectedDeptId, setSelectedDeptId] = useState<string>("all");
  const [selectedZoneId, setSelectedZoneId] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<"all" | CameraStatus>("all");
  const [searchQuery, setSearchQuery] = useState<string>(searchParams.get("q") ?? "");
  const [expandedDepts, setExpandedDepts] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(departments.map((d) => [d.id, true])),
  );
  const [selectedCamera, setSelectedCamera] = useState<CameraFeed | null>(null);
  const [fullscreenCamera, setFullscreenCamera] = useState<CameraFeed | null>(null);
  const [activeLiveCamera, setActiveLiveCamera] = useState<CameraFeed | null>(null);
  const [modelInfo, setModelInfo] = useState<ApiModelInfo | null>(null);

  const loadModelInfo = async () => {
    try {
      const info = await api.modelInfo(true);
      setModelInfo(info);
    } catch {
      setModelInfo(null);
    }
  };

  useEffect(() => {
    void loadModelInfo();
  }, []);

  useEffect(() => {
    const q = searchParams.get("q");
    if (q !== null) setSearchQuery(q);
  }, [searchParams]);

  // Ensure newly added departments default to expanded
  useEffect(() => {
    setExpandedDepts((prev) => {
      const next = { ...prev };
      for (const d of departments) {
        if (next[d.id] === undefined) next[d.id] = true;
      }
      return next;
    });
  }, [departments]);

  const availableZones = useMemo(() => {
    if (selectedDeptId === "all") return zones;
    return zones.filter((z) => z.departmentId === selectedDeptId);
  }, [zones, selectedDeptId]);

  const filteredCameras = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return cameras.filter((cam) => {
      if (selectedDeptId !== "all" && cam.departmentId !== selectedDeptId) return false;
      if (selectedZoneId !== "all" && cam.zoneId !== selectedZoneId) return false;
      if (statusFilter !== "all" && cam.status !== statusFilter) return false;
      if (!q) return true;
      return (
        cam.code.toLowerCase().includes(q) ||
        cam.name.toLowerCase().includes(q) ||
        cam.departmentName.toLowerCase().includes(q) ||
        cam.zoneName.toLowerCase().includes(q)
      );
    });
  }, [cameras, selectedDeptId, selectedZoneId, statusFilter, searchQuery]);

  // Group strictly: Department -> Zone -> Camera[]
  const groupedHierarchy = useMemo(() => {
    return departments
      .filter((dept) => selectedDeptId === "all" || dept.id === selectedDeptId)
      .map((dept) => {
        const deptCams = filteredCameras.filter((c) => c.departmentId === dept.id);
        const zoneGroups = zones
          .filter((z) => z.departmentId === dept.id)
          .map((zone) => ({
            zone,
            cameras: deptCams.filter((c) => c.zoneId === zone.id),
          }))
          .filter((group) => group.cameras.length > 0);
        return {
          department: dept,
          totalCameras: deptCams.length,
          onlineCount: deptCams.filter((c) => c.status === "online").length,
          offlineCount: deptCams.filter((c) => c.status === "offline").length,
          zoneGroups,
        };
      })
      .filter((section) => section.zoneGroups.length > 0);
  }, [departments, zones, filteredCameras, selectedDeptId]);

  const toggleDept = (deptId: string) => {
    setExpandedDepts((prev) => ({ ...prev, [deptId]: !prev[deptId] }));
  };

  const expandAll = () =>
    setExpandedDepts(Object.fromEntries(departments.map((d) => [d.id, true])));
  const collapseAll = () =>
    setExpandedDepts(Object.fromEntries(departments.map((d) => [d.id, false])));

  // Keep open dialog synced with live toggle state
  const activeCameraDetail = selectedCamera
    ? cameras.find((c) => c.id === selectedCamera.id) ?? selectedCamera
    : null;
  const activeFullscreenCam = fullscreenCamera
    ? cameras.find((c) => c.id === fullscreenCamera.id) ?? fullscreenCamera
    : null;

  const cameraIncidents = activeCameraDetail
    ? incidents.filter((i) => i.cameraCode === activeCameraDetail.code)
    : [];

  return (
    <div className="space-y-5">
      {settings.showDemoBanner && <DemoDataBanner />}

      <PageHeader
        title="Live Camera Monitoring"
        description="Department-wise and zone-wise camera organization with real browser webcam / backend OpenCV capture and Ultralytics YOLO detection."
        badgeText={modelInfo?.loaded ? `YOLO: ${modelInfo.model_path}` : "YOLO Ready"}
        actions={
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={expandAll}>
              Expand All
            </Button>
            <Button variant="outline" size="sm" onClick={collapseAll}>
              Collapse All
            </Button>
          </div>
        }
      />

      {/* Active Real Live Camera & YOLO Detection Panel */}
      {activeLiveCamera && (
        <Card className="p-5 space-y-3 border-2 border-[#209F9A]/35">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#209F9A]">
                Active Monitoring Session · {activeLiveCamera.departmentName} →{" "}
                {activeLiveCamera.zoneName}
              </p>
              <h2 className="text-base font-bold text-[#202B46]">{activeLiveCamera.name}</h2>
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setActiveLiveCamera(null)}
            >
              <X className="h-3.5 w-3.5" />
              Close Live View
            </Button>
          </div>
          <LiveCameraWorkspace
            camera={activeLiveCamera}
            modelInfo={modelInfo}
            onRefreshModelInfo={() => void loadModelInfo()}
          />
        </Card>
      )}

      {/* Hierarchy Visualization Strip */}
      <div className="flex flex-wrap items-center gap-1.5 rounded-2xl bg-white px-4 py-3 app-card-shadow text-xs">
        <span className="mr-1 font-semibold text-[#202B46]">Hierarchy:</span>
        {HIERARCHY_STEPS.map((step, idx) => (
          <span key={step} className="inline-flex items-center gap-1.5">
            <span
              className={cn(
                "rounded-full px-2.5 py-0.5 font-medium",
                idx <= 3
                  ? "bg-[#DDF6F8] text-[#18827E]"
                  : "bg-[#F4F8F9] text-muted-foreground",
              )}
            >
              {step}
            </span>
            {idx < HIERARCHY_STEPS.length - 1 && (
              <ChevronRight className="h-3.5 w-3.5 text-[#8693ab]" />
            )}
          </span>
        ))}
      </div>

      {/* Department Filter Pills (Dynamically derived from Departments) */}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => {
            setSelectedDeptId("all");
            setSelectedZoneId("all");
          }}
          className={cn(
            "rounded-full px-4 py-1.5 text-xs font-semibold transition-colors cursor-pointer",
            selectedDeptId === "all"
              ? "bg-[#209F9A] text-white shadow-xs"
              : "bg-white text-[#202B46] border border-[#dce8eb] hover:bg-[#DDF6F8]",
          )}
        >
          All Departments ({cameras.length})
        </button>
        {departments.map((dept) => {
          const count = cameras.filter((c) => c.departmentId === dept.id).length;
          return (
            <button
              key={dept.id}
              type="button"
              onClick={() => {
                setSelectedDeptId(dept.id);
                setSelectedZoneId("all");
              }}
              className={cn(
                "rounded-full px-4 py-1.5 text-xs font-medium transition-colors cursor-pointer",
                selectedDeptId === dept.id
                  ? "bg-[#209F9A] text-white shadow-xs"
                  : "bg-white text-[#202B46] border border-[#dce8eb] hover:bg-[#DDF6F8]",
              )}
            >
              {dept.name} ({count})
            </button>
          );
        })}
      </div>

      {/* Zone, Status & Search Filters */}
      <Card className="p-4">
        <div className="grid gap-3 md:grid-cols-12">
          <div className="relative md:col-span-5">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#8693ab]" />
            <Input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search camera ID, name, zone, or department..."
              className="pl-9 pr-8"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery("")}
                className="absolute right-2.5 top-2.5 text-[#8693ab] hover:text-[#202B46] cursor-pointer"
                aria-label="Clear search"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>

          <div className="md:col-span-3">
            <select
              value={selectedZoneId}
              onChange={(e) => setSelectedZoneId(e.target.value)}
              aria-label="Filter by zone"
              className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-xs text-[#202B46] focus:border-[#209F9A] focus:bg-white focus:outline-none"
            >
              <option value="all">All Zones</option>
              {availableZones.map((zone) => (
                <option key={zone.id} value={zone.id}>
                  {zone.name}
                </option>
              ))}
            </select>
          </div>

          <div className="md:col-span-3">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as "all" | CameraStatus)}
              aria-label="Filter by camera status"
              className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-xs text-[#202B46] focus:border-[#209F9A] focus:bg-white focus:outline-none"
            >
              <option value="all">All Camera Statuses</option>
              <option value="online">Online (DB Slot)</option>
              <option value="maintenance">Maintenance</option>
              <option value="offline">Offline</option>
            </select>
          </div>

          <div className="flex items-center justify-end md:col-span-1">
            <span className="text-xs font-medium text-muted-foreground tabular-nums">
              {filteredCameras.length} shown
            </span>
          </div>
        </div>
      </Card>

      {/* Expandable Department -> Zone -> Camera Tree */}
      {groupedHierarchy.length === 0 ? (
        <EmptyState
          title="No cameras match the selected filters"
          description="Try switching back to All Departments, clearing the zone filter, or resetting your search term."
          actionLabel="Reset All Filters"
          onAction={() => {
            setSelectedDeptId("all");
            setSelectedZoneId("all");
            setStatusFilter("all");
            setSearchQuery("");
          }}
        />
      ) : (
        <div className="space-y-4">
          {groupedHierarchy.map((section) => {
            const isExpanded = expandedDepts[section.department.id] ?? true;
            return (
              <Card key={section.department.id} className="overflow-hidden">
                {/* Department Accordion Header */}
                <button
                  type="button"
                  onClick={() => toggleDept(section.department.id)}
                  className="flex w-full flex-wrap items-center justify-between gap-3 bg-[#F4F8F9]/80 px-5 py-4 text-left transition-colors hover:bg-[#DDF6F8]/50 cursor-pointer"
                  aria-expanded={isExpanded}
                >
                  <div className="flex items-center gap-3">
                    <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-[#209F9A] text-white">
                      <Building2 className="h-5 w-5" />
                    </div>
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="text-base font-bold uppercase tracking-wide text-[#202B46]">
                          {section.department.name} Department
                        </h2>
                        <SafetyStatusBadge status={section.department.safetyStatus} />
                      </div>
                      <p className="text-xs text-muted-foreground">
                        {section.zoneGroups.length} Zone
                        {section.zoneGroups.length === 1 ? "" : "s"} · {section.totalCameras} Camera
                        {section.totalCameras === 1 ? "" : "s"} · {section.onlineCount} Online ·{" "}
                        {section.offlineCount} Offline
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant="teal">Score {section.department.safetyScore}%</Badge>
                    {isExpanded ? (
                      <ChevronDown className="h-5 w-5 text-[#202B46]" />
                    ) : (
                      <ChevronRight className="h-5 w-5 text-[#202B46]" />
                    )}
                  </div>
                </button>

                {/* Zone Groups inside Department */}
                {isExpanded && (
                  <CardContent className="p-5 space-y-6 bg-white">
                    {section.zoneGroups.map(({ zone, cameras: zoneCameras }) => (
                      <div key={zone.id} className="space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#edf3f5] pb-2">
                          <div className="flex items-center gap-2">
                            <MapPin className="h-4 w-4 text-[#209F9A]" />
                            <h3 className="text-sm font-bold text-[#202B46]">{zone.name}</h3>
                            <span className="text-[11px] text-muted-foreground">
                              ({zone.code} · {zoneCameras.length} camera
                              {zoneCameras.length === 1 ? "" : "s"})
                            </span>
                          </div>
                          <SafetyStatusBadge status={zone.status} />
                        </div>

                        {/* Responsive Camera Card Grid */}
                        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                          {zoneCameras.map((cam) => (
                            <div
                              key={cam.id}
                              className="flex flex-col overflow-hidden rounded-2xl border border-[#e6eff1] bg-white transition-shadow hover:shadow-md"
                            >
                              {/* Honest Video Preview Placeholder */}
                              <div className="relative flex h-44 flex-col items-center justify-center bg-[#202B46] px-4 text-center text-white">
                                <div className="absolute left-3 top-3 flex items-center gap-1.5">
                                  <span className="rounded-full bg-white/15 px-2.5 py-0.5 text-[10px] font-semibold backdrop-blur-xs">
                                    {cam.code}
                                  </span>
                                  {cam.previewActive && (
                                    <span className="rounded-full bg-[#F5D96B] px-2 py-0.5 text-[10px] font-bold text-[#202B46]">
                                      UI Preview Active
                                    </span>
                                  )}
                                </div>
                                <button
                                  type="button"
                                  onClick={() => setFullscreenCamera(cam)}
                                  className="absolute right-3 top-3 flex h-7 w-7 items-center justify-center rounded-full bg-white/15 text-white hover:bg-white/25 cursor-pointer"
                                  aria-label={`Full-screen preview for ${cam.name}`}
                                  title="Full-screen placeholder preview"
                                >
                                  <Maximize2 className="h-3.5 w-3.5" />
                                </button>

                                <div
                                  className={cn(
                                    "flex h-12 w-12 items-center justify-center rounded-2xl mb-2",
                                    cam.status === "offline"
                                      ? "bg-red-500/20 text-red-200"
                                      : cam.previewActive
                                        ? "bg-[#209F9A]/40 text-[#DDF6F8]"
                                        : "bg-white/10 text-white/75",
                                  )}
                                >
                                  {cam.status === "offline" ? (
                                    <VideoOff className="h-6 w-6" />
                                  ) : (
                                    <Camera className="h-6 w-6" />
                                  )}
                                </div>
                                <p className="text-xs font-semibold">
                                  {cam.status === "offline"
                                    ? "Camera Offline (Placeholder)"
                                    : cam.previewActive
                                      ? "Preview Control Active (Mock)"
                                      : "Video Preview Placeholder"}
                                </p>
                                <p className="mt-0.5 text-[10px] text-white/65">
                                  No live webcam or AI stream connected
                                </p>
                                <span className="absolute bottom-2.5 right-3 text-[10px] text-white/60 tabular-nums">
                                  {cam.resolution} · {cam.fps} FPS
                                </span>
                              </div>

                              {/* Camera Metadata */}
                              <div className="flex flex-1 flex-col justify-between p-4 space-y-3">
                                <div className="space-y-2">
                                  <div className="flex items-start justify-between gap-2">
                                    <div className="min-w-0">
                                      <p className="truncate text-sm font-bold text-[#202B46]">
                                        {cam.name}
                                      </p>
                                      <p className="text-[11px] text-muted-foreground">
                                        {cam.departmentName} · {cam.zoneName}
                                      </p>
                                    </div>
                                    <SafetyStatusBadge status={cam.safetyStatus} />
                                  </div>

                                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                    <CameraStatusBadge status={cam.status} />
                                    <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[#202B46] tabular-nums">
                                      <Users className="h-3.5 w-3.5 text-[#209F9A]" />
                                      {cam.workerCount} workers (sample)
                                    </span>
                                  </div>

                                  <p className="text-[11px] text-muted-foreground">
                                    Last activity: {formatShortTime(cam.lastActivity)}
                                  </p>
                                </div>

                                {/* Controls */}
                                <div className="flex flex-wrap items-center gap-2 pt-1">
                                  <Button
                                    variant="default"
                                    size="sm"
                                    className="flex-1"
                                    onClick={() => {
                                      setActiveLiveCamera(cam);
                                      window.scrollTo({ top: 0, behavior: "smooth" });
                                    }}
                                  >
                                    <Play className="h-3 w-3 fill-current" />
                                    Open Live View
                                  </Button>
                                  <Button
                                    variant="outline"
                                    size="sm"
                                    onClick={() => setSelectedCamera(cam)}
                                  >
                                    <Eye className="h-3.5 w-3.5" />
                                    Details
                                  </Button>
                                </div>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                  </CardContent>
                )}
              </Card>
            );
          })}
        </div>
      )}

      {/* Detailed Camera View Dialog */}
      <Dialog
        open={activeCameraDetail !== null}
        onOpenChange={(open) => {
          if (!open) setSelectedCamera(null);
        }}
      >
        <DialogContent className="max-w-2xl">
          {activeCameraDetail && (
            <>
              <DialogHeader>
                <div className="flex flex-wrap items-center gap-2 mb-1">
                  <Badge variant="teal">{activeCameraDetail.code}</Badge>
                  <CameraStatusBadge status={activeCameraDetail.status} />
                  <SafetyStatusBadge status={activeCameraDetail.safetyStatus} />
                </div>
                <DialogTitle>{activeCameraDetail.name}</DialogTitle>
                <DialogDescription>
                  Factory → {activeCameraDetail.departmentName} → {activeCameraDetail.zoneName} →{" "}
                  {activeCameraDetail.code}
                </DialogDescription>
              </DialogHeader>
              <div className="space-y-4 overflow-y-auto px-6 py-4 text-sm">
                <div className="flex h-48 flex-col items-center justify-center rounded-2xl bg-[#202B46] text-white px-4 text-center">
                  <Camera className="h-8 w-8 text-[#DDF6F8] mb-2" />
                  <p className="text-sm font-semibold">
                    {activeCameraDetail.previewActive
                      ? "Placeholder Preview Started (UI Control Demo)"
                      : "Static Camera Preview Placeholder"}
                  </p>
                  <p className="mt-1 text-xs text-white/70 max-w-md">
                    {activeCameraDetail.note}
                  </p>
                  <div className="mt-3 flex gap-2">
                    {activeCameraDetail.previewActive ? (
                      <Button
                        variant="destructive"
                        size="sm"
                        onClick={() => toggleCameraPreview(activeCameraDetail.id, false)}
                      >
                        <Square className="h-3 w-3 fill-current" />
                        Stop Camera UI
                      </Button>
                    ) : (
                      <Button
                        variant="yellow"
                        size="sm"
                        onClick={() => toggleCameraPreview(activeCameraDetail.id, true)}
                      >
                        <Play className="h-3 w-3 fill-current" />
                        Start Camera UI
                      </Button>
                    )}
                    <Button
                      variant="outline"
                      size="sm"
                      className="bg-white/10 text-white border-white/20 hover:bg-white/20"
                      onClick={() => {
                        setFullscreenCamera(activeCameraDetail);
                        setSelectedCamera(null);
                      }}
                    >
                      <Maximize2 className="h-3.5 w-3.5" />
                      Full-screen
                    </Button>
                  </div>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 rounded-xl bg-[#F4F8F9] p-3 text-xs">
                  <div>
                    <p className="text-muted-foreground">Department</p>
                    <p className="font-semibold text-[#202B46]">
                      {activeCameraDetail.departmentName}
                    </p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Zone</p>
                    <p className="font-semibold text-[#202B46]">{activeCameraDetail.zoneName}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Workers (Sample)</p>
                    <p className="font-semibold text-[#202B46] tabular-nums">
                      {activeCameraDetail.workerCount}
                    </p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Last Activity</p>
                    <p className="font-semibold text-[#202B46] tabular-nums">
                      {formatShortDateTime(activeCameraDetail.lastActivity)}
                    </p>
                  </div>
                </div>

                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-2">
                    Linked Sample Safety Events ({cameraIncidents.length})
                  </h4>
                  {cameraIncidents.length === 0 ? (
                    <p className="rounded-xl bg-[#F4F8F9] p-3 text-xs text-muted-foreground">
                      No sample safety events recorded on this camera slot.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {cameraIncidents.map((inc) => (
                        <div
                          key={inc.id}
                          className="flex items-start justify-between gap-2 rounded-xl border border-[#edf3f5] p-3"
                        >
                          <div>
                            <p className="text-xs font-semibold text-[#202B46]">{inc.title}</p>
                            <p className="text-[11px] text-muted-foreground">
                              {inc.workerName} · {formatShortTime(inc.timestamp)}
                            </p>
                          </div>
                          <SafetyStatusBadge status={inc.severity} />
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* Full-Screen Placeholder Preview Dialog */}
      <Dialog
        open={activeFullscreenCam !== null}
        onOpenChange={(open) => {
          if (!open) setFullscreenCamera(null);
        }}
      >
        <DialogContent className="max-w-4xl p-0 bg-[#202B46] border-0 text-white overflow-hidden">
          {activeFullscreenCam && (
            <div className="flex flex-col">
              <div className="flex items-center justify-between border-b border-white/10 px-6 py-4 pr-12">
                <div>
                  <DialogTitle className="text-white">{activeFullscreenCam.name}</DialogTitle>
                  <DialogDescription className="text-white/70">
                    {activeFullscreenCam.departmentName} → {activeFullscreenCam.zoneName} · Full-screen
                    Placeholder
                  </DialogDescription>
                </div>
                <CameraStatusBadge status={activeFullscreenCam.status} short />
              </div>
              <div className="flex h-[55vh] flex-col items-center justify-center px-6 text-center">
                <Camera className="h-14 w-14 text-[#DDF6F8]/80 mb-3" />
                <p className="text-base font-semibold">
                  {activeFullscreenCam.previewActive
                    ? "UI Preview Control Active (No Real Video Stream)"
                    : "Static Placeholder View"}
                </p>
                <p className="mt-1.5 max-w-md text-xs text-white/70">
                  Real RTSP/webcam video and YOLO worker detection overlays will replace this
                  placeholder during the Python backend integration phase.
                </p>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
