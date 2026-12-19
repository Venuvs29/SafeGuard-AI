import { useMemo, useState, type FormEvent } from "react";
import { Edit3, Eye, Plus, Search } from "lucide-react";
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { DemoDataBanner } from "@/components/shared/DemoDataBanner";
import { PageHeader } from "@/components/shared/PageHeader";
import { QrBadgePlaceholder } from "@/components/shared/QrBadgePlaceholder";
import { EmptyState } from "@/components/shared/StateFeedback";
import { SafetyStatusBadge, VerificationBadge } from "@/components/shared/StatusBadge";
import { useSafetyData } from "@/context/SafetyDataContext";
import { ALL_PPE_OPTIONS } from "@/data/mockData";
import { cn } from "@/lib/utils";
import type { PpeItem, SafetyStatus, VerificationStatus, Worker } from "@/types/safety";

interface WorkerFormState {
  employeeCode: string;
  name: string;
  role: string;
  departmentId: string;
  zoneId: string;
  assignedTask: string;
  requiredPpe: PpeItem[];
  verificationStatus: VerificationStatus;
  currentStatus: SafetyStatus;
  shift: "Morning" | "Afternoon" | "Night";
  safetyScore: number;
}

export function WorkerManagementPage() {
  const { departments, zones, workers, tasks, settings, addWorker, updateWorker, deleteWorker } = useSafetyData();

  const [searchQuery, setSearchQuery] = useState("");
  const [deptFilter, setDeptFilter] = useState("all");
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingWorker, setEditingWorker] = useState<Worker | null>(null);
  const [viewingWorker, setViewingWorker] = useState<Worker | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const defaultDeptId = departments[0]?.id ?? "";
  const defaultZoneId = zones.find((z) => z.departmentId === defaultDeptId)?.id ?? zones[0]?.id ?? "";

  const [form, setForm] = useState<WorkerFormState>({
    employeeCode: "",
    name: "",
    role: "",
    departmentId: defaultDeptId,
    zoneId: defaultZoneId,
    assignedTask: "",
    requiredPpe: ["Hard Hat", "Safety Vest", "Steel-Toe Boots"],
    verificationStatus: "verified",
    currentStatus: "safe",
    shift: "Morning",
    safetyScore: 92,
  });

  const filteredWorkers = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return workers.filter((w) => {
      if (deptFilter !== "all" && w.departmentId !== deptFilter) return false;
      if (!q) return true;
      return (
        w.name.toLowerCase().includes(q) ||
        w.employeeCode.toLowerCase().includes(q) ||
        w.departmentName.toLowerCase().includes(q) ||
        w.zoneName.toLowerCase().includes(q) ||
        w.assignedTask.toLowerCase().includes(q)
      );
    });
  }, [workers, searchQuery, deptFilter]);

  const zonesForFormDept = useMemo(
    () => zones.filter((z) => z.departmentId === form.departmentId),
    [zones, form.departmentId],
  );

  const openAdd = () => {
    setEditingWorker(null);
    const dId = departments[0]?.id ?? "";
    const zId = zones.find((z) => z.departmentId === dId)?.id ?? "";
    setForm({
      employeeCode: `WRK-${1210 + workers.length}`,
      name: "",
      role: "",
      departmentId: dId,
      zoneId: zId,
      assignedTask: "",
      requiredPpe: ["Hard Hat", "Safety Vest", "Steel-Toe Boots"],
      verificationStatus: "pending",
      currentStatus: "safe",
      shift: "Morning",
      safetyScore: 90,
    });
    setFormError(null);
    setDialogOpen(true);
  };

  const openEdit = (worker: Worker) => {
    setEditingWorker(worker);
    setForm({
      employeeCode: worker.employeeCode,
      name: worker.name,
      role: worker.role,
      departmentId: worker.departmentId,
      zoneId: worker.zoneId,
      assignedTask: worker.assignedTask,
      requiredPpe: worker.requiredPpe,
      verificationStatus: worker.verificationStatus,
      currentStatus: worker.currentStatus,
      shift: worker.shift,
      safetyScore: worker.safetyScore,
    });
    setFormError(null);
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

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!form.name.trim() || !form.employeeCode.trim() || !form.assignedTask.trim()) {
      setFormError("Worker ID, Name, and Assigned Task are required.");
      return;
    }
    const dept = departments.find((d) => d.id === form.departmentId);
    const zone = zones.find((z) => z.id === form.zoneId);
    const matchedTask = tasks.find(
      (t) => t.departmentId === form.departmentId && t.name.toLowerCase() === form.assignedTask.trim().toLowerCase(),
    );
    const payload = {
      employeeCode: form.employeeCode.trim().toUpperCase(),
      name: form.name.trim(),
      role: form.role.trim() || "Plant Associate",
      departmentId: form.departmentId,
      departmentName: dept?.name ?? "Unassigned",
      zoneId: form.zoneId,
      zoneName: zone?.name ?? "Unassigned Zone",
      taskId: matchedTask?.id ?? null,
      assignedTask: form.assignedTask.trim(),
      requiredPpe: form.requiredPpe,
      verificationStatus: form.verificationStatus,
      currentStatus: form.currentStatus,
      shift: form.shift,
      safetyScore: Math.max(0, Math.min(100, Number(form.safetyScore) || 0)),
    };
    try {
      if (editingWorker) {
        await updateWorker(editingWorker.id, payload);
      } else {
        await addWorker(payload);
      }
      setDialogOpen(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to save worker.");
    }
  };

  return (
    <div className="space-y-5">
      {settings.showDemoBanner && <DemoDataBanner />}

      <PageHeader
        title="Worker Management"
        description="Manage worker assignments, required PPE checklists, QR ID placeholders, and verification status."
        badgeText={`${workers.length} Workers`}
        actions={
          <Button onClick={openAdd}>
            <Plus className="h-4 w-4" />
            Add Worker
          </Button>
        }
      />

      {/* Search & Filter */}
      <Card className="p-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative flex-1 max-w-sm">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#8693ab]" />
            <Input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search worker ID, name, zone, or task..."
              className="pl-9"
            />
          </div>
          <select
            value={deptFilter}
            onChange={(e) => setDeptFilter(e.target.value)}
            aria-label="Filter workers by department"
            className="h-9 rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-xs text-[#202B46] focus:border-[#209F9A] focus:bg-white focus:outline-none"
          >
            <option value="all">All Departments</option>
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </div>
      </Card>

      {filteredWorkers.length === 0 ? (
        <EmptyState
          title="No workers found"
          description="Try clearing your filters or register a new sample worker."
          actionLabel="Clear Filters"
          onAction={() => {
            setSearchQuery("");
            setDeptFilter("all");
          }}
        />
      ) : (
        <Card className="overflow-hidden">
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Worker</TableHead>
                  <TableHead>Department &amp; Zone</TableHead>
                  <TableHead className="hidden lg:table-cell">Assigned Task</TableHead>
                  <TableHead className="hidden xl:table-cell">Required PPE</TableHead>
                  <TableHead>QR ID</TableHead>
                  <TableHead>Verification</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredWorkers.map((worker) => (
                  <TableRow key={worker.id}>
                    <TableCell className="whitespace-nowrap">
                      <p className="font-semibold text-[#202B46]">{worker.name}</p>
                      <p className="text-[11px] text-muted-foreground">
                        {worker.employeeCode} · {worker.shift}
                      </p>
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      <p className="text-xs font-medium text-[#202B46]">{worker.departmentName}</p>
                      <p className="text-[11px] text-muted-foreground">{worker.zoneName}</p>
                    </TableCell>
                    <TableCell className="hidden lg:table-cell text-xs text-muted-foreground max-w-[180px] truncate">
                      {worker.assignedTask}
                    </TableCell>
                    <TableCell className="hidden xl:table-cell">
                      <div className="flex flex-wrap gap-1 max-w-[200px]">
                        {worker.requiredPpe.slice(0, 2).map((ppe) => (
                          <Badge key={ppe} variant="teal" className="text-[10px] px-2 py-0">
                            {ppe}
                          </Badge>
                        ))}
                        {worker.requiredPpe.length > 2 && (
                          <Badge variant="secondary" className="text-[10px] px-2 py-0">
                            +{worker.requiredPpe.length - 2}
                          </Badge>
                        )}
                      </div>
                    </TableCell>
                    <TableCell>
                      <div className="flex items-center gap-2">
                        <QrBadgePlaceholder code={worker.qrCodeId} size="sm" />
                        <span className="hidden sm:inline text-[10px] font-medium text-muted-foreground">
                          {worker.qrCodeId}
                        </span>
                      </div>
                    </TableCell>
                    <TableCell>
                      <VerificationBadge status={worker.verificationStatus} />
                    </TableCell>
                    <TableCell>
                      <SafetyStatusBadge status={worker.currentStatus} />
                    </TableCell>
                    <TableCell className="text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1">
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-8 w-8"
                          onClick={() => setViewingWorker(worker)}
                          aria-label={`View ${worker.name}`}
                        >
                          <Eye className="h-4 w-4 text-[#209F9A]" />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-8 w-8"
                          onClick={() => openEdit(worker)}
                          aria-label={`Edit ${worker.name}`}
                        >
                          <Edit3 className="h-4 w-4 text-[#202B46]" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {/* Add / Edit Worker Modal */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-w-xl">
          <DialogHeader>
            <DialogTitle>{editingWorker ? "Edit Worker" : "Add Worker"}</DialogTitle>
            <DialogDescription>
              Persists worker code, name, department, zone, assigned task, and verification status to the backend database. Safety score and required PPE derive from zone/task policies and active incidents.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleSubmit} className="space-y-4 overflow-y-auto px-6 py-4">
            {formError && (
              <div className="rounded-xl bg-safety-emergency-bg px-3 py-2 text-xs text-safety-emergency">
                {formError}
              </div>
            )}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="wrk-code">Worker ID *</Label>
                <Input
                  id="wrk-code"
                  value={form.employeeCode}
                  onChange={(e) => setForm((f) => ({ ...f, employeeCode: e.target.value }))}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wrk-name">Full Name *</Label>
                <Input
                  id="wrk-name"
                  value={form.name}
                  onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                  placeholder="e.g. Kiran Joshi"
                />
              </div>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="wrk-dept">Department</Label>
                <select
                  id="wrk-dept"
                  value={form.departmentId}
                  onChange={(e) => {
                    const nextDept = e.target.value;
                    const firstZone = zones.find((z) => z.departmentId === nextDept)?.id ?? "";
                    setForm((f) => ({ ...f, departmentId: nextDept, zoneId: firstZone }));
                  }}
                  className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-sm text-[#202B46]"
                >
                  {departments.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wrk-zone">Assigned Zone</Label>
                <select
                  id="wrk-zone"
                  value={form.zoneId}
                  onChange={(e) => setForm((f) => ({ ...f, zoneId: e.target.value }))}
                  className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-sm text-[#202B46]"
                >
                  {zonesForFormDept.length === 0 ? (
                    <option value="">No zones in department</option>
                  ) : (
                    zonesForFormDept.map((z) => (
                      <option key={z.id} value={z.id}>
                        {z.name}
                      </option>
                    ))
                  )}
                </select>
              </div>
            </div>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="wrk-task">Assigned Task *</Label>
                <Input
                  id="wrk-task"
                  value={form.assignedTask}
                  onChange={(e) => setForm((f) => ({ ...f, assignedTask: e.target.value }))}
                  placeholder="e.g. Press Inspection"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wrk-role">Role</Label>
                <Input
                  id="wrk-role"
                  value={form.role}
                  onChange={(e) => setForm((f) => ({ ...f, role: e.target.value }))}
                  placeholder="e.g. Machine Operator"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="wrk-shift">Shift</Label>
                <select
                  id="wrk-shift"
                  value={form.shift}
                  onChange={(e) =>
                    setForm((f) => ({
                      ...f,
                      shift: e.target.value as "Morning" | "Afternoon" | "Night",
                    }))
                  }
                  className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-xs text-[#202B46]"
                >
                  <option value="Morning">Morning</option>
                  <option value="Afternoon">Afternoon</option>
                  <option value="Night">Night</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wrk-verify">Verification</Label>
                <select
                  id="wrk-verify"
                  value={form.verificationStatus}
                  onChange={(e) =>
                    setForm((f) => ({
                      ...f,
                      verificationStatus: e.target.value as VerificationStatus,
                    }))
                  }
                  className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-xs text-[#202B46]"
                >
                  <option value="verified">Verified</option>
                  <option value="pending">Pending</option>
                  <option value="expired">Renewal Due</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="wrk-status">Safety Status</Label>
                <select
                  id="wrk-status"
                  value={form.currentStatus}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, currentStatus: e.target.value as SafetyStatus }))
                  }
                  className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-xs text-[#202B46]"
                >
                  <option value="safe">Safe</option>
                  <option value="warning">Warning</option>
                  <option value="critical">Critical</option>
                  <option value="emergency">Emergency</option>
                </select>
              </div>
            </div>
            <div className="space-y-2">
              <Label>Required PPE</Label>
              <div className="flex flex-wrap gap-2">
                {ALL_PPE_OPTIONS.map((item) => {
                  const selected = form.requiredPpe.includes(item);
                  return (
                    <button
                      key={item}
                      type="button"
                      onClick={() => togglePpe(item)}
                      className={cn(
                        "rounded-full px-3 py-1 text-xs font-medium transition-colors cursor-pointer",
                        selected
                          ? "bg-[#209F9A] text-white"
                          : "bg-[#F4F8F9] text-[#202B46] hover:bg-[#DDF6F8]",
                      )}
                    >
                      {item}
                    </button>
                  );
                })}
              </div>
            </div>
            <DialogFooter className="px-0 pb-0 pt-2 bg-transparent border-0">
              <Button type="button" variant="outline" onClick={() => setDialogOpen(false)}>
                Cancel
              </Button>
              <Button type="submit">{editingWorker ? "Save Changes" : "Add Worker"}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Worker Details Drawer */}
      <Sheet
        open={viewingWorker !== null}
        onOpenChange={(open) => {
          if (!open) setViewingWorker(null);
        }}
      >
        <SheetContent side="right" className="w-full max-w-md p-0 rounded-l-2xl">
          {viewingWorker && (
            <>
              <SheetHeader>
                <div className="flex items-center gap-2 mb-1">
                  <Badge variant="teal">{viewingWorker.employeeCode}</Badge>
                  <VerificationBadge status={viewingWorker.verificationStatus} />
                </div>
                <SheetTitle>{viewingWorker.name}</SheetTitle>
                <SheetDescription>{viewingWorker.role}</SheetDescription>
              </SheetHeader>
              <div className="flex-1 overflow-y-auto p-6 space-y-5 text-sm">
                <div className="flex flex-col items-center rounded-2xl bg-[#DDF6F8]/50 p-5 text-center">
                  <QrBadgePlaceholder code={viewingWorker.qrCodeId} size="lg" />
                  <p className="mt-3 text-xs font-bold text-[#202B46]">{viewingWorker.qrCodeId}</p>
                  <p className="text-[11px] text-muted-foreground">
                    QR Identification Placeholder (not a live backend pass)
                  </p>
                </div>

                <div className="grid grid-cols-2 gap-3 rounded-xl bg-[#F4F8F9] p-4 text-xs">
                  <div>
                    <p className="text-muted-foreground">Department</p>
                    <p className="font-semibold text-[#202B46]">{viewingWorker.departmentName}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Assigned Zone</p>
                    <p className="font-semibold text-[#202B46]">{viewingWorker.zoneName}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Assigned Task</p>
                    <p className="font-semibold text-[#202B46]">{viewingWorker.assignedTask}</p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Shift / Score</p>
                    <p className="font-semibold text-[#202B46] tabular-nums">
                      {viewingWorker.shift} · {viewingWorker.safetyScore}%
                    </p>
                  </div>
                </div>

                <div>
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-2">
                    Required PPE
                  </h4>
                  <div className="flex flex-wrap gap-1.5">
                    {viewingWorker.requiredPpe.map((ppe) => (
                      <Badge key={ppe} variant="teal">
                        {ppe}
                      </Badge>
                    ))}
                  </div>
                </div>

                <div className="flex gap-2">
                  <Button
                    className="flex-1"
                    onClick={() => {
                      const target = viewingWorker;
                      setViewingWorker(null);
                      openEdit(target);
                    }}
                  >
                    <Edit3 className="h-4 w-4" />
                    Edit Worker
                  </Button>
                  <Button
                    variant="destructive"
                    onClick={() => {
                      void deleteWorker(viewingWorker.id);
                      setViewingWorker(null);
                    }}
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
