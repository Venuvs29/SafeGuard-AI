import { AlertTriangle, Database, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useSafetyData } from "@/context/SafetyDataContext";

export function DemoDataBanner() {
  const { isBackendConnected, apiError, isLoading, refreshAll } = useSafetyData();

  if (apiError && !isBackendConnected) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-safety-emergency-bg px-4 py-2.5 text-xs text-safety-emergency"
      >
        <div className="flex items-center gap-2 min-w-0">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span className="leading-snug">
            <strong className="font-semibold">Backend API Unreachable:</strong> {apiError}. Start
            the FastAPI server on port 8000 to load live SQLite database records.
          </span>
        </div>
        <Button
          variant="outline"
          size="sm"
          className="h-7 bg-white text-[#202B46]"
          onClick={() => void refreshAll()}
          disabled={isLoading}
        >
          <RefreshCw className="h-3 w-3" />
          Retry API
        </Button>
      </div>
    );
  }

  return (
    <div
      role="status"
      className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-[#DDF6F8]/70 px-4 py-2.5 text-xs text-[#202B46]"
    >
      <div className="flex items-center gap-2 min-w-0">
        <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#209F9A] text-white">
          <Database className="h-3 w-3" />
        </span>
        <span className="leading-snug">
          <strong className="font-semibold">Connected to FastAPI + SQLite (Step 2):</strong>{" "}
          Records are loaded from the backend database (initial seeded demo rows). Physical cameras,
          YOLO, OpenCV, and LLM modules are not yet integrated.
        </span>
      </div>
      <span className="inline-flex items-center rounded-full bg-[#F5D96B] px-2.5 py-0.5 text-[11px] font-semibold text-[#202B46]">
        {isLoading ? "Syncing..." : "API Live · AI Pending"}
      </span>
    </div>
  );
}
