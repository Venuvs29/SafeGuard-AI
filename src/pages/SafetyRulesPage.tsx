import { useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Flame,
  HardHat,
  Radar,
  Save,
  Shield,
  Smartphone,
  Wind,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { DemoDataBanner } from "@/components/shared/DemoDataBanner";
import { PageHeader } from "@/components/shared/PageHeader";
import { SafetyStatusBadge } from "@/components/shared/StatusBadge";
import { useSafetyData } from "@/context/SafetyDataContext";
import { api, type ApiActivityRule, type ApiActivityStatus } from "@/services/api";
import type { SafetyStatus } from "@/types/safety";

const RULE_ICONS: Record<string, typeof HardHat> = {
  hard_hat: HardHat,
  missing_helmet: HardHat,
  safety_vest: Shield,
  missing_vest: Shield,
  machine_proximity: Radar,
  fire_detection: Flame,
  fire_hazard: Flame,
  smoke_detection: Wind,
  smoke_hazard: Wind,
};

export function SafetyRulesPage() {
  const { rules, settings, updateRule } = useSafetyData();
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [activityRules, setActivityRules] = useState<ApiActivityRule[]>([]);
  const [activityStatus, setActivityStatus] = useState<ApiActivityStatus | null>(null);
  const [activityError, setActivityError] = useState<string | null>(null);

  const loadActivities = async () => {
    try {
      const [r, s] = await Promise.all([api.listActivityRules(), api.activityStatus(false)]);
      setActivityRules(r);
      setActivityStatus(s);
      setActivityError(null);
    } catch (err) {
      setActivityError(err instanceof Error ? err.message : "Failed to load activity rules.");
    }
  };

  useEffect(() => {
    void loadActivities();
  }, []);

  const timerRef = useRef<number | null>(null);
  const [ruleDrafts, setRuleDrafts] = useState<Record<string, { severity: Exclude<SafetyStatus, "safe">; scoreDeduction: number }>>({});
  const [savingRuleId, setSavingRuleId] = useState<string | null>(null);
  const [generalRuleError, setGeneralRuleError] = useState<string | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const flash = (msg: string) => {
    setSavedNotice(msg);
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => setSavedNotice(null), 2600);
  };

  const handleSaveGeneralRule = async (ruleId: string, fallbackSeverity: Exclude<SafetyStatus, "safe">, fallbackDeduction: number) => {
    const draft = ruleDrafts[ruleId] ?? { severity: fallbackSeverity, scoreDeduction: fallbackDeduction };
    setGeneralRuleError(null);
    setSavingRuleId(ruleId);
    try {
      await updateRule(ruleId, {
        severity: draft.severity,
        scoreDeduction: Math.max(1, Math.min(50, Number(draft.scoreDeduction) || 1)),
      });
      setRuleDrafts((prev) => {
        const next = { ...prev };
        delete next[ruleId];
        return next;
      });
      flash("Saved general safety rule to backend database.");
    } catch (err) {
      setGeneralRuleError(err instanceof Error ? err.message : "Failed to save general safety rule.");
    } finally {
      setSavingRuleId(null);
    }
  };

  const handleSaveActivityRule = async (rule: ApiActivityRule) => {
    setActivityError(null);
    try {
      const updated = await api.updateActivityRule(rule.activity_type, {
        enabled: rule.enabled,
        severity: rule.severity,
        cooldown_seconds: rule.cooldown_seconds,
        configuration: rule.configuration,
      });
      setActivityRules((prev) =>
        prev.map((r) => (r.activity_type === updated.activity_type ? updated : r)),
      );
      flash(`Saved '${updated.display_name}' rule to SQLite backend.`);
    } catch (err) {
      setActivityError(err instanceof Error ? err.message : "Failed to save activity rule.");
    }
  };

  const patchLocalActivityRule = (activityType: string, patch: Partial<ApiActivityRule>) => {
    setActivityRules((prev) =>
      prev.map((r) => (r.activity_type === activityType ? { ...r, ...patch } : r)),
    );
  };

  return (
    <div className="space-y-6">
      {settings.showDemoBanner && <DemoDataBanner />}

      <PageHeader
        title="Safety Rules"
        description="Configure safety policies and unsafe activity thresholds, cooldowns, and severities."
        badgeText="API Backed"
        actions={
          <Button variant="outline" size="sm" onClick={() => void loadActivities()}>
            Refresh Activity Rules
          </Button>
        }
      />

      {generalRuleError && (
        <div className="flex items-center gap-2 rounded-2xl bg-safety-emergency-bg px-4 py-2.5 text-xs text-safety-emergency">
          <AlertTriangle className="h-4 w-4" />
          {generalRuleError}
        </div>
      )}

      {savedNotice && (
        <div className="flex items-center gap-2 rounded-2xl bg-safety-safe-bg px-4 py-2.5 text-xs font-medium text-safety-safe">
          <CheckCircle2 className="h-4 w-4" />
          {savedNotice}
        </div>
      )}

      {activityError && (
        <div className="flex items-center gap-2 rounded-2xl bg-safety-emergency-bg px-4 py-2.5 text-xs text-safety-emergency">
          <AlertTriangle className="h-4 w-4" />
          {activityError}
        </div>
      )}

      {/* Step 4.4: Unsafe Activity Rules */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-[#202B46]">
              Unsafe Activity Detection Rules (Step 4.4)
            </h2>
            <p className="text-xs text-muted-foreground">
              Supported rules run using existing YOLO + ByteTrack data. Unsupported activities are
              honestly marked unavailable.
            </p>
          </div>
          <Badge variant="teal">
            {activityStatus?.supported_activities.length ?? 0} Supported ·{" "}
            {activityStatus?.unavailable_activities.length ?? 0} Unavailable
          </Badge>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          {activityRules.map((ar) => {
            const isPhone = ar.activity_type === "mobile_phone_usage";
            const isFall = ar.activity_type === "fall_detection";
            const Icon = isPhone ? Smartphone : isFall ? AlertTriangle : Activity;
            const cfg = ar.configuration ?? {};

            return (
              <Card key={ar.activity_type} className={isFall ? "opacity-90" : ""}>
                <CardContent className="p-5 space-y-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <div
                        className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl ${
                          isFall
                            ? "bg-safety-emergency-bg text-safety-emergency"
                            : "bg-[#DDF6F8] text-[#209F9A]"
                        }`}
                      >
                        <Icon className="h-5 w-5" />
                      </div>
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-sm font-bold text-[#202B46]">{ar.display_name}</h3>
                          <Badge variant={isFall ? "emergency" : "teal"} className="text-[10px]">
                            {isFall ? "Unavailable" : ar.supported ? "Supported" : "Pending Model"}
                          </Badge>
                        </div>
                        <p className="mt-0.5 text-xs text-muted-foreground">
                          {String(cfg.description ?? "")}
                        </p>
                      </div>
                    </div>
                    <Switch
                      checked={ar.enabled}
                      disabled={isFall}
                      onCheckedChange={(checked) =>
                        patchLocalActivityRule(ar.activity_type, { enabled: checked })
                      }
                      aria-label={`Toggle ${ar.display_name}`}
                    />
                  </div>

                  {!isFall && (
                    <>
                      <div className="grid grid-cols-2 gap-3 rounded-xl bg-[#F4F8F9] p-3">
                        <div className="space-y-1">
                          <Label>Severity</Label>
                          <select
                            value={ar.severity}
                            onChange={(e) =>
                              patchLocalActivityRule(ar.activity_type, {
                                severity: e.target.value as "warning" | "critical" | "emergency",
                              })
                            }
                            className="h-8 w-full rounded-xl border border-[#dce8eb] bg-white px-2 text-xs text-[#202B46]"
                          >
                            <option value="warning">Warning</option>
                            <option value="critical">Critical</option>
                            <option value="emergency">Emergency</option>
                          </select>
                        </div>
                        <div className="space-y-1">
                          <Label>Cooldown (sec)</Label>
                          <Input
                            type="number"
                            min={1}
                            max={300}
                            value={ar.cooldown_seconds}
                            onChange={(e) =>
                              patchLocalActivityRule(ar.activity_type, {
                                cooldown_seconds: Number(e.target.value),
                              })
                            }
                            className="h-8 bg-white text-xs tabular-nums"
                          />
                        </div>
                      </div>

                      {isPhone ? (
                        <div className="grid grid-cols-3 gap-2 text-xs">
                          <div className="space-y-1">
                            <Label>Phone Conf</Label>
                            <Input
                              type="number"
                              step="0.05"
                              min={0.1}
                              max={0.95}
                              value={Number(cfg.phone_conf_threshold ?? 0.35)}
                              onChange={(e) =>
                                patchLocalActivityRule(ar.activity_type, {
                                  configuration: {
                                    ...cfg,
                                    phone_conf_threshold: Number(e.target.value),
                                  },
                                })
                              }
                              className="h-8 text-xs tabular-nums"
                            />
                          </div>
                          <div className="space-y-1">
                            <Label>Box Margin</Label>
                            <Input
                              type="number"
                              step="0.05"
                              min={0}
                              max={0.5}
                              value={Number(cfg.person_bbox_margin ?? 0.15)}
                              onChange={(e) =>
                                patchLocalActivityRule(ar.activity_type, {
                                  configuration: {
                                    ...cfg,
                                    person_bbox_margin: Number(e.target.value),
                                  },
                                })
                              }
                              className="h-8 text-xs tabular-nums"
                            />
                          </div>
                          <div className="space-y-1">
                            <Label>Min Frames</Label>
                            <Input
                              type="number"
                              min={1}
                              max={15}
                              value={Number(cfg.min_frames ?? 2)}
                              onChange={(e) =>
                                patchLocalActivityRule(ar.activity_type, {
                                  configuration: { ...cfg, min_frames: Number(e.target.value) },
                                })
                              }
                              className="h-8 text-xs tabular-nums"
                            />
                          </div>
                        </div>
                      ) : (
                        <div className="grid grid-cols-2 gap-2 text-xs">
                          <div className="space-y-1">
                            <Label>Speed (body-h/s)</Label>
                            <Input
                              type="number"
                              step="0.1"
                              min={0.4}
                              max={10}
                              value={Number(cfg.speed_threshold_body_heights_per_sec ?? 1.6)}
                              onChange={(e) =>
                                patchLocalActivityRule(ar.activity_type, {
                                  configuration: {
                                    ...cfg,
                                    speed_threshold_body_heights_per_sec: Number(e.target.value),
                                  },
                                })
                              }
                              className="h-8 text-xs tabular-nums"
                            />
                          </div>
                          <div className="space-y-1">
                            <Label>Min Consec. Frames</Label>
                            <Input
                              type="number"
                              min={2}
                              max={15}
                              value={Number(cfg.min_consecutive_frames ?? 3)}
                              onChange={(e) =>
                                patchLocalActivityRule(ar.activity_type, {
                                  configuration: {
                                    ...cfg,
                                    min_consecutive_frames: Number(e.target.value),
                                  },
                                })
                              }
                              className="h-8 text-xs tabular-nums"
                            />
                          </div>
                        </div>
                      )}

                      <div className="flex justify-end">
                        <Button size="sm" onClick={() => void handleSaveActivityRule(ar)}>
                          <Save className="h-3.5 w-3.5" />
                          Save Activity Rule
                        </Button>
                      </div>
                    </>
                  )}

                  {isFall && (
                    <div className="rounded-xl bg-[#F4F8F9] p-3 text-xs text-muted-foreground">
                      <strong className="text-[#202B46]">Required model:</strong>{" "}
                      {String(cfg.requires_model ?? "Pose-estimation / action-recognition model")}
                    </div>
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>

        {/* Honest summary of all other unavailable activities */}
        {activityStatus && activityStatus.unavailable_activities.length > 0 && (
          <Card className="p-4">
            <p className="text-xs font-semibold text-[#202B46] mb-2">
              Unavailable Activities on Current Model ({activityStatus.model_path ?? "yolov8n.pt"})
            </p>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 text-[11px]">
              {activityStatus.unavailable_activities.map((u) => (
                <div key={u.activity_type} className="rounded-xl bg-[#F4F8F9] p-2.5">
                  <p className="font-semibold text-[#202B46]">{u.display_name}</p>
                  <p className="text-muted-foreground mt-0.5">{u.reason}</p>
                </div>
              ))}
            </div>
          </Card>
        )}
      </section>

      {/* Existing General Safety Rules */}
      <section className="space-y-3">
        <h2 className="text-base font-bold text-[#202B46]">General Safety Policy Rules</h2>
        <div className="grid gap-4 lg:grid-cols-2">
          {rules.map((rule) => {
            const Icon = RULE_ICONS[rule.key] ?? Shield;
            return (
              <Card key={rule.id}>
                <CardContent className="p-5 space-y-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-[#DDF6F8] text-[#209F9A]">
                        <Icon className="h-5 w-5" />
                      </div>
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-sm font-bold text-[#202B46]">{rule.title}</h3>
                          <Badge variant="teal" className="text-[10px]">
                            {rule.category}
                          </Badge>
                        </div>
                        <p className="mt-0.5 text-xs text-muted-foreground">{rule.description}</p>
                      </div>
                    </div>
                    <Switch
                      checked={rule.enabled}
                      onCheckedChange={(checked) => {
                        setGeneralRuleError(null);
                        updateRule(rule.id, { enabled: checked })
                          .then(() => flash(`Rule '${rule.title}' ${checked ? "enabled" : "disabled"}.`))
                          .catch((err) =>
                            setGeneralRuleError(err instanceof Error ? err.message : "Failed to toggle rule."),
                          );
                      }}
                      aria-label={`Toggle ${rule.title}`}
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-3 rounded-xl bg-[#F4F8F9] p-3.5">
                    <div className="space-y-1.5">
                      <Label htmlFor={`sev-${rule.id}`}>Violation Severity</Label>
                      <select
                        id={`sev-${rule.id}`}
                        value={ruleDrafts[rule.id]?.severity ?? rule.severity}
                        disabled={!rule.enabled || savingRuleId === rule.id}
                        onChange={(e) =>
                          setRuleDrafts((prev) => ({
                            ...prev,
                            [rule.id]: {
                              severity: e.target.value as Exclude<SafetyStatus, "safe">,
                              scoreDeduction: prev[rule.id]?.scoreDeduction ?? rule.scoreDeduction,
                            },
                          }))
                        }
                        className="h-9 w-full rounded-xl border border-[#dce8eb] bg-white px-2.5 text-xs text-[#202B46] disabled:opacity-50"
                      >
                        <option value="warning">Warning</option>
                        <option value="critical">Critical</option>
                        <option value="emergency">Emergency</option>
                      </select>
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor={`ded-${rule.id}`}>Score Deduction</Label>
                      <Input
                        id={`ded-${rule.id}`}
                        type="number"
                        min={1}
                        max={50}
                        disabled={!rule.enabled || savingRuleId === rule.id}
                        value={ruleDrafts[rule.id]?.scoreDeduction ?? rule.scoreDeduction}
                        onChange={(e) =>
                          setRuleDrafts((prev) => ({
                            ...prev,
                            [rule.id]: {
                              severity: prev[rule.id]?.severity ?? rule.severity,
                              scoreDeduction: Math.max(1, Math.min(50, Number(e.target.value) || 1)),
                            },
                          }))
                        }
                        className="bg-white h-9 text-xs tabular-nums"
                      />
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-xs pt-1">
                    <span className="text-muted-foreground">
                      Status: {rule.enabled ? "Active" : "Disabled"}
                      {ruleDrafts[rule.id] ? " · Unsaved changes" : ""}
                    </span>
                    <div className="flex items-center gap-2">
                      <SafetyStatusBadge status={ruleDrafts[rule.id]?.severity ?? rule.severity} />
                      <Button
                        size="sm"
                        variant={ruleDrafts[rule.id] ? "default" : "outline"}
                        className="h-7 px-2.5 text-[11px]"
                        disabled={!rule.enabled || !ruleDrafts[rule.id] || savingRuleId === rule.id}
                        onClick={() => void handleSaveGeneralRule(rule.id, rule.severity, rule.scoreDeduction)}
                      >
                        <Save className="h-3 w-3" />
                        {savingRuleId === rule.id ? "Saving..." : "Save"}
                      </Button>
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      </section>
    </div>
  );
}
