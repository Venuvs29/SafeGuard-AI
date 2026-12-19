import { ArrowLeft, CheckCircle2, Clock, Layers } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { DemoDataBanner } from "./DemoDataBanner";
import { PageHeader } from "./PageHeader";

interface StepPlaceholderPageProps {
  title: string;
  description: string;
  scheduledStep: "Step 2" | "Step 3";
  plannedFeatures: string[];
  integrationNote: string;
}

export function StepPlaceholderPage({
  title,
  description,
  scheduledStep,
  plannedFeatures,
  integrationNote,
}: StepPlaceholderPageProps) {
  return (
    <div className="space-y-5">
      <DemoDataBanner />
      <PageHeader
        title={title}
        description={description}
        badgeText={`Scheduled for ${scheduledStep}`}
        actions={
          <Button asChild variant="outline" size="sm">
            <Link to="/">
              <ArrowLeft className="h-4 w-4" />
              Back to Dashboard
            </Link>
          </Button>
        }
      />

      <Card>
        <CardHeader className="border-b border-border pb-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-amber-50 text-amber-700 border border-amber-200">
                <Clock className="h-4 w-4" />
              </div>
              <div>
                <CardTitle className="text-base">Route Ready — Implementation Pending</CardTitle>
                <CardDescription>
                  Step 1 implements the project foundation, shared layout, navigation, and Dashboard only.
                </CardDescription>
              </div>
            </div>
            <Badge variant="warning">{scheduledStep}</Badge>
          </div>
        </CardHeader>
        <CardContent className="p-6 space-y-5">
          <div>
            <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-3">
              <Layers className="h-3.5 w-3.5" />
              Planned UI Modules for This Page
            </h2>
            <div className="grid gap-2.5 sm:grid-cols-2">
              {plannedFeatures.map((feature) => (
                <div
                  key={feature}
                  className="flex items-start gap-2.5 rounded-md border border-border bg-slate-50/70 px-3.5 py-2.5 text-sm text-foreground"
                >
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                  <span>{feature}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-md border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
            <strong className="font-semibold text-slate-800">Backend & AI Integration Note:</strong>{" "}
            {integrationNote}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
