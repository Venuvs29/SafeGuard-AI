import { useState } from "react";
import {
  CheckCircle2,
  Flame,
  FlaskConical,
  HardHat,
  Play,
  Radar,
  RotateCcw,
  Shield,
  Wind,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { DemoDataBanner } from "@/components/shared/DemoDataBanner";
import { PageHeader } from "@/components/shared/PageHeader";
import { SafetyStatusBadge } from "@/components/shared/StatusBadge";
import { useSafetyData } from "@/context/SafetyDataContext";
import { VIRTUAL_SCENARIOS } from "@/data/mockData";
import { cn } from "@/lib/utils";
import type { VirtualScenario } from "@/types/safety";

const SCENARIO_ICONS: Record<VirtualScenario["type"], typeof HardHat> = {
  missing_helmet: HardHat,
  missing_vest: Shield,
  machine_warning: Radar,
  machine_critical: Radar,
  fire: Flame,
  smoke: Wind,
  corrective_action: CheckCircle2,
};

export function VirtualScenariosPage() {
  const { settings } = useSafetyData();
  const [selectedId, setSelectedId] = useState<string>(VIRTUAL_SCENARIOS[0].id);
  const [simulatedScore, setSimulatedScore] = useState<number>(92);
  const [activeLog, setActiveLog] = useState<string[]>([
    "Baseline state ready (92% simulated score).",
  ]);

  const activeScenario =
    VIRTUAL_SCENARIOS.find((s) => s.id === selectedId) ?? VIRTUAL_SCENARIOS[0];
  const ActiveIcon = SCENARIO_ICONS[activeScenario.type];

  const runSimulation = (scenario: VirtualScenario) => {
    setSelectedId(scenario.id);
    setSimulatedScore((prev) =>
      Math.max(0, Math.min(100, prev + scenario.scoreImpact)),
    );
    setActiveLog((prev) => [
      `[Simulated] ${scenario.title} (${scenario.scoreImpact > 0 ? "+" : ""}${scenario.scoreImpact} pts) — ${scenario.zoneName} (${scenario.cameraCode})`,
      ...prev.slice(0, 5),
    ]);
  };

  const resetSimulation = () => {
    setSimulatedScore(92);
    setActiveLog(["Baseline state restored (92% simulated score)."]);
  };

  return (
    <div className="space-y-5">
      {settings.showDemoBanner && <DemoDataBanner />}

      <PageHeader
        title="Virtual Safety Scenarios"
        description="Deterministic UI walkthroughs simulating PPE violations, proximity breaches, fire/smoke hazards, and corrective actions."
        badgeText="Simulated Scenarios Only"
        actions={
          <Button variant="outline" size="sm" onClick={resetSimulation}>
            <RotateCcw className="h-3.5 w-3.5" />
            Reset Simulation
          </Button>
        }
      />

      {/* Simulated Baseline Score Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl bg-[#DDF6F8] px-5 py-4">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#209F9A] text-white">
            <FlaskConical className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold text-[#18827E]">
              Simulation Sandbox (Not Real AI Detection)
            </p>
            <p className="text-sm font-bold text-[#202B46]">
              Click any scenario card to preview rule evaluation &amp; safety score impact.
            </p>
          </div>
        </div>
        <div className="rounded-2xl bg-white px-4 py-2 text-center shadow-xs">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            Simulated Score
          </p>
          <p className="text-2xl font-bold text-[#202B46] tabular-nums">{simulatedScore}%</p>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-12">
        {/* Scenario Cards */}
        <div className="grid gap-3 sm:grid-cols-2 lg:col-span-7">
          {VIRTUAL_SCENARIOS.map((scenario) => {
            const Icon = SCENARIO_ICONS[scenario.type];
            const isSelected = scenario.id === activeScenario.id;
            return (
              <Card
                key={scenario.id}
                className={cn(
                  "cursor-pointer transition-all hover:shadow-md",
                  isSelected && "ring-2 ring-[#209F9A]",
                )}
                onClick={() => setSelectedId(scenario.id)}
              >
                <CardContent className="p-4 space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#F4F8F9] text-[#202B46]">
                      <Icon className="h-4 w-4" />
                    </div>
                    <SafetyStatusBadge status={scenario.severity} />
                  </div>
                  <div>
                    <h3 className="text-sm font-bold text-[#202B46]">{scenario.title}</h3>
                    <p className="mt-1 text-xs text-muted-foreground line-clamp-2">
                      {scenario.summary}
                    </p>
                  </div>
                  <div className="flex items-center justify-between pt-1">
                    <span className="text-[11px] font-semibold text-[#18827E] tabular-nums">
                      Impact: {scenario.scoreImpact > 0 ? `+${scenario.scoreImpact}` : scenario.scoreImpact} pts
                    </span>
                    <Button
                      variant={scenario.type === "corrective_action" ? "default" : "yellow"}
                      size="sm"
                      className="h-7 px-3 text-[11px]"
                      onClick={(e) => {
                        e.stopPropagation();
                        runSimulation(scenario);
                      }}
                    >
                      <Play className="h-3 w-3 fill-current" />
                      Simulate
                    </Button>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>

        {/* Active Scenario Inspector */}
        <div className="space-y-4 lg:col-span-5">
          <Card>
            <CardHeader className="border-b border-[#edf3f5] pb-3">
              <div className="flex items-center justify-between gap-2">
                <Badge variant="yellow">Simulated Preview</Badge>
                <SafetyStatusBadge status={activeScenario.severity} />
              </div>
              <CardTitle className="flex items-center gap-2 text-base pt-1">
                <ActiveIcon className="h-4 w-4 text-[#209F9A]" />
                {activeScenario.title}
              </CardTitle>
              <CardDescription>
                {activeScenario.departmentName} → {activeScenario.zoneName} · {activeScenario.cameraCode}
              </CardDescription>
            </CardHeader>
            <CardContent className="p-5 space-y-4 text-xs">
              <div className="rounded-xl bg-[#F4F8F9] p-3">
                <p className="font-semibold text-[#202B46]">Simulated Trigger</p>
                <p className="mt-1 text-muted-foreground">{activeScenario.simulatedTrigger}</p>
              </div>
              <div className="space-y-2">
                <p className="font-semibold uppercase tracking-wider text-muted-foreground">
                  Walkthrough Sequence
                </p>
                <ol className="space-y-1.5">
                  {activeScenario.steps.map((step, idx) => (
                    <li
                      key={step}
                      className="flex items-start gap-2 rounded-xl border border-[#edf3f5] px-3 py-2 text-[#202B46]"
                    >
                      <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#DDF6F8] text-[10px] font-bold text-[#18827E]">
                        {idx + 1}
                      </span>
                      <span>{step}</span>
                    </li>
                  ))}
                </ol>
              </div>
              <div className="rounded-xl bg-[#fef7db]/70 p-3">
                <p className="font-semibold text-[#8a6105]">Recommended Response</p>
                <p className="mt-1 text-[#202B46]">{activeScenario.recommendedAction}</p>
              </div>
              <Button className="w-full" onClick={() => runSimulation(activeScenario)}>
                <Play className="h-3.5 w-3.5 fill-current" />
                Run This Simulated Scenario
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-sm">Simulation Activity Log</CardTitle>
            </CardHeader>
            <CardContent className="space-y-1.5 text-[11px] text-muted-foreground">
              {activeLog.map((entry, i) => (
                <div key={`${entry}-${i}`} className="rounded-lg bg-[#F4F8F9] px-3 py-2 text-[#202B46]">
                  {entry}
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
