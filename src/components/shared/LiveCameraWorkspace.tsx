import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Camera,
  Cpu,
  Maximize2,
  Minimize2,
  Play,
  RefreshCw,
  RotateCcw,
  Server,
  Shield,
  Square,
  UserCheck,
  Users,
  VideoOff,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  api,
  getCameraStreamUrl,
  getCameraWsUrl,
  type ApiActivityDetectionItem,
  type ApiActivityStatus,
  type ApiActiveTrackItem,
  type ApiDetectionItem,
  type ApiInferenceResponse,
  type ApiModelInfo,
  type ApiPersonPpeComplianceItem,
  type ApiPpeModelInfo,
  type ApiSafetyZonePolygon,
  type ApiZoneEventItem,
} from "@/services/api";
import { cn, formatShortTime } from "@/lib/utils";
import type { CameraFeed } from "@/types/safety";

type SourceMode = "browser_webcam" | "backend_stream";

interface LiveCameraWorkspaceProps {
  camera: CameraFeed;
  modelInfo: ApiModelInfo | null;
  onRefreshModelInfo: () => void;
}

export function LiveCameraWorkspace({
  camera,
  modelInfo,
  onRefreshModelInfo,
}: LiveCameraWorkspaceProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);
  const overlayRef = useRef<HTMLCanvasElement | null>(null);
  const captureCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | null>(null);
  const inFlightRef = useRef<boolean>(false);
  const wsRef = useRef<WebSocket | null>(null);
  const backendActiveRef = useRef<boolean>(false);
  const selectedDeviceIdRef = useRef<string>("");

  const [sourceMode, setSourceMode] = useState<SourceMode>("browser_webcam");
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>("");
  const [backendSourceOverride, setBackendSourceOverride] = useState<string>("");
  const [inferenceFps, setInferenceFps] = useState<number>(1.5);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);

  const [camStatus, setCamStatus] = useState<
    "disconnected" | "connecting" | "connected" | "error"
  >("disconnected");
  const [inferenceStatus, setInferenceStatus] = useState<
    "idle" | "running" | "error" | "stopped"
  >("idle");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [latestResult, setLatestResult] = useState<ApiInferenceResponse | null>(null);
  const [detections, setDetections] = useState<ApiDetectionItem[]>([]);
  const [activeTracks, setActiveTracks] = useState<ApiActiveTrackItem[]>([]);
  const [ppeModelInfo, setPpeModelInfo] = useState<ApiPpeModelInfo | null>(null);
  const [ppeCompliance, setPpeCompliance] = useState<ApiPersonPpeComplianceItem[]>([]);
  const [cameraZones, setCameraZones] = useState<ApiSafetyZonePolygon[]>([]);
  const [zoneEvents, setZoneEvents] = useState<ApiZoneEventItem[]>([]);
  const [zoneOccupants, setZoneOccupants] = useState<Record<string, number[]>>({});
  const [activityStatus, setActivityStatus] = useState<ApiActivityStatus | null>(null);
  const [activityDetections, setActivityDetections] = useState<ApiActivityDetectionItem[]>([]);
  const [streamTicket, setStreamTicket] = useState<string | undefined>(undefined);

  useEffect(() => {
    void api
      .activityStatus(false)
      .then(setActivityStatus)
      .catch(() => setActivityStatus(null));
  }, []);

  const loadCameraZones = useCallback(async () => {
    try {
      const list = await api.listSafetyZones({ camera_id: Number(camera.id), active: true });
      setCameraZones(list);
    } catch {
      setCameraZones([]);
    }
  }, [camera.id]);

  useEffect(() => {
    void loadCameraZones();
  }, [loadCameraZones]);

  const loadPpeInfo = useCallback(async () => {
    try {
      const info = await api.ppeModelInfo(true);
      setPpeModelInfo(info);
    } catch {
      setPpeModelInfo(null);
    }
  }, []);

  useEffect(() => {
    void loadPpeInfo();
  }, [loadPpeInfo]);

  const clearOverlay = useCallback(() => {
    const canvas = overlayRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (ctx) ctx.clearRect(0, 0, canvas.width, canvas.height);
  }, []);

  const drawBoxes = useCallback((res: ApiInferenceResponse) => {
    const canvas = overlayRef.current;
    const mediaEl = sourceMode === "browser_webcam" ? videoRef.current : imgRef.current;
    if (!canvas || !mediaEl) return;

    const displayW = mediaEl.clientWidth || res.frame_width;
    const displayH = mediaEl.clientHeight || res.frame_height;
    canvas.width = displayW;
    canvas.height = displayH;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, displayW, displayH);

    const scaleX = res.frame_width > 0 ? displayW / res.frame_width : 1;
    const scaleY = res.frame_height > 0 ? displayH / res.frame_height : 1;

    // Draw configured safety zone polygons first (underneath person boxes)
    const activeZones = res.safety_zones ?? cameraZones;
    const insideSet = new Set<number>();
    Object.values(res.zone_occupants ?? {}).forEach((ids) => ids.forEach((id) => insideSet.add(id)));

    for (const z of activeZones) {
      if (!z.active || !z.polygon_points?.length) continue;
      const zStroke =
        z.zone_type === "restricted"
          ? "#e05252"
          : z.zone_type === "danger"
            ? "#ea580c"
            : "#d9a406";
      const zFill =
        z.zone_type === "restricted"
          ? "rgba(224,82,82,0.18)"
          : z.zone_type === "danger"
            ? "rgba(234,88,12,0.18)"
            : "rgba(245,217,107,0.22)";
      ctx.save();
      ctx.beginPath();
      z.polygon_points.forEach((pt, i) => {
        const px = pt.x * displayW;
        const py = pt.y * displayH;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.closePath();
      ctx.fillStyle = zFill;
      ctx.fill();
      ctx.strokeStyle = zStroke;
      ctx.lineWidth = 2;
      ctx.stroke();

      const lx = z.polygon_points[0].x * displayW + 6;
      const ly = Math.max(14, z.polygon_points[0].y * displayH + 14);
      ctx.fillStyle = zStroke;
      ctx.font = "700 11px Inter, sans-serif";
      ctx.fillText(`${z.name} (${z.zone_type.toUpperCase()})`, lx, ly);
      ctx.restore();
    }

    for (const det of res.detections) {
      const x = det.bounding_box.x1 * scaleX;
      const y = det.bounding_box.y1 * scaleY;
      const w = (det.bounding_box.x2 - det.bounding_box.x1) * scaleX;
      const h = (det.bounding_box.y2 - det.bounding_box.y1) * scaleY;

      const labelLower = det.class_name.toLowerCase();
      const inZone = det.track_id != null && insideSet.has(det.track_id);
      const strokeColor = inZone
        ? "#e05252"
        : labelLower === "fire" || labelLower === "smoke"
          ? "#e05252"
          : labelLower === "person"
            ? "#209F9A"
            : "#F5D96B";

      ctx.strokeStyle = strokeColor;
      ctx.lineWidth = inZone ? 3 : 2.5;
      ctx.strokeRect(x, y, w, h);

      const label =
        det.track_id != null
          ? `ID #${det.track_id} · ${det.class_name} ${(det.confidence * 100).toFixed(0)}%${
              inZone ? " [IN ZONE]" : ""
            }`
          : `${det.class_name} ${(det.confidence * 100).toFixed(0)}%`;
      ctx.font = "600 12px Inter, sans-serif";
      const textWidth = ctx.measureText(label).width;
      const tagY = Math.max(0, y - 22);
      ctx.fillStyle = strokeColor;
      ctx.fillRect(x, tagY, textWidth + 12, 20);
      ctx.fillStyle = strokeColor === "#F5D96B" ? "#202B46" : "#FFFFFF";
      ctx.fillText(label, x + 6, tagY + 14);
    }

    // Draw real PPE detections only when a loaded PPE model returns them
    for (const ppe of res.ppe_detections ?? []) {
      const px = ppe.bounding_box.x1 * scaleX;
      const py = ppe.bounding_box.y1 * scaleY;
      const pw = (ppe.bounding_box.x2 - ppe.bounding_box.x1) * scaleX;
      const ph = (ppe.bounding_box.y2 - ppe.bounding_box.y1) * scaleY;
      const color = ppe.association_status === "uncertain" ? "#f59e0b" : "#0ea5a4";
      ctx.save();
      ctx.setLineDash(ppe.association_status === "uncertain" ? [5, 3] : []);
      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.strokeRect(px, py, pw, ph);
      ctx.restore();
      const plabel = `${ppe.ppe_type} ${(ppe.confidence * 100).toFixed(0)}%${
        ppe.association_status === "uncertain" ? " (?)" : ""
      }`;
      ctx.font = "600 11px Inter, sans-serif";
      const tw = ctx.measureText(plabel).width;
      const ty = Math.max(0, py - 18);
      ctx.fillStyle = color;
      ctx.fillRect(px, ty, tw + 10, 17);
      ctx.fillStyle = "#FFFFFF";
      ctx.fillText(plabel, px + 5, ty + 12);
    }
  }, [sourceMode, cameraZones]);

  const stopBrowserWebcam = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    inFlightRef.current = false;
    clearOverlay();
    setCamStatus("disconnected");
    setInferenceStatus("stopped");
  }, [clearOverlay]);

  const stopBackendSession = useCallback(async () => {
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    try {
      await api.stopCameraSession(Number(camera.id));
    } catch {
      // ignore if already stopped
    }
    clearOverlay();
    setCamStatus("disconnected");
    setInferenceStatus("stopped");
  }, [camera.id, clearOverlay]);

  const handleResetTracking = useCallback(async () => {
    try {
      await api.resetCameraTracking(Number(camera.id));
    } catch {
      // ignore if backend unavailable
    }
    setActiveTracks([]);
    setDetections([]);
    setPpeCompliance([]);
    setZoneOccupants({});
    setZoneEvents([]);
    setActivityDetections([]);
    setLatestResult((prev) =>
      prev
        ? {
            ...prev,
            active_person_count: 0,
            unique_person_count: 0,
            active_tracks: [],
            detections: [],
          }
        : null,
    );
    clearOverlay();
  }, [camera.id, clearOverlay]);

  const stopAll = useCallback(async () => {
    stopBrowserWebcam();
    if (sourceMode === "backend_stream") {
      await stopBackendSession();
    } else {
      await handleResetTracking();
    }
  }, [handleResetTracking, sourceMode, stopBackendSession, stopBrowserWebcam]);

  // Cleanup when switching cameras or unmounting
  useEffect(() => {
    const activeCamId = Number(camera.id);
    setLatestResult(null);
    setDetections([]);
    setActiveTracks([]);
    setPpeCompliance([]);
    setZoneEvents([]);
    setZoneOccupants({});
    setActivityDetections([]);
    setStreamTicket(undefined);
    setErrorMsg(null);
    setCamStatus("disconnected");
    setInferenceStatus("idle");
    clearOverlay();
    return () => {
      stopBrowserWebcam();
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
      if (backendActiveRef.current) {
        backendActiveRef.current = false;
        void api.stopCameraSession(activeCamId).catch(() => {});
      }
    };
  }, [camera.id, clearOverlay, stopBrowserWebcam]);

  // Keep selectedDeviceIdRef in sync without re-running enumerateDevices on every selection
  useEffect(() => {
    selectedDeviceIdRef.current = selectedDeviceId;
  }, [selectedDeviceId]);

  // Sync fullscreen state when user exits with Escape key
  useEffect(() => {
    const onFullscreenChange = () => {
      setIsFullscreen(Boolean(document.fullscreenElement));
    };
    document.addEventListener("fullscreenchange", onFullscreenChange);
    return () => document.removeEventListener("fullscreenchange", onFullscreenChange);
  }, []);

  // Enumerate available video input devices
  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const all = await navigator.mediaDevices.enumerateDevices();
      const cams = all.filter((d) => d.kind === "videoinput");
      setDevices(cams);
      if (!selectedDeviceIdRef.current && cams.length > 0) {
        setSelectedDeviceId(cams[0].deviceId);
      }
    } catch {
      // ignore before permission
    }
  }, []);

  useEffect(() => {
    void refreshDevices();
  }, [refreshDevices]);

  // Redraw overlay whenever latest result updates
  useEffect(() => {
    if (latestResult) drawBoxes(latestResult);
  }, [latestResult, drawBoxes]);

  const captureAndInfer = useCallback(async () => {
    const video = videoRef.current;
    if (!video || video.readyState < 2 || inFlightRef.current) return;
    inFlightRef.current = true;
    try {
      let canvas = captureCanvasRef.current;
      if (!canvas) {
        canvas = document.createElement("canvas");
        captureCanvasRef.current = canvas;
      }
      // Keep capture resolution moderate for fast CPU inference
      const w = Math.min(640, video.videoWidth || 640);
      const h = Math.round(((video.videoHeight || 480) / (video.videoWidth || 640)) * w);
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.drawImage(video, 0, 0, w, h);

      const blob = await new Promise<Blob | null>((resolve) =>
        canvas!.toBlob(resolve, "image/jpeg", 0.78),
      );
      if (!blob) return;

      const res = await api.inferFrame(Number(camera.id), blob, undefined, true);
      setLatestResult(res);
      setDetections(res.detections);
      setActiveTracks(res.active_tracks ?? []);
      setPpeCompliance(res.person_ppe_compliance ?? []);
      if (res.zone_occupants) setZoneOccupants(res.zone_occupants);
      if (res.zone_events && res.zone_events.length > 0) {
        setZoneEvents((prev) => [...res.zone_events!, ...prev].slice(0, 8));
      }
      if (res.activity_detections && res.activity_detections.length > 0) {
        setActivityDetections((prev) => [...res.activity_detections!, ...prev].slice(0, 8));
      }
      setInferenceStatus("running");
      setErrorMsg(null);
    } catch (err) {
      setInferenceStatus("error");
      setErrorMsg(err instanceof Error ? err.message : "Inference request failed.");
    } finally {
      inFlightRef.current = false;
    }
  }, [camera.id]);

  // Apply inferenceFps changes live during active browser webcam capture
  useEffect(() => {
    if (sourceMode !== "browser_webcam" || camStatus !== "connected") return;
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
    }
    const intervalMs = Math.max(300, Math.round(1000 / inferenceFps));
    timerRef.current = window.setInterval(() => {
      void captureAndInfer();
    }, intervalMs);
    return () => {
      if (timerRef.current !== null) {
        window.clearInterval(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [inferenceFps, sourceMode, camStatus, captureAndInfer]);

  const startBrowserWebcam = async () => {
    setErrorMsg(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setCamStatus("error");
      setErrorMsg("Browser webcam API (getUserMedia) is unavailable in this browser or context.");
      return;
    }
    setCamStatus("connecting");
    try {
      const constraints: MediaStreamConstraints = {
        video: selectedDeviceId
          ? { deviceId: { exact: selectedDeviceId }, width: { ideal: 640 }, height: { ideal: 480 } }
          : { width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false,
      };
      const stream = await navigator.mediaDevices.getUserMedia(constraints);
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      // Detect unexpected device disconnect
      stream.getVideoTracks().forEach((track) => {
        track.onended = () => {
          setErrorMsg("Webcam disconnected or stopped by browser.");
          stopBrowserWebcam();
        };
      });
      await refreshDevices();
      // Reset tracker state cleanly at start of every browser webcam session
      await handleResetTracking();
      setCamStatus("connected");
      setInferenceStatus("running");

      const intervalMs = Math.max(300, Math.round(1000 / inferenceFps));
      timerRef.current = window.setInterval(() => {
        void captureAndInfer();
      }, intervalMs);
    } catch (err) {
      setCamStatus("error");
      setInferenceStatus("idle");
      const msg =
        err instanceof DOMException && err.name === "NotAllowedError"
          ? "Camera permission denied. Allow camera access in your browser settings."
          : err instanceof Error
            ? err.message
            : "Unable to access webcam.";
      setErrorMsg(msg);
    }
  };

  const startBackendSession = async () => {
    setErrorMsg(null);
    setCamStatus("connecting");
    try {
      const status = await api.startCameraSession(Number(camera.id), {
        source_override: backendSourceOverride.trim() || undefined,
        inference_fps: inferenceFps,
        run_inference: true,
      });
      // Issue short-lived single-use tickets so long-lived credentials never enter WS or <img> URLs
      const [wsTicketRes, imgTicketRes] = await Promise.all([
        api.issueWsTicket(Number(camera.id), "ws").catch(() => null),
        api.issueWsTicket(Number(camera.id), "stream").catch(() => null),
      ]);
      backendActiveRef.current = true;
      setStreamTicket(imgTicketRes?.ticket);
      setCamStatus(status.connection_status === "error" ? "error" : "connected");
      setInferenceStatus("running");

      const ws = new WebSocket(getCameraWsUrl(Number(camera.id), wsTicketRes?.ticket));
      wsRef.current = ws;
      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === "inference" && msg.data) {
            const payload = msg.data as ApiInferenceResponse;
            setLatestResult(payload);
            setDetections(payload.detections);
            setActiveTracks(payload.active_tracks ?? []);
            setPpeCompliance(payload.person_ppe_compliance ?? []);
            if (payload.zone_occupants) setZoneOccupants(payload.zone_occupants);
            if (payload.zone_events && payload.zone_events.length > 0) {
              setZoneEvents((prev) => [...payload.zone_events!, ...prev].slice(0, 8));
            }
            if (payload.activity_detections && payload.activity_detections.length > 0) {
              setActivityDetections((prev) => [...payload.activity_detections!, ...prev].slice(0, 8));
            }
            setInferenceStatus("running");
          } else if (msg.type === "session_status" && msg.data) {
            if (msg.data.last_error) setErrorMsg(msg.data.last_error);
            if (msg.data.connection_status === "error") setCamStatus("error");
            if (msg.data.connection_status === "disconnected") setCamStatus("disconnected");
          }
        } catch {
          // ignore malformed event
        }
      };
      ws.onerror = () => {
        setErrorMsg("WebSocket connection error for camera telemetry.");
      };
      ws.onclose = (ev) => {
        if (wsRef.current === ws) {
          wsRef.current = null;
          if (backendActiveRef.current) {
            setCamStatus("disconnected");
            setInferenceStatus("stopped");
            if (ev.code === 1008) {
              setErrorMsg("Camera telemetry connection rejected (authentication or origin check failed).");
            }
          }
        }
      };
    } catch (err) {
      setCamStatus("error");
      setInferenceStatus("error");
      setErrorMsg(err instanceof Error ? err.message : "Failed to start backend camera session.");
    }
  };

  const toggleFullscreen = async () => {
    if (!containerRef.current) return;
    try {
      if (!document.fullscreenElement) {
        await containerRef.current.requestFullscreen();
        setIsFullscreen(true);
      } else {
        await document.exitFullscreen();
        setIsFullscreen(false);
      }
    } catch {
      // ignore fullscreen restrictions
    }
  };

  const unsupportedClasses =
    latestResult?.unsupported_classes ?? modelInfo?.unsupported_target_classes ?? [];

  return (
    <div className="space-y-4">
      {/* Controls Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-[#F4F8F9] p-3">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              void stopAll();
              setSourceMode("browser_webcam");
            }}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold cursor-pointer",
              sourceMode === "browser_webcam"
                ? "bg-[#209F9A] text-white"
                : "bg-white text-[#202B46]",
            )}
          >
            <Camera className="h-3.5 w-3.5" />
            Browser Webcam
          </button>
          <button
            type="button"
            onClick={() => {
              void stopAll();
              setSourceMode("backend_stream");
            }}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold cursor-pointer",
              sourceMode === "backend_stream"
                ? "bg-[#209F9A] text-white"
                : "bg-white text-[#202B46]",
            )}
          >
            <Server className="h-3.5 w-3.5" />
            Backend USB / RTSP
          </button>

          {sourceMode === "browser_webcam" ? (
            <select
              value={selectedDeviceId}
              onChange={(e) => setSelectedDeviceId(e.target.value)}
              aria-label="Select webcam device"
              className="h-8 rounded-full border border-[#dce8eb] bg-white px-3 text-xs text-[#202B46] max-w-[200px]"
            >
              {devices.length === 0 ? (
                <option value="">Default Webcam</option>
              ) : (
                devices.map((d, idx) => (
                  <option key={d.deviceId || idx} value={d.deviceId}>
                    {d.label || `Webcam ${idx + 1}`}
                  </option>
                ))
              )}
            </select>
          ) : (
            <input
              type="text"
              value={backendSourceOverride}
              onChange={(e) => setBackendSourceOverride(e.target.value)}
              placeholder="Optional: 0 (USB) or RTSP on server"
              className="h-8 rounded-full border border-[#dce8eb] bg-white px-3 text-xs text-[#202B46] w-56"
            />
          )}

          <select
            value={inferenceFps}
            onChange={(e) => setInferenceFps(Number(e.target.value))}
            aria-label="Inference frame rate"
            className="h-8 rounded-full border border-[#dce8eb] bg-white px-2.5 text-xs text-[#202B46]"
          >
            <option value={0.5}>0.5 FPS</option>
            <option value={1}>1 FPS</option>
            <option value={1.5}>1.5 FPS</option>
            <option value={2}>2 FPS</option>
            <option value={3}>3 FPS</option>
          </select>
        </div>

        <div className="flex items-center gap-2">
          {camStatus === "connected" || camStatus === "connecting" ? (
            <Button variant="destructive" size="sm" onClick={() => void stopAll()}>
              <Square className="h-3.5 w-3.5 fill-current" />
              Stop Camera
            </Button>
          ) : (
            <Button
              size="sm"
              onClick={() =>
                sourceMode === "browser_webcam"
                  ? void startBrowserWebcam()
                  : void startBackendSession()
              }
            >
              <Play className="h-3.5 w-3.5 fill-current" />
              Start Camera
            </Button>
          )}
          <Button
            variant="outline"
            size="sm"
            className="h-8 text-xs"
            onClick={() => void handleResetTracking()}
            title="Reset ByteTrack session IDs for this camera"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset Tracking
          </Button>
          <Button variant="outline" size="icon" className="h-8 w-8" onClick={() => void toggleFullscreen()} aria-label="Toggle fullscreen">
            {isFullscreen ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
          </Button>
        </div>
      </div>

      {/* Step 4.2: Honest PPE Model Status Banner */}
      <div
        className={cn(
          "flex flex-wrap items-center justify-between gap-2 rounded-2xl px-4 py-2.5 text-xs",
          ppeModelInfo?.status === "loaded"
            ? "bg-[#DDF6F8]/70 text-[#202B46]"
            : ppeModelInfo?.status === "unavailable"
              ? "bg-safety-emergency-bg text-safety-emergency"
              : "bg-[#fef7db] text-[#202B46]",
        )}
      >
        <div className="flex items-start gap-2">
          <Shield className="h-4 w-4 shrink-0 mt-0.5 text-[#209F9A]" />
          <span>
            <strong className="font-semibold">
              {ppeModelInfo?.status === "loaded"
                ? "PPE model loaded"
                : ppeModelInfo?.status === "unavailable"
                  ? "PPE detection unavailable"
                  : "PPE model pending"}
            </strong>
            {ppeModelInfo?.status === "loaded"
              ? ` — Supporting: ${ppeModelInfo.supported_ppe_classes.join(", ")}${
                  ppeModelInfo.unsupported_ppe_classes.length
                    ? ` (Missing: ${ppeModelInfo.unsupported_ppe_classes.join(", ")})`
                    : ""
                }`
              : ` — ${
                  ppeModelInfo?.error ??
                  "Configure PPE_MODEL_PATH in backend/.env with trained helmet & safety_vest weights."
                }`}
          </span>
        </div>
        <Button
          variant="outline"
          size="sm"
          className="h-7 bg-white text-[#202B46] text-[11px]"
          onClick={() => void loadPpeInfo()}
        >
          <RefreshCw className="h-3 w-3" />
          Check PPE
        </Button>
      </div>

      {/* Model Load Error Banner (e.g., missing VC++ runtime or weights) */}
      {modelInfo?.error && (
        <div className="flex flex-wrap items-start justify-between gap-2 rounded-2xl bg-safety-emergency-bg px-4 py-2.5 text-xs text-safety-emergency">
          <div className="flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>
              <strong className="font-semibold">YOLO model failed to load:</strong>{" "}
              {modelInfo.error}
            </span>
          </div>
          <Button variant="outline" size="sm" className="h-7 bg-white text-[#202B46] text-[11px]" onClick={onRefreshModelInfo}>
            <RefreshCw className="h-3 w-3" />
            Retry Load
          </Button>
        </div>
      )}

      {/* Unsupported Model Classes Banner */}
      {!modelInfo?.error && unsupportedClasses.length > 0 && (
        <div className="flex flex-wrap items-start justify-between gap-2 rounded-2xl bg-[#fef7db] px-4 py-2.5 text-xs text-[#202B46]">
          <div className="flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 text-[#a87908] mt-0.5" />
            <span>
              <strong className="font-semibold">Loaded model does not support all target classes:</strong>{" "}
              Currently missing{" "}
              <span className="font-semibold">{unsupportedClasses.join(", ")}</span>. Custom-trained
              weights are required for those classes (see{" "}
              <code className="rounded bg-white/70 px-1">datasets/worker_safety/README.md</code>).
            </span>
          </div>
          <Button variant="outline" size="sm" className="h-7 bg-white text-[11px]" onClick={onRefreshModelInfo}>
            <RefreshCw className="h-3 w-3" />
            Check Model
          </Button>
        </div>
      )}

      {errorMsg && (
        <div className="flex items-center gap-2 rounded-2xl bg-safety-emergency-bg px-4 py-2.5 text-xs text-safety-emergency">
          <VideoOff className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-12">
        {/* Live Video + Aligned Bounding-Box Canvas */}
        <div
          ref={containerRef}
          className="relative overflow-hidden rounded-2xl bg-[#202B46] lg:col-span-8 min-h-[300px] flex items-center justify-center"
        >
          {sourceMode === "browser_webcam" ? (
            <video
              ref={videoRef}
              playsInline
              muted
              className={cn(
                "w-full h-full max-h-[460px] object-contain",
                camStatus !== "connected" && "hidden",
              )}
            />
          ) : (
            <img
              ref={imgRef}
              src={camStatus === "connected" ? getCameraStreamUrl(Number(camera.id), streamTicket) : undefined}
              alt={camera.name}
              className={cn(
                "w-full h-full max-h-[460px] object-contain",
                camStatus !== "connected" && "hidden",
              )}
            />
          )}

          <canvas
            ref={overlayRef}
            className="pointer-events-none absolute inset-0 m-auto max-h-[460px]"
          />

          {camStatus !== "connected" && (
            <div className="flex flex-col items-center justify-center px-6 py-16 text-center text-white">
              <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-white/10 text-[#DDF6F8]">
                <Camera className="h-6 w-6" />
              </div>
              <p className="text-sm font-semibold">
                {camStatus === "connecting"
                  ? "Connecting to camera..."
                  : camStatus === "error"
                    ? "Camera connection failed"
                    : "No live video stream active"}
              </p>
              <p className="mt-1 max-w-sm text-xs text-white/70">
                {sourceMode === "browser_webcam"
                  ? "Click Start Camera to grant browser webcam permission and send frames to /api/vision/infer."
                  : "Click Start Camera to open a backend OpenCV USB/RTSP capture session."}
              </p>
            </div>
          )}

          <div className="absolute left-3 top-3 flex flex-wrap gap-1.5">
            <span className="rounded-full bg-black/50 px-2.5 py-0.5 text-[10px] font-semibold text-white backdrop-blur-xs">
              {camera.code} · {camera.zoneName}
            </span>
            <span
              className={cn(
                "rounded-full px-2.5 py-0.5 text-[10px] font-semibold",
                camStatus === "connected"
                  ? "bg-[#209F9A] text-white"
                  : camStatus === "error"
                    ? "bg-[#e05252] text-white"
                    : "bg-white/20 text-white",
              )}
            >
              Cam: {camStatus}
            </span>
          </div>
        </div>

        {/* Live Detection & Tracking Side Panel */}
        <Card className="lg:col-span-4 flex flex-col">
          <CardContent className="p-4 flex-1 flex flex-col space-y-3">
            <div className="grid grid-cols-3 gap-2 text-xs">
              <div className="rounded-xl bg-[#DDF6F8]/60 p-2.5">
                <p className="flex items-center gap-1 text-[10px] text-[#18827E]">
                  <Users className="h-3 w-3" /> In Frame
                </p>
                <p className="text-xl font-bold text-[#202B46] tabular-nums">
                  {latestResult?.active_person_count ?? latestResult?.worker_count ?? 0}
                </p>
              </div>
              <div className="rounded-xl bg-[#fef7db]/80 p-2.5">
                <p className="flex items-center gap-1 text-[10px] text-[#8a6105]">
                  <UserCheck className="h-3 w-3" /> Unique IDs
                </p>
                <p className="text-xl font-bold text-[#202B46] tabular-nums">
                  {latestResult?.unique_person_count ?? 0}
                </p>
              </div>
              <div className="rounded-xl bg-[#F4F8F9] p-2.5">
                <p className="flex items-center gap-1 text-[10px] text-muted-foreground">
                  <Cpu className="h-3 w-3" /> Latency
                </p>
                <p className="text-xl font-bold text-[#202B46] tabular-nums">
                  {latestResult ? `${latestResult.processing_time_ms.toFixed(0)}ms` : "—"}
                </p>
              </div>
            </div>

            <div className="rounded-xl bg-[#F4F8F9] px-3 py-2 text-[10px] leading-snug text-muted-foreground">
              <strong className="text-[#202B46]">ByteTrack Session IDs:</strong> Temporary camera
              tracking IDs only — <strong>not</strong> registered worker identities.
            </div>

            <div className="flex flex-wrap items-center justify-between gap-1 text-[11px] text-muted-foreground">
              <span>Inference: <strong className="text-[#202B46]">{inferenceStatus}</strong></span>
              <span>
                Model:{" "}
                <strong className="text-[#202B46]">
                  {latestResult?.model_name ?? modelInfo?.model_path ?? "Not loaded"}
                </strong>
              </span>
            </div>

            <div className="border-t border-[#edf3f5] pt-2">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                Active Person Tracks ({activeTracks.length})
              </p>
              {activeTracks.length === 0 ? (
                <p className="rounded-xl bg-[#F4F8F9] p-2.5 text-xs text-muted-foreground">
                  No persons currently tracked on this camera.
                </p>
              ) : (
                <div className="max-h-[120px] space-y-1.5 overflow-y-auto pr-1">
                  {activeTracks.map((tr) => {
                    const comp = ppeCompliance.find((c) => c.track_id === tr.track_id);
                    const itemMeta: Array<{ key: string; label: string; legacyVal?: string; legacyConf?: number | null }> = [
                      { key: "safety_helmet", label: "Helmet", legacyVal: comp?.helmet_status, legacyConf: comp?.helmet_confidence },
                      { key: "safety_gloves", label: "Gloves", legacyVal: comp?.gloves_status, legacyConf: comp?.gloves_confidence },
                      { key: "safety_shoes", label: "Shoes", legacyVal: comp?.shoes_status, legacyConf: comp?.shoes_confidence },
                      { key: "reflective_safety_jacket", label: "Jacket", legacyVal: comp?.reflective_jacket_status ?? comp?.safety_vest_status, legacyConf: comp?.reflective_jacket_confidence ?? comp?.safety_vest_confidence },
                    ];
                    const resolveStatus = (entryKey: string, legacyVal?: string) => {
                      const st = comp?.items?.[entryKey]?.status ?? legacyVal ?? "model_unavailable";
                      if (st === "detected" || st === "compliant") return { text: "Compliant", variant: "safe" as const };
                      if (st === "not_detected" || st === "violation") return { text: "Violation", variant: "critical" as const };
                      if (st === "uncertain") return { text: "Uncertain", variant: "warning" as const };
                      if (st === "not_visible") return { text: "Not visible", variant: "outline" as const };
                      return { text: "Model unavailable", variant: "yellow" as const };
                    };
                    return (
                      <div
                        key={tr.track_id}
                        className="rounded-xl bg-[#DDF6F8]/40 px-3 py-2 text-xs space-y-1.5"
                      >
                        <div className="flex items-center justify-between">
                          <div>
                            <p className="font-bold text-[#202B46]">Track ID #{tr.track_id}</p>
                            <p className="text-[10px] text-muted-foreground tabular-nums">
                              {tr.frames_seen} frame{tr.frames_seen === 1 ? "" : "s"} ·{" "}
                              {formatShortTime(tr.last_seen_at)}
                            </p>
                          </div>
                          <Badge variant="teal">{(tr.confidence * 100).toFixed(0)}%</Badge>
                        </div>
                        <div className="grid grid-cols-2 gap-1">
                          {itemMeta.map(({ key, label, legacyVal, legacyConf }) => {
                            const info = resolveStatus(key, legacyVal);
                            const conf = comp?.items?.[key]?.confidence ?? legacyConf ?? null;
                            const confirmed = comp?.items?.[key]?.confirmed === true && info.text === "Violation";
                            return (
                              <Badge
                                key={key}
                                variant={info.variant}
                                className="justify-between text-[10px] px-2 py-0.5 font-medium"
                                title={comp?.items?.[key]?.reason ?? ""}
                              >
                                <span>
                                  {label}: {info.text}
                                  {confirmed ? "!" : ""}
                                </span>
                                {conf !== null && info.text !== "Model unavailable" && info.text !== "Not visible" && (
                                  <span className="ml-1 opacity-80 tabular-nums">
                                    {(conf * 100).toFixed(0)}%
                                  </span>
                                )}
                              </Badge>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="border-t border-[#edf3f5] pt-2">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                Safety Zone Events ({zoneEvents.length}) · {cameraZones.length} active zone
                {cameraZones.length === 1 ? "" : "s"}
              </p>
              {zoneEvents.length === 0 ? (
                <p className="rounded-xl bg-[#F4F8F9] p-2 text-[11px] text-muted-foreground">
                  {Object.values(zoneOccupants).flat().length > 0
                    ? `${Object.values(zoneOccupants).flat().length} tracked person(s) inside zone.`
                    : "No zone entry/exit events yet."}
                </p>
              ) : (
                <div className="max-h-[100px] space-y-1 overflow-y-auto pr-1">
                  {zoneEvents.map((ev, i) => (
                    <div
                      key={`${ev.event_id ?? ev.id}-${i}`}
                      className="rounded-lg bg-safety-emergency-bg/70 px-2.5 py-1.5 text-[10px] text-[#202B46]"
                    >
                      <span className="font-semibold">{ev.event_type}</span>: Track #{ev.track_id} in{" "}
                      {ev.safety_zone_name}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="border-t border-[#edf3f5] pt-2">
              <div className="flex items-center justify-between mb-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Unsafe Activities ({activityDetections.length})
                </p>
                {activityStatus && (
                  <span className="text-[10px] text-[#8a6105] font-medium">
                    Fall: Unavailable
                  </span>
                )}
              </div>
              {activityDetections.length === 0 ? (
                <p className="rounded-xl bg-[#F4F8F9] p-2 text-[11px] text-muted-foreground">
                  Monitoring supported activities (mobile phone usage, running). Fall detection
                  unavailable (pose/action model required).
                </p>
              ) : (
                <div className="max-h-[110px] space-y-1 overflow-y-auto pr-1">
                  {activityDetections.map((act, idx) => (
                    <div
                      key={`${act.id ?? "live"}-${act.activity_type}-${idx}`}
                      className="flex items-center justify-between gap-2 rounded-lg bg-[#fef7db]/70 px-2.5 py-1.5 text-[10px]"
                    >
                      <div className="min-w-0">
                        <p className="font-semibold text-[#202B46] truncate">
                          {act.activity_type.replace(/_/g, " ")} · Track #{act.track_id ?? "—"}
                        </p>
                        <p className="text-[#8a6105]">
                          {act.verification_status} · {(act.confidence * 100).toFixed(0)}%
                        </p>
                      </div>
                      <Badge
                        variant={act.severity === "emergency" ? "emergency" : act.severity === "critical" ? "critical" : "warning"}
                        className="text-[9px] px-1.5 py-0"
                      >
                        {act.severity}
                      </Badge>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="border-t border-[#edf3f5] pt-2 flex-1 min-h-0">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-2">
                Frame Detections ({detections.length})
              </p>
              {detections.length === 0 ? (
                <p className="rounded-xl bg-[#F4F8F9] p-3 text-xs text-muted-foreground">
                  No detections returned for the current frame.
                </p>
              ) : (
                <div className="max-h-[150px] space-y-1.5 overflow-y-auto pr-1">
                  {detections.map((d, idx) => (
                    <div
                      key={d.detection_id ?? `${d.class_name}-${d.track_id ?? "none"}-${idx}`}
                      className="flex items-center justify-between rounded-xl border border-[#edf3f5] px-3 py-2 text-xs"
                    >
                      <div>
                        <p className="font-semibold text-[#202B46]">
                          {d.track_id != null ? `ID #${d.track_id} · ` : ""}
                          {d.class_name}
                        </p>
                        <p className="text-[10px] text-muted-foreground tabular-nums">
                          {d.detection_id != null ? `DB #${d.detection_id}` : "Live (throttled)"} ·{" "}
                          {formatShortTime(d.detected_at)}
                        </p>
                      </div>
                      <Badge variant={d.class_name === "person" ? "teal" : "yellow"}>
                        {(d.confidence * 100).toFixed(1)}%
                      </Badge>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
