import { AlertTriangle, Inbox, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

export function DashboardLoadingState() {
  return (
    <div className="space-y-5" aria-busy="true" aria-label="Loading dashboard data">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        {Array.from({ length: 6 }).map((_, i) => (
          <Card key={i}>
            <CardContent className="p-4">
              <Skeleton className="h-3.5 w-24 mb-2" />
              <Skeleton className="h-7 w-14 mb-1.5" />
              <Skeleton className="h-3 w-28" />
            </CardContent>
          </Card>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardContent className="p-5">
            <Skeleton className="h-4 w-40 mb-3" />
            <Skeleton className="h-[260px] w-full rounded-xl" />
          </CardContent>
        </Card>
        <Card className="lg:col-span-5">
          <CardContent className="p-5">
            <Skeleton className="h-4 w-40 mb-3" />
            <Skeleton className="h-[260px] w-full rounded-xl" />
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  actionLabel,
  onAction,
}: {
  title: string;
  description: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <Card>
      <CardContent className="flex flex-col items-center justify-center px-6 py-12 text-center">
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#DDF6F8] text-[#209F9A]">
          <Inbox className="h-6 w-6" />
        </div>
        <h3 className="text-sm font-semibold text-[#202B46]">{title}</h3>
        <p className="mt-1 max-w-md text-xs text-muted-foreground">{description}</p>
        {actionLabel && onAction && (
          <Button variant="default" size="sm" onClick={onAction} className="mt-4">
            {actionLabel}
          </Button>
        )}
      </CardContent>
    </Card>
  );
}

export function ErrorState({
  title = "Unable to load sample data",
  description = "This is a simulated error state so you can verify error recovery UI.",
  onRetry,
}: {
  title?: string;
  description?: string;
  onRetry?: () => void;
}) {
  return (
    <Card className="border-safety-emergency-border bg-safety-emergency-bg/50">
      <CardContent className="flex flex-col items-center justify-center px-6 py-12 text-center">
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-white text-safety-emergency shadow-xs">
          <AlertTriangle className="h-6 w-6" />
        </div>
        <h3 className="text-sm font-semibold text-[#202B46]">{title}</h3>
        <p className="mt-1 max-w-md text-xs text-muted-foreground">{description}</p>
        {onRetry && (
          <Button variant="outline" size="sm" onClick={onRetry} className="mt-4">
            <RefreshCw className="h-3.5 w-3.5" />
            Retry loading view
          </Button>
        )}
      </CardContent>
    </Card>
  );
}
