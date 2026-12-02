import { useCallback, useEffect, useState } from "react";
import type { ApiEnvelope, TimelineProject, VideoExport } from "../../shared/contracts/api";

const API = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";
async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.error?.message ?? `Request failed (${response.status})`);
  return (body as ApiEnvelope<T>).data;
}

export default function VideoExportPanel({ timeline, busy, setBusy }: { timeline: TimelineProject; busy: boolean; setBusy: (value: boolean) => void }) {
  const [exports, setExports] = useState<VideoExport[]>([]);
  const [resolution, setResolution] = useState("1920x1080");
  const [fps, setFps] = useState<24 | 30>(24);
  const [bitrate, setBitrate] = useState(8000);
  const [quality, setQuality] = useState(23);
  const [error, setError] = useState("");
  const active = exports.some((item) => item.status === "queued" || item.status === "running");
  const reload = useCallback(async () => {
    try { setExports(await api<VideoExport[]>(`/api/v1/timelines/${timeline.id}/exports`)); setError(""); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load export history."); }
  }, [timeline.id]);
  useEffect(() => { void reload(); }, [reload]);
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => void reload(), 1200);
    return () => window.clearInterval(timer);
  }, [active, reload]);
  async function createExport() {
    const [width, height] = resolution.split("x").map(Number);
    setBusy(true); setError("");
    try {
      const result = await api<VideoExport>(`/api/v1/timelines/${timeline.id}/exports`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ expected_revision: timeline.revision, width, height, fps, video_bitrate_kbps: bitrate, quality_crf: quality }) });
      setExports((old) => [result, ...old]); void reload();
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not queue the final export."); }
    finally { setBusy(false); }
  }
  async function action(exportId: string, operation: "cancel" | "retry") {
    setBusy(true); setError("");
    try { const result = await api<VideoExport>(`/api/v1/video-exports/${exportId}/${operation}`, { method: "POST" }); setExports((old) => old.map((item) => item.id === exportId ? result : item)); void reload(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : `Could not ${operation} this export.`); }
    finally { setBusy(false); }
  }
  return <section className="panel export-panel">
    <div className="export-heading"><div><h2>Render and export</h2><p>Build a validated MP4 and aligned SRT from this saved timeline.</p></div><span>{timeline.duration_ms ? `${(timeline.duration_ms / 1000).toFixed(2)} s timeline` : "Empty timeline"}</span></div>
    <div className="export-settings">
      <label>Resolution<select value={resolution} onChange={(event) => setResolution(event.target.value)}><option value="1920x1080">1920 × 1080 · Full HD</option><option value="1280x720">1280 × 720 · HD</option><option value="640x360">640 × 360 · Preview</option></select></label>
      <label>Frame rate<select value={fps} onChange={(event) => setFps(Number(event.target.value) as 24 | 30)}><option value={24}>24 fps</option><option value={30}>30 fps</option></select></label>
      <label>Video bitrate · kbps<input type="number" min={500} max={40000} step={500} value={bitrate} onChange={(event) => setBitrate(Number(event.target.value))} /></label>
      <label>Quality · CRF<input type="number" min={18} max={35} value={quality} onChange={(event) => setQuality(Number(event.target.value))} /><small>Lower CRF keeps more detail.</small></label>
      <button className="primary-button" disabled={busy || active || !timeline.duration_ms || !timeline.tracks.some((track) => track.track_type === "video" && track.clips.length)} onClick={() => void createExport()}>{busy ? "Working…" : "Create final MP4 export"}</button>
    </div>
    <p className="export-note">Uses H.264 video, AAC stereo audio, 16:9 output and a UTF-8 SRT sidecar. Encoding runs locally. FFprobe must confirm the completed file’s streams, dimensions, frame rate and duration before StoryForge records success.</p>
    {error && <div className="video-alert video-error" role="alert">{error}</div>}
    <div className="export-history-heading"><h3>Export history</h3><button className="text-button" onClick={() => void reload()}>Refresh</button></div>
    {exports.length ? <div className="export-history">{exports.map((item) => <article className="export-row" key={item.id}>
      <div className="export-row-head"><strong>{item.settings.width} × {item.settings.height} · {item.settings.fps} fps · {item.settings.video_bitrate_kbps} kbps</strong><span className={`status-pill status-${item.status}`}>{item.status.replaceAll("_", " ")}</span></div>
      {(item.status === "running" || item.status === "queued") && <div className="export-progress"><progress value={item.progress} max={100} /><span>{item.progress}%</span></div>}
      {item.error_message && <p className="export-error">{item.error_message}</p>}
      {item.status === "completed" && <div className="export-downloads">{item.output_asset_id && <a href={`${API}/api/v1/assets/${item.output_asset_id}/download`}>Download MP4</a>}{item.subtitle_asset_id && <a href={`${API}/api/v1/assets/${item.subtitle_asset_id}/download`}>Download SRT</a>}{item.metadata_asset_id && <a href={`${API}/api/v1/assets/${item.metadata_asset_id}/download`}>Export metadata</a>}<small>FFprobe validated · {Number(item.metadata?.duration_ms ?? 0) / 1000}s · awaiting human review where required</small></div>}
      <div className="export-row-actions">{(item.status === "queued" || item.status === "running") && <button className="quiet-button" disabled={busy} onClick={() => void action(item.id, "cancel")}>Cancel export</button>}{(item.status === "failed" || item.status === "interrupted") && <button className="quiet-button" disabled={busy || active} onClick={() => void action(item.id, "retry")}>Retry safely</button>}</div>
      <small className="export-created">{new Date(item.created_at).toLocaleString()} · revision {item.timeline_revision}</small>
    </article>)}</div> : <p className="export-note">No exports yet. Queue an export to create a final video from the current saved revision.</p>}
  </section>;
}
