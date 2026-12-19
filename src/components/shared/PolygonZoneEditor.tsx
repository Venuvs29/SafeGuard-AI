import { useRef, useState, type MouseEvent } from "react";
import { Camera, RotateCcw, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { getCameraStreamUrl, type ApiPolygonPoint } from "@/services/api";

interface PolygonZoneEditorProps {
  cameraId: number | null;
  cameraLabel: string;
  zoneType: "restricted" | "danger" | "warning";
  points: ApiPolygonPoint[];
  onChange: (points: ApiPolygonPoint[]) => void;
}

const ZONE_COLORS: Record<"restricted" | "danger" | "warning", { stroke: string; fill: string }> = {
  restricted: { stroke: "#e05252", fill: "rgba(224, 82, 82, 0.24)" },
  danger: { stroke: "#ea580c", fill: "rgba(234, 88, 12, 0.24)" },
  warning: { stroke: "#d9a406", fill: "rgba(245, 217, 107, 0.28)" },
};

export function PolygonZoneEditor({
  cameraId,
  cameraLabel,
  zoneType,
  points,
  onChange,
}: PolygonZoneEditorProps) {
  const stageRef = useRef<HTMLDivElement | null>(null);
  const [showBackendStream, setShowBackendStream] = useState(false);
  const [snapshotUrl, setSnapshotUrl] = useState<string | null>(null);
  const [snapError, setSnapError] = useState<string | null>(null);

  const color = ZONE_COLORS[zoneType];

  const handleCanvasClick = (e: MouseEvent<HTMLDivElement>) => {
    const el = stageRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    onChange([...points, { x: Number(nx.toFixed(4)), y: Number(ny.toFixed(4)) }]);
  };

  const captureWebcamSnapshot = async () => {
    setSnapError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setSnapError("Browser webcam API unavailable.");
      return;
    }
    let stream: MediaStream | null = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 } });
      const video = document.createElement("video");
      video.srcObject = stream;
      await video.play();
      const canvas = document.createElement("canvas");
      canvas.width = video.videoWidth || 640;
      canvas.height = video.videoHeight || 480;
      const ctx = canvas.getContext("2d");
      if (ctx) {
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        setSnapshotUrl(canvas.toDataURL("image/jpeg", 0.85));
        setShowBackendStream(false);
      }
    } catch (err) {
      setSnapError(err instanceof Error ? err.message : "Could not capture webcam snapshot.");
    } finally {
      if (stream) {
        stream.getTracks().forEach((t) => t.stop());
      }
    }
  };

  const svgPoints = points.map((p) => `${p.x * 100},${p.y * 100}`).join(" ");

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="font-semibold text-[#202B46]">
          Click on the frame to add normalized polygon points ({points.length} placed)
        </span>
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2.5 text-[11px]"
            onClick={() => void captureWebcamSnapshot()}
          >
            <Camera className="h-3 w-3" />
            Webcam Frame
          </Button>
          {cameraId && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="h-7 px-2.5 text-[11px]"
              onClick={() => {
                setShowBackendStream((v) => !v);
                setSnapshotUrl(null);
              }}
            >
              {showBackendStream ? "Hide Stream" : "Use Backend Stream"}
            </Button>
          )}
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2.5 text-[11px]"
            disabled={points.length === 0}
            onClick={() => onChange(points.slice(0, -1))}
          >
            <RotateCcw className="h-3 w-3" />
            Undo
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-7 px-2.5 text-[11px]"
            disabled={points.length === 0}
            onClick={() => onChange([])}
          >
            <Trash2 className="h-3 w-3" />
            Clear
          </Button>
        </div>
      </div>

      {snapError && <p className="text-[11px] text-safety-emergency">{snapError}</p>}

      <div
        ref={stageRef}
        onClick={handleCanvasClick}
        className="relative aspect-video w-full overflow-hidden rounded-2xl border-2 border-[#dce8eb] bg-[#202B46] cursor-crosshair select-none"
        role="application"
        aria-label="Polygon zone drawing canvas"
      >
        {/* Background frame or calibration grid */}
        {snapshotUrl ? (
          <img src={snapshotUrl} alt="Webcam snapshot" className="h-full w-full object-fill pointer-events-none" />
        ) : showBackendStream && cameraId ? (
          <img
            src={getCameraStreamUrl(cameraId)}
            alt={cameraLabel}
            className="h-full w-full object-fill pointer-events-none"
            onError={() => setShowBackendStream(false)}
          />
        ) : (
          <div
            className="h-full w-full pointer-events-none flex items-center justify-center"
            style={{
              backgroundImage:
                "linear-gradient(rgba(221,246,248,0.12) 1px, transparent 1px), linear-gradient(90deg, rgba(221,246,248,0.12) 1px, transparent 1px)",
              backgroundSize: "10% 10%",
            }}
          >
            <span className="rounded-full bg-black/40 px-3 py-1 text-[11px] text-white/75">
              {cameraLabel || "Camera Frame"} · Normalized 0.0–1.0 Grid (click to place vertices)
            </span>
          </div>
        )}

        {/* SVG Polygon Overlay */}
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          className="pointer-events-none absolute inset-0 h-full w-full"
        >
          {points.length >= 3 && (
            <polygon
              points={svgPoints}
              fill={color.fill}
              stroke={color.stroke}
              strokeWidth="0.8"
            />
          )}
          {points.length === 2 && (
            <polyline
              points={svgPoints}
              fill="none"
              stroke={color.stroke}
              strokeWidth="0.8"
              strokeDasharray="2 1"
            />
          )}
        </svg>

        {/* Numbered Vertex Markers */}
        {points.map((pt, idx) => (
          <div
            key={`${pt.x}-${pt.y}-${idx}`}
            className="pointer-events-none absolute flex h-5 w-5 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border-2 border-white text-[9px] font-bold text-white shadow"
            style={{
              left: `${pt.x * 100}%`,
              top: `${pt.y * 100}%`,
              backgroundColor: color.stroke,
            }}
          >
            {idx + 1}
          </div>
        ))}
      </div>

      <p className="text-[11px] text-muted-foreground">
        {points.length < 3
          ? `Add at least ${3 - points.length} more point${3 - points.length === 1 ? "" : "s"} to form a valid polygon.`
          : "Polygon ready. Normalized coordinates scale automatically across all camera resolutions."}
      </p>
    </div>
  );
}
