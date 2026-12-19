import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type {
  CameraStatus,
  IncidentStatus,
  SafetyStatus,
  VerificationStatus,
} from "@/types/safety";

const SAFETY_META: Record<
  SafetyStatus,
  { label: string; dotClass: string; badgeVariant: SafetyStatus }
> = {
  safe: { label: "Safe", dotClass: "bg-safety-safe", badgeVariant: "safe" },
  warning: { label: "Warning", dotClass: "bg-[#d9a406]", badgeVariant: "warning" },
  critical: { label: "Critical", dotClass: "bg-safety-critical", badgeVariant: "critical" },
  emergency: { label: "Emergency", dotClass: "bg-safety-emergency", badgeVariant: "emergency" },
};

export function SafetyStatusBadge({
  status,
  className,
}: {
  status: SafetyStatus;
  className?: string;
}) {
  const meta = SAFETY_META[status];
  return (
    <Badge variant={meta.badgeVariant} className={className}>
      <span className={cn("h-1.5 w-1.5 rounded-full", meta.dotClass)} />
      {meta.label}
    </Badge>
  );
}

const INCIDENT_STATUS_META: Record<IncidentStatus, { label: string; className: string }> = {
  open: { label: "Open", className: "bg-safety-emergency-bg text-safety-emergency border-transparent" },
  acknowledged: {
    label: "Acknowledged",
    className: "bg-safety-warning-bg text-safety-warning border-transparent",
  },
  investigating: {
    label: "Investigating",
    className: "bg-[#DDF6F8] text-[#18827E] border-transparent",
  },
  resolved: {
    label: "Resolved",
    className: "bg-safety-safe-bg text-safety-safe border-transparent",
  },
  dismissed: {
    label: "Dismissed",
    className: "bg-[#F4F8F9] text-muted-foreground border-transparent",
  },
};

export function IncidentStatusBadge({
  status,
  className,
}: {
  status: IncidentStatus;
  className?: string;
}) {
  const meta = INCIDENT_STATUS_META[status];
  return (
    <Badge variant="outline" className={cn(meta.className, className)}>
      {meta.label}
    </Badge>
  );
}

const CAMERA_STATUS_META: Record<
  CameraStatus,
  { label: string; dotClass: string; className: string }
> = {
  online: {
    label: "Online (DB Slot)",
    dotClass: "bg-[#209F9A]",
    className: "bg-[#DDF6F8] text-[#18827E]",
  },
  maintenance: {
    label: "Maintenance",
    dotClass: "bg-[#d9a406]",
    className: "bg-[#fef7db] text-[#8a6105]",
  },
  offline: {
    label: "Offline",
    dotClass: "bg-[#c93b3b]",
    className: "bg-[#feecec] text-[#c93b3b]",
  },
};

export function CameraStatusBadge({
  status,
  short = false,
}: {
  status: CameraStatus;
  short?: boolean;
}) {
  const meta = CAMERA_STATUS_META[status];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium whitespace-nowrap",
        meta.className,
      )}
    >
      <span className={cn("h-1.5 w-1.5 rounded-full", meta.dotClass)} />
      {short ? status.charAt(0).toUpperCase() + status.slice(1) : meta.label}
    </span>
  );
}

const VERIFY_META: Record<VerificationStatus, { label: string; className: string }> = {
  verified: { label: "Verified", className: "bg-[#DDF6F8] text-[#18827E]" },
  pending: { label: "Pending", className: "bg-[#fef7db] text-[#8a6105]" },
  expired: { label: "Renewal Due", className: "bg-[#feecec] text-[#c93b3b]" },
};

export function VerificationBadge({ status }: { status: VerificationStatus }) {
  const meta = VERIFY_META[status];
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium whitespace-nowrap",
        meta.className,
      )}
    >
      {meta.label}
    </span>
  );
}
