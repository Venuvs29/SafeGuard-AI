import { useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  Building2,
  Camera,
  Edit3,
  Eye,
  MapPin,
  Plus,
  Search,
  Users,
  Video,
} from "lucide-react";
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
import { DemoDataBanner } from "@/components/shared/DemoDataBanner";
import { PageHeader } from "@/components/shared/PageHeader";
import { EmptyState } from "@/components/shared/StateFeedback";
import { CameraStatusBadge, SafetyStatusBadge } from "@/components/shared/StatusBadge";
import { useSafetyData } from "@/context/SafetyDataContext";
import { cn } from "@/lib/utils";
import type { Department, SafetyStatus } from "@/types/safety";

interface DeptFormState {
  code: string;
  name: string;
  manager: string;
  description: string;
  safetyScore: number;
  safetyStatus: SafetyStatus;
}

const EMPTY_FORM: DeptFormState = {
  code: "",
  name: "",
  manager: "",
  description: "",
  safetyScore: 90,
  safetyStatus: "safe",
};

export function DepartmentsPage() {
  const { departments, zones, cameras, workers, settings, addDepartment, updateDepartment, deleteDepartment } =
    useSafetyData();

  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | SafetyStatus>("all");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingDept, setEditingDept] = useState<Department | null>(null);
  const [viewingDept, setViewingDept] = useState<Department | null>(null);
  const [form, setForm] = useState<DeptFormState>(EMPTY_FORM);
  const [formError, setFormError] = useState<string | null>(null);

  const enriched = useMemo(
    () =>
      departments.map((dept) => {
        const deptZones = zones.filter((z) => z.departmentId === dept.id);
        const deptCameras = cameras.filter((c) => c.departmentId === dept.id);
        const deptWorkers = workers.filter((w) => w.departmentId === dept.id);
        return {
          dept,
          zones: deptZones,
          cameras: deptCameras,
          workers: deptWorkers,
          onlineCameras: deptCameras.filter((c) => c.status === "online").length,
          offlineCameras: deptCameras.filter((c) => c.status === "offline").length,
          standbyCameras: deptCameras.filter((c) => c.status === "maintenance").length,
        };
      }),
    [departments, zones, cameras, workers],
  );

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return enriched.filter(({ dept }) => {
      if (statusFilter !== "all" && dept.safetyStatus !== statusFilter) return false;
      if (!q) return true;
      return (
        dept.name.toLowerCase().includes(q) ||
        dept.code.toLowerCase().includes(q) ||
        dept.manager.toLowerCase().includes(q)
      );
    });
  }, [enriched, searchQuery, statusFilter]);

  const openAdd = () => {
    setEditingDept(null);
    setForm({
      ...EMPTY_FORM,
      code: `DEPT-0${departments.length + 1}`,
    });
    setFormError(null);
    setDialogOpen(true);
  };

  const openEdit = (dept: Department) => {
    setEditingDept(dept);
    setForm({
      code: dept.code,
      name: dept.name,
      manager: dept.manager,
      description: dept.description,
      safetyScore: dept.safetyScore,
      safetyStatus: dept.safetyStatus,
    });
    setFormError(null);
    setDialogOpen(true);
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!form.name.trim() || !form.code.trim()) {
      setFormError("Department name and ID are required.");
      return;
    }
    const clampedScore = Math.max(0, Math.min(100, Number(form.safetyScore) || 0));
    try {
      if (editingDept) {
        await updateDepartment(editingDept.id, {
          ...form,
          name: form.name.trim(),
          code: form.code.trim().toUpperCase(),
          manager: form.manager.trim() || "Unassigned",
          safetyScore: clampedScore,
        });
      } else {
        await addDepartment({
          ...form,
          name: form.name.trim(),
          code: form.code.trim().toUpperCase(),
          manager: form.manager.trim() || "Unassigned",
          safetyScore: clampedScore,
        });
      }
      setDialogOpen(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to save department.");
    }
  };

  const handleDeleteDept = async (dept: Department) => {
    try {
      await deleteDepartment(dept.id);
      setViewingDept(null);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Cannot delete department.");
      window.alert(err instanceof Error ? err.message : "Cannot delete department.");
    }
  };

  const selectedDetail = viewingDept
    ? enriched.find((item) => item.dept.id === viewingDept.id) ?? null
    : null;

  return (
    <div className="space-y-5">
      {settings.showDemoBanner && <DemoDataBanner />}

      <PageHeader
        title="Departments"
        description="Manage plant departments. New departments appear dynamically in Live Monitoring, Workers, and Zones."
        badgeText={`${departments.length} Departments`}
        actions={
          <Button onClick={openAdd}>
            <Plus className="h-4 w-4" />
            Add Department
          </Button>
        }
      />

      {/* Search & Filter Bar */}
      <Card className="p-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative flex-1 max-w-sm">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#8693ab]" />
            <Input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search department name, ID, or lead..."
              className="pl-9"
            />
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {(["all", "safe", "warning", "critical", "emergency"] as const).map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setStatusFilter(st)}
                className={cn(
                  "rounded-full px-3 py-1 text-xs font-medium capitalize transition-colors cursor-pointer",
                  statusFilter === st
                    ? "bg-[#209F9A] text-white"
                    : "bg-[#F4F8F9] text-[#202B46] hover:bg-[#DDF6F8]",
                )}
              >
                {st}
              </button>
            ))}
          </div>
        </div>
      </Card>

      {filtered.length === 0 ? (
        <EmptyState
          title="No departments match your filters"
          description="Clear your search query or add a new department to organize safety zones and cameras."
          actionLabel="Clear Filters"
          onAction={() => {
            setSearchQuery("");
            setStatusFilter("all");
          }}
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {filtered.map(({ dept, zones: dz, cameras: dc, workers: dw, onlineCameras, offlineCameras }) => (
            <Card key={dept.id} className="flex flex-col justify-between overflow-hidden">
              <CardContent className="p-5 space-y-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-start gap-3 min-w-0">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-[#DDF6F8] text-[#209F9A]">
                      <Building2 className="h-5 w-5" />
                    </div>
                    <div className="min-w-0">
                      <p className="text-[11px] font-semibold text-[#18827E]">{dept.code}</p>
                      <h2 className="truncate text-base font-bold text-[#202B46]">{dept.name}</h2>
                      <p className="text-xs text-muted-foreground truncate">Lead: {dept.manager}</p>
                    </div>
                  </div>
                  <SafetyStatusBadge status={dept.safetyStatus} />
                </div>

                <p className="text-xs text-muted-foreground line-clamp-2">{dept.description}</p>

                {/* Metrics Grid */}
                <div className="grid grid-cols-3 gap-2 rounded-xl bg-[#F4F8F9] p-3 text-center">
                  <div>
                    <p className="flex items-center justify-center gap-1 text-[11px] text-muted-foreground">
                      <Users className="h-3 w-3" /> Workers
                    </p>
                    <p className="mt-0.5 text-base font-bold text-[#202B46] tabular-nums">
                      {dw.length}
                    </p>
                  </div>
                  <div>
                    <p className="flex items-center justify-center gap-1 text-[11px] text-muted-foreground">
                      <MapPin className="h-3 w-3" /> Zones
                    </p>
                    <p className="mt-0.5 text-base font-bold text-[#202B46] tabular-nums">
                      {dz.length}
                    </p>
                  </div>
                  <div>
                    <p className="flex items-center justify-center gap-1 text-[11px] text-muted-foreground">
                      <Camera className="h-3 w-3" /> Cameras
                    </p>
                    <p className="mt-0.5 text-base font-bold text-[#202B46] tabular-nums">
                      {dc.length}
                    </p>
                  </div>
                </div>

                {/* Camera Online / Offline */}
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-1.5">
                    <span className="rounded-full bg-[#DDF6F8] px-2.5 py-0.5 text-[11px] font-medium text-[#18827E] tabular-nums">
                      {onlineCameras} Online
                    </span>
                    <span className="rounded-full bg-[#feecec] px-2.5 py-0.5 text-[11px] font-medium text-[#c93b3b] tabular-nums">
                      {offlineCameras} Offline
                    </span>
                  </div>
                  <span className="text-xs font-bold text-[#202B46] tabular-nums">
                    Score: {dept.safetyScore}%
                  </span>
                </div>

                <div className="h-2 w-full rounded-full bg-[#e6eff1] overflow-hidden">
                  <div
                    className={cn(
                      "h-full rounded-full transition-all",
                      dept.safetyScore >= 90
                        ? "bg-[#209F9A]"
                        : dept.safetyScore >= 80
                          ? "bg-[#F5D96B]"
                          : "bg-safety-critical",
                    )}
                    style={{ width: `${dept.safetyScore}%` }}
                  />
                </div>

                <div className="flex items-center justify-between gap-2 pt-1">
                  <Button
                    variant="outline"
                    size="sm"
                    className="flex-1"
                    onClick={() => setViewingDept(dept)}
                  >
                    <Eye className="h-3.5 w-3.5" />
                    Details
                  </Button>
                  <Button
                    variant="cyan"
                    size="sm"
                    className="flex-1"
                    onClick={() => openEdit(dept)}
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                    Edit
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Add / Edit Department Modal */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editingDept ? "Edit Department" : "Add Department"}</DialogTitle>
            <DialogDescription>
              Persists department code, name, and description to the backend database. Safety score and status are calculated automatically from active incidents.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleSubmit} className="space-y-4 px-6 py-4">
            {formError && (
              <div className="rounded-xl bg-safety-emergency-bg px-3 py-2 text-xs text-safety-emergency">
                {formError}
              </div>
            )}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="dept-code">Department ID *</Label>
                <Input
                  id="dept-code"
                  value={form.code}
                  onChange={(e) => setForm((f) => ({ ...f, code: e.target.value }))}
                  placeholder="DEPT-06"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="dept-name">Department Name *</Label>
                <Input
                  id="dept-name"
                  value={form.name}
                  onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                  placeholder="e.g. Packaging"
                />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="dept-manager">Safety Lead / Manager</Label>
              <Input
                id="dept-manager"
                value={form.manager}
                onChange={(e) => setForm((f) => ({ ...f, manager: e.target.value }))}
                placeholder="e.g. Ravi Kumar"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="dept-desc">Description</Label>
              <textarea
                id="dept-desc"
                rows={2}
                value={form.description}
                onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
                placeholder="Brief summary of operations and hazards..."
                className="w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 py-2 text-sm text-[#202B46] focus:border-[#209F9A] focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#209F9A]/20"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="dept-score">Sample Safety Score (%)</Label>
                <Input
                  id="dept-score"
                  type="number"
                  min={0}
                  max={100}
                  value={form.safetyScore}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, safetyScore: Number(e.target.value) }))
                  }
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="dept-status">Safety Status</Label>
                <select
                  id="dept-status"
                  value={form.safetyStatus}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, safetyStatus: e.target.value as SafetyStatus }))
                  }
                  className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-sm text-[#202B46] focus:border-[#209F9A] focus:bg-white focus:outline-none"
                >
                  <option value="safe">Safe</option>
                  <option value="warning">Warning</option>
                  <option value="critical">Critical</option>
                  <option value="emergency">Emergency</option>
                </select>
              </div>
            </div>
            <DialogFooter className="px-0 pb-0 pt-2 bg-transparent border-0">
              <Button type="button" variant="outline" onClick={() => setDialogOpen(false)}>
                Cancel
              </Button>
              <Button type="submit">
                {editingDept ? "Save Changes" : "Create Department"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Department Details Drawer */}
      <Sheet
        open={selectedDetail !== null}
        onOpenChange={(open) => {
          if (!open) setViewingDept(null);
        }}
      >
        <SheetContent side="right" className="w-full max-w-md p-0 rounded-l-2xl">
          {selectedDetail && (
            <>
              <SheetHeader>
                <div className="flex items-center gap-2 mb-1">
                  <span className="rounded-full bg-[#DDF6F8] px-2.5 py-0.5 text-[11px] font-semibold text-[#18827E]">
                    {selectedDetail.dept.code}
                  </span>
                  <SafetyStatusBadge status={selectedDetail.dept.safetyStatus} />
                </div>
                <SheetTitle className="text-[#202B46]">{selectedDetail.dept.name}</SheetTitle>
                <SheetDescription>Lead: {selectedDetail.dept.manager}</SheetDescription>
              </SheetHeader>
              <div className="flex-1 overflow-y-auto p-6 space-y-5 text-sm">
                <p className="text-xs leading-relaxed text-muted-foreground">
                  {selectedDetail.dept.description}
                </p>

                <div className="grid grid-cols-3 gap-2 rounded-xl bg-[#F4F8F9] p-3 text-center">
                  <div>
                    <p className="text-[11px] text-muted-foreground">Score</p>
                    <p className="text-lg font-bold text-[#202B46] tabular-nums">
                      {selectedDetail.dept.safetyScore}%
                    </p>
                  </div>
                  <div>
                    <p className="text-[11px] text-muted-foreground">Zones</p>
                    <p className="text-lg font-bold text-[#202B46] tabular-nums">
                      {selectedDetail.zones.length}
                    </p>
                  </div>
                  <div>
                    <p className="text-[11px] text-muted-foreground">Cameras</p>
                    <p className="text-lg font-bold text-[#202B46] tabular-nums">
                      {selectedDetail.cameras.length}
                    </p>
                  </div>
                </div>

                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-2">
                    Assigned Zones ({selectedDetail.zones.length})
                  </h3>
                  {selectedDetail.zones.length === 0 ? (
                    <p className="text-xs text-muted-foreground rounded-xl bg-[#F4F8F9] p-3">
                      No zones configured yet. Add one on the Safety Zones page.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {selectedDetail.zones.map((z) => (
                        <div
                          key={z.id}
                          className="flex items-center justify-between rounded-xl border border-[#edf3f5] p-3"
                        >
                          <div>
                            <p className="text-xs font-semibold text-[#202B46]">{z.name}</p>
                            <p className="text-[11px] text-muted-foreground">
                              {z.code} · {z.riskLevel} Risk
                            </p>
                          </div>
                          <SafetyStatusBadge status={z.status} />
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-2">
                    Associated Cameras ({selectedDetail.cameras.length})
                  </h3>
                  {selectedDetail.cameras.length === 0 ? (
                    <p className="text-xs text-muted-foreground rounded-xl bg-[#F4F8F9] p-3">
                      No cameras assigned yet.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {selectedDetail.cameras.map((c) => (
                        <div
                          key={c.id}
                          className="flex items-center justify-between rounded-xl border border-[#edf3f5] p-3"
                        >
                          <div>
                            <p className="text-xs font-semibold text-[#202B46]">{c.code}</p>
                            <p className="text-[11px] text-muted-foreground">{c.zoneName}</p>
                          </div>
                          <CameraStatusBadge status={c.status} short />
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="flex gap-2">
                  <Button asChild className="flex-1">
                    <Link to="/live-monitoring">
                      <Video className="h-4 w-4" />
                      Open Cameras
                    </Link>
                  </Button>
                  <Button
                    variant="destructive"
                    onClick={() => void handleDeleteDept(selectedDetail.dept)}
                  >
                    Delete
                  </Button>
                </div>
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>
    </div>
  );
}
