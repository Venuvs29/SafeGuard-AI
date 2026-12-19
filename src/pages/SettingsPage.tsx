import { useEffect, useRef, useState } from "react";
import { CheckCircle2, RotateCcw, Save } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { PageHeader } from "@/components/shared/PageHeader";
import { useSafetyData } from "@/context/SafetyDataContext";
import { api } from "@/services/api";

interface LiveReadiness {
  yoloLoaded: boolean;
  yoloPath: string;
  ppeStatus: "loaded" | "pending" | "unavailable" | "unknown";
  activitiesSupported: string[];
  activitiesUnavailable: number;
}

export function SettingsPage() {
  const { settings, updateSettings, resetDemoData, isBackendConnected, backendHealth } = useSafetyData();
  const [notice, setNotice] = useState<string | null>(null);
  const [readinessError, setReadinessError] = useState<string | null>(null);
  const noticeTimerRef = useRef<number | null>(null);
  const [readiness, setReadiness] = useState<LiveReadiness>({
    yoloLoaded: false,
    yoloPath: "yolov8n.pt",
    ppeStatus: "unknown",
    activitiesSupported: [],
    activitiesUnavailable: 0,
  });

  useEffect(() => {
    let active = true;
    const check = async () => {
      try {
        const [yolo, ppe, act] = await Promise.all([
          api.modelInfo(false),
          api.ppeHealth(),
          api.activityStatus(false),
        ]);
        if (!active) return;
        setReadiness({
          yoloLoaded: Boolean(yolo.loaded),
          yoloPath: yolo.model_path || "yolov8n.pt",
          ppeStatus: ppe.status,
          activitiesSupported: act.supported_activities.map((a) => a.display_name),
          activitiesUnavailable: act.unavailable_activities.length,
        });
        setReadinessError(null);
      } catch (err) {
        if (!active) return;
        setReadinessError(err instanceof Error ? err.message : "Could not check AI module readiness.");
      }
    };
    void check();
    return () => {
      active = false;
      if (noticeTimerRef.current !== null) window.clearTimeout(noticeTimerRef.current);
    };
  }, []);

  const flash = (msg: string) => {
    setNotice(msg);
    if (noticeTimerRef.current !== null) window.clearTimeout(noticeTimerRef.current);
    noticeTimerRef.current = window.setTimeout(() => setNotice(null), 2600);
  };

  const integrationRows = [
    {
      name: "Python FastAPI Backend",
      status: isBackendConnected ? "Connected" : "Offline",
      variant: isBackendConnected ? "safe" : "critical",
    },
    {
      name: "SQLite + SQLAlchemy Database",
      status: backendHealth?.database === "connected" ? "Connected" : "Offline",
      variant: backendHealth?.database === "connected" ? "safe" : "critical",
    },
    {
      name: `YOLOv8 + ByteTrack (${readiness.yoloPath})`,
      status: isBackendConnected ? (readiness.yoloLoaded ? "Loaded" : "Ready (Lazy Load)") : "Offline",
      variant: isBackendConnected ? "safe" : "critical",
    },
    {
      name: "Custom PPE Model (Helmet / Vest)",
      status:
        readiness.ppeStatus === "loaded"
          ? "Loaded"
          : readiness.ppeStatus === "pending"
            ? "Pending Weights"
            : "Unavailable",
      variant: readiness.ppeStatus === "loaded" ? "safe" : "yellow",
    },
    {
      name: "Safety Zones & Unsafe Activities",
      status: isBackendConnected ? "Integrated" : "Offline",
      variant: isBackendConnected ? "safe" : "critical",
    },
    {
      name: "Reports & Analytics (CSV / XLSX / PDF)",
      status: isBackendConnected ? "Integrated" : "Offline",
      variant: isBackendConnected ? "safe" : "critical",
    },
    {
      name: "Fall / Fire / Smoke / Machinery Models",
      status: "Unavailable",
      variant: "yellow",
    },
    {
      name: "SMS / Email / WhatsApp / Push Alerts",
      status: "Not Implemented",
      variant: "yellow",
    },
    {
      name: "LLM Contextual Safety Assistant",
      status: "Not Implemented",
      variant: "yellow",
    },
  ] as const;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Settings"
        description="Facility display preferences, local UI controls, and live backend/AI integration readiness."
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              resetDemoData();
              flash("Local UI preferences reset to defaults.");
            }}
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset Local Preferences
          </Button>
        }
      />

      {notice && (
        <div className="flex items-center gap-2 rounded-2xl bg-safety-safe-bg px-4 py-2.5 text-xs font-medium text-safety-safe">
          <CheckCircle2 className="h-4 w-4" />
          {notice}
        </div>
      )}

      {readinessError && (
        <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
          AI readiness check failed: {readinessError}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader className="border-b border-[#edf3f5] pb-3">
            <CardTitle className="text-base">Facility Profile</CardTitle>
            <CardDescription>Displayed in the workspace footer and header</CardDescription>
          </CardHeader>
          <CardContent className="p-5 space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="set-facility">Facility Name</Label>
              <Input
                id="set-facility"
                value={settings.facilityName}
                onChange={(e) => updateSettings({ facilityName: e.target.value })}
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="set-code">Plant Code</Label>
                <Input
                  id="set-code"
                  value={settings.plantCode}
                  onChange={(e) => updateSettings({ plantCode: e.target.value })}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="set-shift">Default Shift</Label>
                <select
                  id="set-shift"
                  value={settings.defaultShift}
                  onChange={(e) =>
                    updateSettings({
                      defaultShift: e.target.value as "Morning" | "Afternoon" | "Night",
                    })
                  }
                  className="h-9 w-full rounded-xl border border-[#dce8eb] bg-[#F4F8F9]/60 px-3 text-sm text-[#202B46]"
                >
                  <option value="Morning">Morning</option>
                  <option value="Afternoon">Afternoon</option>
                  <option value="Night">Night</option>
                </select>
              </div>
            </div>
            <Button onClick={() => flash("Facility preferences saved locally.")}>
              <Save className="h-4 w-4" />
              Save Preferences
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="border-b border-[#edf3f5] pb-3">
            <CardTitle className="text-base">UI &amp; Alert Preferences</CardTitle>
            <CardDescription>Frontend-only notification and banner toggles (no SMS/email delivery)</CardDescription>
          </CardHeader>
          <CardContent className="p-5 space-y-4">
            <div className="flex items-center justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-[#202B46]">Show Demonstration Data Banner</p>
                <p className="text-xs text-muted-foreground">Display notice on simulator/demo pages</p>
              </div>
              <Switch
                checked={settings.showDemoBanner}
                onCheckedChange={(checked) => updateSettings({ showDemoBanner: checked })}
              />
            </div>
            <div className="flex items-center justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-[#202B46]">Email Alert Escalation (UI Flag)</p>
                <p className="text-xs text-muted-foreground">Not connected — external SMTP/API not implemented</p>
              </div>
              <Switch
                checked={settings.emailAlertsEnabled}
                onCheckedChange={(checked) => updateSettings({ emailAlertsEnabled: checked })}
              />
            </div>
            <div className="flex items-center justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-[#202B46]">Audible Alert Cue (UI Flag)</p>
                <p className="text-xs text-muted-foreground">Reserved for Emergency hazard alarms</p>
              </div>
              <Switch
                checked={settings.soundAlertsEnabled}
                onCheckedChange={(checked) => updateSettings({ soundAlertsEnabled: checked })}
              />
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="border-b border-[#edf3f5] pb-3">
          <CardTitle className="text-base">Backend &amp; AI Integration Readiness</CardTitle>
          <CardDescription>
            Live status reported directly from backend health, model-info, and PPE endpoints
          </CardDescription>
        </CardHeader>
        <CardContent className="p-5">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {integrationRows.map((item) => (
              <div
                key={item.name}
                className="flex items-center justify-between gap-2 rounded-xl bg-[#F4F8F9] px-4 py-3 text-xs"
              >
                <span className="font-medium text-[#202B46]">{item.name}</span>
                <Badge variant={item.variant}>{item.status}</Badge>
              </div>
            ))}
          </div>
          <p className="mt-3 text-[11px] text-muted-foreground">
            Note: In-app alerts are live. Physical webcam, USB, and RTSP streams require on-device verification.
            {readiness.activitiesUnavailable > 0
              ? ` ${readiness.activitiesUnavailable} activity/hazard classes are currently unavailable with the base COCO model.`
              : ""}
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
