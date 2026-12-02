import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ApiEnvelope, AudioTake, Project, ProjectAsset, ProjectAssetVersion, TimelineClip, TimelineProject, TimelineTrack, TimelineTrackType } from "../../shared/contracts/api";
import VideoExportPanel from "./VideoExportPanel";
import "./video-export.css";
import "./video-editor.css";

const API = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";
type MediaChoice = { id: string; label: string; assetType: string; mimeType: string; durationMs?: number; audioTake: boolean; url?: string };
type ClipEdit = { start_ms: number; source_in_ms: number; duration_ms: number; volume: number };
type SubtitleCue = { start: number; end: number; text: string };

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.error?.message ?? `Request failed (${response.status})`);
  return (body as ApiEnvelope<T>).data;
}
function msLabel(value: number): string { return `${(value / 1000).toFixed(3)}s`; }
function timestamp(value: number): string { const sec = Math.floor(value / 1000); const h = Math.floor(sec / 3600); const m = Math.floor((sec % 3600) / 60); return `${h ? `${h}:` : ""}${String(m).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`; }
function swap<T>(items: T[], a: number, b: number): T[] { const next = [...items]; [next[a], next[b]] = [next[b], next[a]]; return next; }
function parseSubtitle(text: string): SubtitleCue[] {
  const blocks = text.replace(/^WEBVTT[^\n]*\n/i, "").split(/\r?\n\s*\r?\n/);
  const cues: SubtitleCue[] = [];
  for (const block of blocks) {
    const time = block.match(/(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3})/);
    if (!time) continue;
    const parse = (raw: string) => { const [clock, millis] = raw.replace(",", ".").split("."); const [h, m, s] = clock.split(":").map(Number); return ((h * 3600 + m * 60 + s) * 1000) + Number((millis + "00").slice(0, 3)); };
    const lines = block.split(/\r?\n/); const index = lines.findIndex((line) => line.includes("-->"));
    cues.push({ start: parse(time[1]), end: parse(time[2]), text: lines.slice(index + 1).join(" ").trim() });
  }
  return cues;
}

