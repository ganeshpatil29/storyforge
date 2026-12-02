import { useCallback, useEffect, useMemo, useState } from "react";
import type { AnimationScene, ApiEnvelope, Approval, Job, Project, ProjectAsset, ProjectAssetVersion } from "../../shared/contracts/api";
import "./animation.css";

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";
type RenderJob = Omit<Job, "id" | "project_id" | "episode_id" | "kind" | "status" | "progress"> & Pick<Job, "id" | "project_id" | "episode_id" | "kind" | "status" | "progress"> & {
  input_data: Record<string, unknown>; output_data: { result?: Record<string, unknown> } | null; error_message?: string | null; created_at?: string;
};
type AssetOption = { asset: ProjectAsset; version: ProjectAssetVersion };

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, init);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.error?.message ?? `Request failed (${response.status})`);
  return (body as ApiEnvelope<T>).data;
}

export default function AnimationManager({ projects, selectedProject, onSelectProject }: { projects: Project[]; selectedProject: string; onSelectProject: (id: string) => void }) {
  const [scenes, setScenes] = useState<AnimationScene[]>([]);
  const [assets, setAssets] = useState<AssetOption[]>([]);
  const [renders, setRenders] = useState<RenderJob[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [activeScene, setActiveScene] = useState("");
  const [title, setTitle] = useState("");
  const [character, setCharacter] = useState("");
  const [location, setLocation] = useState("");
  const [action, setAction] = useState<"idle" | "walk" | "run" | "gesture">("idle");
  const [camera, setCamera] = useState<"static" | "dolly_in" | "pan" | "orbit">("static");
  const [expression, setExpression] = useState("neutral");
  const [duration, setDuration] = useState(4);
  const [fps, setFps] = useState<24 | 30>(24);
  const [position, setPosition] = useState<[number, number, number]>([0, 0, 0]);
  const [rotation, setRotation] = useState<[number, number, number]>([0, 0, 0]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const selectedName = useMemo(() => projects.find((p) => p.id === selectedProject)?.name ?? "", [projects, selectedProject]);
  const characterAssets = useMemo(() => assets.filter(({ asset }) => ["model_3d", "blender"].includes(asset.asset_type)), [assets]);
  const locationAssets = characterAssets;
  const current = scenes.find((scene) => scene.id === activeScene);

  const loadRenders = useCallback(async (sceneId = activeScene) => {
    if (!sceneId) { setRenders([]); return; }
    try {
      const rows = await api<RenderJob[]>(`/api/v1/animation/scenes/${sceneId}/renders`);
      setRenders(rows);
      if (rows.some((job) => job.status === "needs_review")) {
        const reviews = await api<Approval[]>(`/api/v1/approvals?project_id=${selectedProject}`);
        setApprovals(reviews);
      }
    }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load render jobs."); }
  }, [activeScene, selectedProject]);

  const loadApprovals = useCallback(async () => {
    if (!selectedProject) { setApprovals([]); return; }
    try { setApprovals(await api<Approval[]>(`/api/v1/approvals?project_id=${selectedProject}`)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load render approvals."); }
  }, [selectedProject]);

  const load = useCallback(async () => {
    setError("");
    if (!selectedProject) { setScenes([]); setAssets([]); setRenders([]); setActiveScene(""); return; }
    try {
      const [sceneRows, projectAssets, reviewRows] = await Promise.all([
        api<AnimationScene[]>(`/api/v1/projects/${selectedProject}/animation/scenes`),
        api<ProjectAsset[]>(`/api/v1/projects/${selectedProject}/assets`),
        api<Approval[]>(`/api/v1/approvals?project_id=${selectedProject}`),
      ]);
      const versions = await Promise.all(projectAssets.filter((a) => ["model_3d", "blender"].includes(a.asset_type)).map(async (asset) => {
        const rows = await api<ProjectAssetVersion[]>(`/api/v1/assets/${asset.id}/versions`);
        return rows.map((version) => ({ asset, version }));
      }));
      setScenes(sceneRows); setAssets(versions.flat()); setApprovals(reviewRows);
      const next = sceneRows.some((scene) => scene.id === activeScene) ? activeScene : sceneRows[0]?.id ?? "";
      setActiveScene(next);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load animation resources."); }
  }, [selectedProject, activeScene]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (current) chooseScene(current.id); }, [activeScene, scenes]);
  useEffect(() => { void loadRenders(activeScene); }, [activeScene, loadRenders]);
  useEffect(() => {
    if (!activeScene || !renders.some((job) => ["queued", "running"].includes(job.status))) return;
    const timer = window.setInterval(() => { void loadRenders(activeScene); }, 2500);
    return () => window.clearInterval(timer);
  }, [activeScene, renders, loadRenders]);

  function chooseScene(id: string) {
    const scene = scenes.find((item) => item.id === id);
    setActiveScene(id); setError(""); setNotice("");
    if (!scene) { setTitle(""); setCharacter(""); setLocation(""); return; }
    setTitle(scene.title); setCharacter(scene.character_asset_version_id); setLocation(scene.location_asset_version_id);
    setAction(scene.config.action); setCamera(scene.config.camera_motion); setExpression(scene.config.expression); setDuration(scene.config.duration_seconds); setFps(scene.config.fps);
    setPosition(scene.config.position); setRotation(scene.config.rotation_degrees);
  }

  function payload() { return { title, character_asset_version_id: character, location_asset_version_id: location, action, camera_motion: camera, expression, duration_seconds: duration, fps, position, rotation_degrees: rotation, width: 640, height: 360 }; }

  async function save() {
    if (!selectedProject || !title.trim() || !character || !location) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const saved = await api<AnimationScene>(current ? `/api/v1/animation/scenes/${current.id}` : `/api/v1/projects/${selectedProject}/animation/scenes`, {
        method: current ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload()),
      });
      await load(); setActiveScene(saved.id); setNotice(`Scene version ${saved.current_version} saved locally.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save the animation scene."); }
    finally { setBusy(false); }
  }

  async function render() {
    if (!current) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const job = await api<RenderJob>(`/api/v1/animation/scenes/${current.id}/render`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      setNotice(`Render job ${job.status}. Its saved outputs require human review.`); await loadRenders(current.id);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not queue a Blender render."); }
    finally { setBusy(false); }
  }

  async function decide(approvalId: string, decision: "approved" | "rejected" | "revision_requested") {
    setBusy(true); setError("");
    try {
      await api<Approval>(`/api/v1/approvals/${approvalId}/decision`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ decision }) });
      await loadApprovals(); setNotice(`Output marked ${decision.replaceAll("_", " ")}.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save the output review."); }
    finally { setBusy(false); }
  }

  return <div className="page-content animation-page">
    <section className="page-heading"><div><p className="eyebrow">BLENDER WORKFLOW</p><h1>Animation</h1><p className="heading-sub">Build a short scene with one character and one location, then review its rendered previews.</p></div><label className="animation-project">Project<select value={selectedProject} onChange={(event) => onSelectProject(event.target.value)}><option value="">Choose a project</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label></section>
    {!selectedProject ? <section className="panel animation-empty"><strong>Choose a project to begin</strong><p>Animation scenes and their asset references are saved within a project.</p></section> : <>
      {error && <div className="animation-alert animation-error" role="alert"><strong>Animation workflow issue</strong><p>{error}</p><button className="quiet-button" onClick={() => void load()}>Try again</button></div>}
      {notice && <div className="animation-alert animation-notice" role="status">{notice}</div>}
      <section className="animation-layout">
        <article className="panel animation-panel">
          <div className="panel-heading"><div><h2>Scene setup</h2><p>{selectedName || "Selected project"} · changes create a saved scene version</p></div><span className="animation-version">{current ? `Version ${current.current_version}` : "New scene"}</span></div>
          <label>Scene title<input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder="Short scene title" /></label>
          <div className="animation-grid">
            <label>Character asset<select value={character} onChange={(e) => setCharacter(e.target.value)}><option value="">Choose a 3D character asset</option>{characterAssets.map(({ asset, version }) => <option key={version.id} value={version.id}>{asset.original_filename} · v{version.version_number}</option>)}</select></label>
            <label>Location asset<select value={location} onChange={(e) => setLocation(e.target.value)}><option value="">Choose a 3D location asset</option>{locationAssets.map(({ asset, version }) => <option key={version.id} value={version.id}>{asset.original_filename} · v{version.version_number}</option>)}</select></label>
            <label>Action<select value={action} onChange={(e) => setAction(e.target.value as typeof action)}><option value="idle">Idle</option><option value="walk">Walk</option><option value="run">Run</option><option value="gesture">Simple gesture</option></select></label>
            <label>Camera motion<select value={camera} onChange={(e) => setCamera(e.target.value as typeof camera)}><option value="static">Static</option><option value="dolly_in">Dolly in</option><option value="pan">Pan</option><option value="orbit">Orbit</option></select></label>
            <label>Facial expression<select value={expression} onChange={(e) => setExpression(e.target.value)}><option value="neutral">Neutral</option><option value="smile">Smile</option><option value="sad">Sad</option><option value="angry">Angry</option><option value="surprised">Surprised</option></select></label>
            <label>Duration (seconds)<input type="number" min={1} max={12} value={duration} onChange={(e) => setDuration(Number(e.target.value))} /></label>
            <label>Frame rate<select value={fps} onChange={(e) => setFps(Number(e.target.value) as 24 | 30)}><option value={24}>24 fps</option><option value={30}>30 fps</option></select></label>
          </div>
          <fieldset className="animation-transform"><legend>Character position (meters)</legend>{position.map((value, index) => <label key={`pos-${index}`}>{["X", "Y", "Z"][index]}<input type="number" step="0.1" value={value} onChange={(e) => setPosition((old) => old.map((v, i) => i === index ? Number(e.target.value) : v) as [number, number, number])} /></label>)}</fieldset>
          <fieldset className="animation-transform"><legend>Character rotation (degrees)</legend>{rotation.map((value, index) => <label key={`rot-${index}`}>{["X", "Y", "Z"][index]}<input type="number" step="5" value={value} onChange={(e) => setRotation((old) => old.map((v, i) => i === index ? Number(e.target.value) : v) as [number, number, number])} /></label>)}</fieldset>
          <div className="animation-actions"><button className="primary-button" disabled={busy || !title.trim() || !character || !location} onClick={() => void save()}>{busy ? "Working…" : current ? "Save new version" : "Save scene"}</button><button className="quiet-button" disabled={busy || !current} onClick={() => void render()}>Queue preview render</button></div>
          <p className="animation-note">Walk, run, and gestures use simple root motion, with basic bone movement when recognizable rig bones exist. Facial controls appear in output only when matching shape keys are present. Lip-sync is not implemented.</p>
        </article>
        <aside className="panel animation-scenes"><div className="panel-heading"><div><h2>Saved scenes</h2><p>{scenes.length} in this project</p></div><button className="quiet-button" onClick={() => chooseScene("")}>New</button></div>
          {scenes.length ? <div className="animation-scene-list">{scenes.map((scene) => <button key={scene.id} className={`animation-scene-item ${scene.id === activeScene ? "selected" : ""}`} onClick={() => chooseScene(scene.id)}><strong>{scene.title}</strong><span>v{scene.current_version} · {scene.config.action} · {scene.config.duration_seconds}s</span></button>)}</div> : <p className="animation-note">No saved animation scenes for this project yet.</p>}
          <div className="animation-jobs-heading"><h3>Render history</h3><button className="text-button" onClick={() => void loadRenders()}>Refresh</button></div>
          {renders.length ? <div className="animation-render-list">{renders.map((job) => {
            const result = job.output_data?.result ?? {};
            const status = job.status.replaceAll("_", " ");
            return <article className="animation-render" key={job.id}><div><strong>Scene v{job.input_data.scene_version as number} · {status}</strong><small>{job.error_message ?? `${job.progress}% · ${job.created_at ? new Date(job.created_at).toLocaleString() : ""}`}</small></div>
              {job.status === "needs_review" && typeof result.preview_start_asset_id === "string" && typeof result.preview_end_asset_id === "string" && <div className="animation-previews"><figure><img src={`${apiBase}/api/v1/assets/${result.preview_start_asset_id}/download`} alt="Rendered animation preview at first frame" /><figcaption>Start frame</figcaption></figure><figure><img src={`${apiBase}/api/v1/assets/${result.preview_end_asset_id}/download`} alt="Rendered animation preview at last frame" /><figcaption>End frame</figcaption></figure></div>}
              {job.status === "needs_review" && typeof result.blend_asset_id === "string" && <a className="animation-download" href={`${apiBase}/api/v1/assets/${result.blend_asset_id}/download`}>Download .blend</a>}
              {job.status === "needs_review" && <p className="animation-note">Outputs are awaiting human approval. Blender: {String(result.blender_version ?? "version unavailable")} · rig detected: {String(result.rig_detected ?? false)} · facial control available: {String(result.facial_expression_supported ?? false)}.</p>}
              {job.status === "needs_review" && approvals.filter((item) => item.job_id === job.id).map((approval) => <div className="animation-review" key={approval.id}><span>{approval.artifact_type.replaceAll("_", " ")} · {approval.artifact_version} · {approval.decision.replaceAll("_", " ")}</span>{approval.decision === "pending" && <div><button className="quiet-button" disabled={busy} onClick={() => void decide(approval.id, "revision_requested")}>Request revision</button><button className="danger-button" disabled={busy} onClick={() => void decide(approval.id, "rejected")}>Reject</button><button className="primary-button" disabled={busy} onClick={() => void decide(approval.id, "approved")}>Approve</button></div>}</div>)}
            </article>;
          })}</div> : <p className="animation-note">No renders have been requested for this scene.</p>}
        </aside>
      </section>
    </>}
  </div>;
}