export default function VideoEditor({ projects, selectedProject }: { projects: Project[]; selectedProject: string }) {
  const [timelineRows, setTimelineRows] = useState<TimelineProject[]>([]);
  const [timelineId, setTimelineId] = useState("");
  const [timeline, setTimeline] = useState<TimelineProject | null>(null);
  const [choices, setChoices] = useState<MediaChoice[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [timelineName, setTimelineName] = useState("");
  const [newTimelineName, setNewTimelineName] = useState("");
  const [newTrackType, setNewTrackType] = useState<TimelineTrackType>("video");
  const [newTrackName, setNewTrackName] = useState("");
  const [addSources, setAddSources] = useState<Record<string, string>>({});
  const [addStarts, setAddStarts] = useState<Record<string, number>>({});
  const [clipEdits, setClipEdits] = useState<Record<string, ClipEdit>>({});
  const [moveTargets, setMoveTargets] = useState<Record<string, string>>({});
  const [trackVolumes, setTrackVolumes] = useState<Record<string, number>>({});
  const [playhead, setPlayhead] = useState(0);
  const playheadRef = useRef(0);
  const [playing, setPlaying] = useState(false);
  const videoRefs = useRef<Record<string, HTMLVideoElement | null>>({});
  const audioRefs = useRef<Record<string, HTMLAudioElement | null>>({});
  const [subtitleCues, setSubtitleCues] = useState<Record<string, SubtitleCue[]>>({});

  const projectName = projects.find((project) => project.id === selectedProject)?.name ?? "";
  const allClips = useMemo(() => timeline?.tracks.flatMap((track) => track.clips.map((clip) => ({ track, clip }))) ?? [], [timeline]);
  const visibleDuration = Math.max(timeline?.duration_ms ?? 0, 10_000);
  const seconds = visibleDuration / 1000;
  const pxPerSecond = seconds <= 180 ? 48 : seconds <= 1800 ? 8 : 1;
  const rulerWidth = Math.min(60_000, Math.max(700, seconds * pxPerSecond));
  const rulerStep = seconds <= 60 ? 5 : seconds <= 300 ? 15 : seconds <= 3600 ? 60 : 600;
  const rulerMarks = Array.from({ length: Math.floor(seconds / rulerStep) + 2 }, (_, i) => i * rulerStep).filter((item) => item <= seconds + rulerStep);
  const videoClip = [...allClips].filter(({ track, clip }) => track.track_type === "video" && clip.media_status === "available" && playhead >= clip.start_ms && playhead < clip.end_ms).sort((a, b) => a.track.track_order - b.track.track_order).at(-1)?.clip;
  const captions = allClips.flatMap(({ track, clip }) => {
    if (track.track_type !== "subtitles" || clip.media_status !== "available") return [];
    const sourceTime = clip.source_in_ms + playhead - clip.start_ms;
    return (subtitleCues[clip.id] ?? []).filter((cue) => sourceTime >= cue.start && sourceTime < cue.end).map((cue) => cue.text);
  });

  const refreshTimeline = useCallback(async (id = timelineId) => {
    if (!id) { setTimeline(null); return; }
    try {
      const fresh = await api<TimelineProject>(`/api/v1/timelines/${id}`);
      setTimeline(fresh); setTimelineName(fresh.name);
      setClipEdits(Object.fromEntries(fresh.tracks.flatMap((track) => track.clips.map((clip) => [clip.id, { start_ms: clip.start_ms, source_in_ms: clip.source_in_ms, duration_ms: clip.duration_ms, volume: clip.volume }]))));
      setTrackVolumes(Object.fromEntries(fresh.tracks.map((track) => [track.id, track.volume])));
      setPlayhead((value) => Math.min(value, fresh.duration_ms));
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not open timeline."); }
  }, [timelineId]);

  const loadProject = useCallback(async () => {
    setError(""); setTimeline(null);
    if (!selectedProject) { setTimelineRows([]); setTimelineId(""); setChoices([]); return; }
    try {
      const [timelineList, assets, takes] = await Promise.all([
        api<TimelineProject[]>(`/api/v1/projects/${selectedProject}/timelines`),
        api<ProjectAsset[]>(`/api/v1/projects/${selectedProject}/assets`),
        api<AudioTake[]>(`/api/v1/projects/${selectedProject}/audio/takes?limit=100`),
      ]);
      const assetChoices = await Promise.all(assets.filter((asset) => ["video", "audio", "subtitle"].includes(asset.asset_type)).map(async (asset) => {
        const versions = await api<ProjectAssetVersion[]>(`/api/v1/assets/${asset.id}/versions`);
        return versions.map((version) => ({ id: version.id, label: `${asset.original_filename} · v${version.version_number}`, assetType: asset.asset_type, mimeType: version.mime_type, audioTake: false } satisfies MediaChoice));
      }));
      const takeChoices = takes.filter((take) => ["dialogue", "narration"].includes(take.kind)).map((take) => ({ id: take.id, label: `${take.title} · ${take.kind} · v${take.version_number}`, assetType: "audio_take", mimeType: "audio/wav", durationMs: take.duration_ms, audioTake: true, url: take.audio_url } satisfies MediaChoice));
      setChoices([...assetChoices.flat(), ...takeChoices]); setTimelineRows(timelineList);
      const keep = timelineList.some((item) => item.id === timelineId) ? timelineId : timelineList[0]?.id ?? "";
      setTimelineId(keep);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load Video Editor resources."); }
  }, [selectedProject, timelineId]);

  useEffect(() => { void loadProject(); }, [loadProject]);
  useEffect(() => { if (timelineId) void refreshTimeline(timelineId); else setTimeline(null); }, [timelineId, refreshTimeline]);
  useEffect(() => {
    let live = true;
    const subtitleRows = allClips.filter(({ track, clip }) => track.track_type === "subtitles" && clip.media_status === "available");
    void Promise.all(subtitleRows.map(async ({ clip }) => {
      if (subtitleCues[clip.id]) return [clip.id, subtitleCues[clip.id]] as const;
      try { const response = await fetch(`${API}${clip.media_url}`); if (!response.ok) return [clip.id, []] as const; return [clip.id, parseSubtitle(await response.text())] as const; }
      catch { return [clip.id, []] as const; }
    })).then((rows) => { if (live) setSubtitleCues((old) => ({ ...old, ...Object.fromEntries(rows) })); });
    return () => { live = false; };
  }, [allClips]);

  useEffect(() => {
    const pauseMedia = () => { Object.values(videoRefs.current).forEach((node) => node?.pause()); Object.values(audioRefs.current).forEach((node) => node?.pause()); };
    if (!playing || !timeline) { pauseMedia(); return; }
    const startedAt = performance.now() - playheadRef.current;
    const timer = window.setInterval(() => {
      const now = Math.min(timeline.duration_ms, Math.round(performance.now() - startedAt));
      playheadRef.current = now; setPlayhead(now);
      if (now >= timeline.duration_ms) { setPlaying(false); pauseMedia(); return; }
      const activeVideo = [...timeline.tracks.flatMap((track) => track.track_type === "video" ? track.clips.map((clip) => ({ track, clip })) : [])]
        .filter(({ clip }) => clip.media_status === "available" && now >= clip.start_ms && now < clip.end_ms).sort((a, b) => a.track.track_order - b.track.track_order).at(-1);
      for (const track of timeline.tracks) for (const clip of track.clips) {
        const isVideo = track.track_type === "video";
        const node = isVideo ? videoRefs.current[clip.id] : audioRefs.current[clip.id];
        if (!node) continue;
        const active = clip.media_status === "available" && now >= clip.start_ms && now < clip.end_ms && (isVideo ? activeVideo?.clip.id === clip.id : track.track_type !== "subtitles");
        if (!active || track.muted) { node.pause(); continue; }
        node.volume = Math.max(0, Math.min(1, track.volume * clip.volume));
        const sourceTime = (clip.source_in_ms + now - clip.start_ms) / 1000;
        if (node.readyState >= 1 && Math.abs(node.currentTime - sourceTime) > 0.3) node.currentTime = sourceTime;
        if (node.paused) void node.play().catch(() => undefined);
      }
    }, 75);
    return () => { window.clearInterval(timer); pauseMedia(); };
  }, [playing, timeline]);

  async function commit(next: Promise<TimelineProject>, success: string) {
    setBusy(true); setError(""); setNotice("");
    try { const saved = await next; setTimeline(saved); setTimelineName(saved.name); setTimelineRows((rows) => rows.map((row) => row.id === saved.id ? saved : row)); setClipEdits(Object.fromEntries(saved.tracks.flatMap((track) => track.clips.map((clip) => [clip.id, { start_ms: clip.start_ms, source_in_ms: clip.source_in_ms, duration_ms: clip.duration_ms, volume: clip.volume }])))); setTrackVolumes(Object.fromEntries(saved.tracks.map((track) => [track.id, track.volume]))); setNotice(success); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Timeline change could not be saved."); }
    finally { setBusy(false); }
  }

  async function createTimeline() {
    if (!selectedProject || !newTimelineName.trim()) return;
    setBusy(true); setError("");
    try { const created = await api<TimelineProject>(`/api/v1/projects/${selectedProject}/timelines`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: newTimelineName }) }); setTimelineRows((rows) => [created, ...rows]); setNewTimelineName(""); setTimelineId(created.id); setNotice("Timeline created with the six standard tracks."); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Timeline could not be created."); }
    finally { setBusy(false); }
  }

  async function addTrack() {
    if (!timeline) return;
    const name = newTrackName.trim() || `${newTrackType.replaceAll("_", " ")} ${timeline.tracks.filter((item) => item.track_type === newTrackType).length + 1}`;
    await commit(api<TimelineProject>(`/api/v1/timelines/${timeline.id}/tracks`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ track_type: newTrackType, name, expected_revision: timeline.revision }) }), "Track saved.");
    setNewTrackName("");
  }

  async function saveClip(clip: TimelineClip) {
    if (!timeline) return;
    const edit = clipEdits[clip.id] ?? clip;
    await commit(api<TimelineProject>(`/api/v1/timeline-clips/${clip.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...edit, expected_revision: timeline.revision }) }), "Clip timing saved.");
  }

  async function addClip(track: TimelineTrack) {
    if (!timeline) return;
    const source = choices.find((item) => item.id === addSources[track.id]);
    if (!source) { setError("Choose a media asset or generated take for this track."); return; }
    const body: Record<string, unknown> = { title: source.label.split(" · ")[0], start_ms: addStarts[track.id] ?? 0, expected_revision: timeline.revision };
    if (source.audioTake) body.audio_take_id = source.id; else body.asset_version_id = source.id;
    await commit(api<TimelineProject>(`/api/v1/timeline-tracks/${track.id}/clips`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }), "Clip added and saved.");
  }

  function availableFor(track: TimelineTrack): MediaChoice[] {
    if (track.track_type === "video") return choices.filter((item) => item.assetType === "video");
    if (track.track_type === "dialogue") return choices.filter((item) => item.audioTake && item.label.includes(" · dialogue · "));
    if (track.track_type === "narration") return choices.filter((item) => item.audioTake && item.label.includes(" · narration · "));
    if (track.track_type === "subtitles") return choices.filter((item) => item.assetType === "subtitle");
    return choices.filter((item) => item.assetType === "audio");
  }

  function seek(value: number) { const next = Math.max(0, Math.min(timeline?.duration_ms ?? 0, value)); playheadRef.current = next; setPlayhead(next); }

  if (!selectedProject) return <div className="page-content video-page"><section className="page-heading"><div><p className="eyebrow">EDITING WORKSPACE</p><h1>Video Editor</h1><p className="heading-sub">Choose a project to open or create a saved timeline.</p></div></section><div className="panel video-empty">Select a project in the workspace header to edit its video timeline.</div></div>;

  return <div className="page-content video-page">
    <section className="page-heading"><div><p className="eyebrow">EDITING WORKSPACE · {projectName.toUpperCase()}</p><h1>Video Editor</h1><p className="heading-sub">Arrange versioned media on a saved, millisecond-based timeline.</p></div><div className="video-project-actions"><select aria-label="Open saved timeline" value={timelineId} onChange={(event) => setTimelineId(event.target.value)}><option value="">Choose timeline</option>{timelineRows.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select><button className="quiet-button" onClick={() => void loadProject()}>Refresh</button></div></section>
    <section className="panel video-new-timeline"><label>New timeline name<input value={newTimelineName} onChange={(event) => setNewTimelineName(event.target.value)} placeholder="e.g. Episode 1 edit" maxLength={200} /></label><button className="primary-button" disabled={busy || !newTimelineName.trim()} onClick={() => void createTimeline()}>New timeline</button><span>Changes save to SQLite as you edit.</span></section>
    {error && <div className="video-alert video-error" role="alert"><strong>Timeline issue</strong><p>{error}</p><button className="quiet-button" onClick={() => void refreshTimeline()}>Reload timeline</button></div>}
    {notice && <div className="video-alert video-notice" role="status">{notice}</div>}
    {timeline && <>
      <section className="panel video-preview-panel"><div className="video-preview-head"><div><h2>Preview</h2><p>{msLabel(playhead)} / {msLabel(timeline.duration_ms)} · {timeline.tracks.length} tracks · revision {timeline.revision}</p></div><div className="video-preview-controls"><button className="quiet-button" disabled={!timeline.duration_ms} onClick={() => { if (playing) setPlaying(false); else { if (playhead >= timeline.duration_ms) seek(0); setPlaying(true); } }}>{playing ? "Pause" : "Play timeline"}</button><button className="quiet-button" disabled={!timeline.duration_ms} onClick={() => seek(0)}>Start</button></div></div>
        <input className="video-playhead" aria-label="Timeline playhead" type="range" min={0} max={Math.max(1, timeline.duration_ms)} step={10} value={Math.min(playhead, timeline.duration_ms)} onChange={(event) => seek(Number(event.target.value))} />
        <div className="video-monitor">{allClips.filter(({ track }) => track.track_type === "video").map(({ clip }) => <video key={clip.id} ref={(node) => { videoRefs.current[clip.id] = node; }} src={clip.media_status === "available" ? `${API}${clip.media_url}` : undefined} preload={clip.id === videoClip?.id ? "metadata" : "none"} playsInline hidden={clip.id !== videoClip?.id} onLoadedMetadata={(event) => { if (clip.id === videoClip?.id) event.currentTarget.currentTime = (clip.source_in_ms + Math.max(0, playhead - clip.start_ms)) / 1000; }} aria-label={`Video preview: ${clip.title}`} />)}
          {!videoClip && <p>{allClips.some(({ track }) => track.track_type === "video") ? "No video clip at this playhead." : "Add a video clip to preview the timeline."}</p>}{captions.map((caption, index) => <div className="video-caption" key={`${caption}-${index}`}>{caption}</div>)}
        </div>
        {allClips.filter(({ track }) => ["dialogue", "narration", "music", "sound_effects"].includes(track.track_type)).map(({ clip }) => <audio key={clip.id} ref={(node) => { audioRefs.current[clip.id] = node; }} src={clip.media_status === "available" ? `${API}${clip.media_url}` : undefined} preload="none" />)}
      </section>
      <section className="panel video-save-panel"><label>Timeline name<input value={timelineName} onChange={(event) => setTimelineName(event.target.value)} maxLength={200} /></label><button className="quiet-button" disabled={busy || !timelineName.trim()} onClick={() => void commit(api<TimelineProject>(`/api/v1/timelines/${timeline.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: timelineName, expected_revision: timeline.revision }) }), "Timeline project saved.")}>Save timeline project</button><span>All clip and track edits are already persisted. Saving here records the project name.</span></section>
      <VideoExportPanel timeline={timeline} busy={busy} setBusy={setBusy} />
      <section className="panel video-track-tools"><div><strong>Add track</strong><span>Create another video, dialogue, narration, music, sound effects, or subtitle lane.</span></div><select aria-label="New track type" value={newTrackType} onChange={(event) => setNewTrackType(event.target.value as TimelineTrackType)}><option value="video">Video</option><option value="dialogue">Dialogue</option><option value="narration">Narration</option><option value="music">Music</option><option value="sound_effects">Sound effects</option><option value="subtitles">Subtitles</option></select><input aria-label="New track name" value={newTrackName} onChange={(event) => setNewTrackName(event.target.value)} placeholder="Track name" maxLength={120} /><button className="quiet-button" disabled={busy} onClick={() => void addTrack()}>Add track</button></section>
      <section className="panel video-timeline-panel"><div className="video-timeline-title"><div><h2>{timeline.name}</h2><p>Source trim and placement use integer milliseconds. Clip duration is measured or read from the selected asset.</p></div><span>{msLabel(timeline.duration_ms)}</span></div>
        <div className="video-scroll"><div className="video-ruler" style={{ width: rulerWidth }}>{rulerMarks.map((mark) => <span key={mark} style={{ left: mark * pxPerSecond }}>{timestamp(mark * 1000)}</span>)}</div>
          <div className="video-track-list">{timeline.tracks.map((track, index) => <article className="video-track-row" key={track.id}><div className="video-track-label"><div><strong>{track.name}</strong><small>{track.track_type.replaceAll("_", " ")} · {track.clips.length} clips</small></div><div className="video-track-control"><label>Volume <input aria-label={`${track.name} volume`} type="range" min={0} max={1} step={0.05} value={trackVolumes[track.id] ?? track.volume} onChange={(event) => setTrackVolumes((old) => ({ ...old, [track.id]: Number(event.target.value) }))} onBlur={() => void commit(api<TimelineProject>(`/api/v1/timeline-tracks/${track.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ volume: trackVolumes[track.id] ?? track.volume, expected_revision: timeline.revision }) }), "Track volume saved.")} /></label><button className="tiny-button" aria-label={`${track.muted ? "Unmute" : "Mute"} ${track.name}`} onClick={() => void commit(api<TimelineProject>(`/api/v1/timeline-tracks/${track.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ muted: !track.muted, expected_revision: timeline.revision }) }), track.muted ? "Track unmuted." : "Track muted.")}>{track.muted ? "Unmute" : "Mute"}</button><div className="video-order-buttons"><button aria-label={`Move ${track.name} up`} disabled={index === 0} onClick={() => { const ids = swap(timeline.tracks.map((item) => item.id), index, index - 1); void commit(api<TimelineProject>(`/api/v1/timelines/${timeline.id}/tracks/order`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ track_ids: ids, expected_revision: timeline.revision }) }), "Track order saved."); }}>↑</button><button aria-label={`Move ${track.name} down`} disabled={index === timeline.tracks.length - 1} onClick={() => { const ids = swap(timeline.tracks.map((item) => item.id), index, index + 1); void commit(api<TimelineProject>(`/api/v1/timelines/${timeline.id}/tracks/order`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ track_ids: ids, expected_revision: timeline.revision }) }), "Track order saved."); }}>↓</button></div></div></div>
            <div className="video-track-canvas" style={{ width: rulerWidth, minWidth: rulerWidth }}>{track.clips.map((clip, clipIndex) => <div key={clip.id} className={`video-clip ${clip.media_status !== "available" ? "clip-missing" : `clip-${track.track_type}`}`} style={{ left: clip.start_ms / 1000 * pxPerSecond, width: Math.max(26, clip.duration_ms / 1000 * pxPerSecond) }}>
              <strong title={clip.title}>{clip.title}</strong><span>{msLabel(clip.start_ms)}–{msLabel(clip.end_ms)}</span>{clip.media_status !== "available" && <b>{clip.media_status} media</b>}
              <div className="clip-order-buttons"><button aria-label={`Move ${clip.title} earlier`} disabled={clipIndex === 0} onClick={() => { const ids = swap(track.clips.map((item) => item.id), clipIndex, clipIndex - 1); void commit(api<TimelineProject>(`/api/v1/timeline-tracks/${track.id}/clips/order`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ clip_ids: ids, expected_revision: timeline.revision }) }), "Clip order saved."); }}>‹</button><button aria-label={`Move ${clip.title} later`} disabled={clipIndex === track.clips.length - 1} onClick={() => { const ids = swap(track.clips.map((item) => item.id), clipIndex, clipIndex + 1); void commit(api<TimelineProject>(`/api/v1/timeline-tracks/${track.id}/clips/order`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ clip_ids: ids, expected_revision: timeline.revision }) }), "Clip order saved."); }}>›</button></div>
            </div>)}</div>
            <div className="video-clip-editor-list">{track.clips.map((clip) => <ClipEditor key={clip.id} clip={clip} edit={clipEdits[clip.id] ?? { start_ms: clip.start_ms, source_in_ms: clip.source_in_ms, duration_ms: clip.duration_ms, volume: clip.volume }} setEdit={(edit) => setClipEdits((old) => ({ ...old, [clip.id]: edit }))} targets={timeline.tracks.filter((item) => item.id !== track.id)} moveTarget={moveTargets[clip.id] ?? ""} setMoveTarget={(id) => setMoveTargets((old) => ({ ...old, [clip.id]: id }))} busy={busy} save={() => void saveClip(clip)} move={() => void commit(api<TimelineProject>(`/api/v1/timeline-clips/${clip.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ track_id: moveTargets[clip.id], expected_revision: timeline.revision }) }), "Clip moved to another track.")} remove={() => void commit(api<TimelineProject>(`/api/v1/timeline-clips/${clip.id}?expected_revision=${timeline.revision}`, { method: "DELETE" }), "Clip removed.")} />)}</div>
            <div className="video-add-clip"><select aria-label={`Media for ${track.name}`} value={addSources[track.id] ?? ""} onChange={(event) => setAddSources((old) => ({ ...old, [track.id]: event.target.value }))}><option value="">Choose {track.track_type.replaceAll("_", " ")} media</option>{availableFor(track).map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}</select><label>Start ms<input type="number" min={0} value={addStarts[track.id] ?? 0} onChange={(event) => setAddStarts((old) => ({ ...old, [track.id]: Number(event.target.value) }))} /></label><button className="quiet-button" disabled={busy || !availableFor(track).length} onClick={() => void addClip(track)}>＋ Add clip</button>{availableFor(track).length === 0 && <small>No compatible project media. Import or generate assets first.</small>}</div>
          </article>)}</div>
        </div>
      </section>
    </>}
  </div>;
}

function ClipEditor({ clip, edit, setEdit, targets, moveTarget, setMoveTarget, busy, save, move, remove }: {
  clip: TimelineClip; edit: ClipEdit; setEdit: (value: ClipEdit) => void;
  targets: TimelineTrack[]; moveTarget: string; setMoveTarget: (id: string) => void; busy: boolean; save: () => void; move: () => void; remove: () => void;
}) {
  return <div className="clip-editor"><strong>{clip.title}</strong><span>Source {msLabel(clip.source_duration_ms)} · {clip.media_status}</span>
    <label>Timeline start ms<input type="number" min={0} value={edit.start_ms} onChange={(event) => setEdit({ ...edit, start_ms: Number(event.target.value) })} /></label>
    <label>Trim in ms<input type="number" min={0} value={edit.source_in_ms} onChange={(event) => setEdit({ ...edit, source_in_ms: Number(event.target.value) })} /></label>
    <label>Duration ms<input type="number" min={1} value={edit.duration_ms} onChange={(event) => setEdit({ ...edit, duration_ms: Number(event.target.value) })} /></label>
    <label>Clip volume<input type="range" min={0} max={1} step={0.05} value={edit.volume} onChange={(event) => setEdit({ ...edit, volume: Number(event.target.value) })} /></label>
    <button className="quiet-button" disabled={busy} onClick={save}>Save clip</button>
    <select aria-label={`Move ${clip.title} to track`} value={moveTarget} onChange={(event) => setMoveTarget(event.target.value)}><option value="">Move to track…</option>{targets.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.track_type.replaceAll("_", " ")}</option>)}</select>
    <button className="quiet-button" disabled={busy || !moveTarget} onClick={move}>Move</button><button className="danger-button" disabled={busy} onClick={remove}>Remove</button>
  </div>;
}
