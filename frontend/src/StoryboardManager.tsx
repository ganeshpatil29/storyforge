import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import type { ApiEnvelope, Approval, CharacterRecord, Episode, LocationRecord, Project, ProjectAsset, ProjectAssetVersion, Story, StoryVersion, Storyboard, StoryboardScene, StoryboardShot, StoryboardVersion } from "../../shared/contracts/api";

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";
class ApiError extends Error { constructor(message: string, readonly status: number) { super(message); } }
async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, init);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(body?.error?.message ?? body?.detail ?? `Request failed (${response.status})`, response.status);
  return body as T;
}
const json = (method: string, data: unknown): RequestInit => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

type ApprovedSource = { story: Story; version: StoryVersion };

export default function StoryboardManager({ projects, selectedProject, onSelectProject }: { projects: Project[]; selectedProject: string; onSelectProject: (id: string) => void }) {
  const [episodes, setEpisodes] = useState<Episode[]>([]);
  const [episodeId, setEpisodeId] = useState("");
  const [board, setBoard] = useState<Storyboard | null>(null);
  const [versions, setVersions] = useState<StoryboardVersion[]>([]);
  const [viewVersionId, setViewVersionId] = useState("");
  const [sources, setSources] = useState<ApprovedSource[]>([]);
  const [sourceId, setSourceId] = useState("");
  const [characters, setCharacters] = useState<CharacterRecord[]>([]);
  const [locations, setLocations] = useState<LocationRecord[]>([]);
  const [assetVersions, setAssetVersions] = useState<ProjectAssetVersion[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [sceneDraft, setSceneDraft] = useState<Partial<StoryboardScene> | null>(null);
  const [addingScene, setAddingScene] = useState(false);
  const [addingShotTo, setAddingShotTo] = useState("");
  const projectName = projects.find((project) => project.id === selectedProject)?.name ?? "Selected project";

  const refreshBoard = useCallback(async (selected = episodeId) => {
    if (!selected) { setBoard(null); setVersions([]); return; }
    try {
      const response = await api<ApiEnvelope<Storyboard>>(`/api/v1/episodes/${selected}/storyboard`);
      setBoard(response.data); setViewVersionId("");
      const history = await api<ApiEnvelope<StoryboardVersion[]>>(`/api/v1/storyboards/${response.data.id}/versions`);
      setVersions(history.data);
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 404) { setBoard(null); setVersions([]); setViewVersionId(""); }
      else setError(reason instanceof Error ? reason.message : "Could not load storyboard.");
    }
  }, [episodeId]);

  const refreshReviews = useCallback(async () => {
    if (!selectedProject) { setApprovals([]); return; }
    try { setApprovals((await api<ApiEnvelope<Approval[]>>(`/api/v1/approvals?project_id=${selectedProject}`)).data); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load approvals."); }
  }, [selectedProject]);

  useEffect(() => {
    let live = true;
    async function loadProject() {
      if (!selectedProject) { setEpisodes([]); setEpisodeId(""); setCharacters([]); setLocations([]); setAssetVersions([]); setSources([]); return; }
      setError("");
      try {
        const [episodeResponse, characterResponse, locationResponse, assetResponse, storyResponse, approvalResponse] = await Promise.all([
          api<ApiEnvelope<Episode[]>>(`/api/v1/projects/${selectedProject}/episodes`),
          api<ApiEnvelope<CharacterRecord[]>>(`/api/v1/projects/${selectedProject}/characters`),
          api<ApiEnvelope<LocationRecord[]>>(`/api/v1/projects/${selectedProject}/locations`),
          api<ApiEnvelope<ProjectAsset[]>>(`/api/v1/projects/${selectedProject}/assets`),
          api<ApiEnvelope<Story[]>>(`/api/v1/projects/${selectedProject}/stories`),
          api<ApiEnvelope<Approval[]>>(`/api/v1/approvals?project_id=${selectedProject}`),
        ]);
        if (!live) return;
        setEpisodes(episodeResponse.data); setCharacters(characterResponse.data); setLocations(locationResponse.data); setApprovals(approvalResponse.data);
        const versionsByStory = await Promise.all(storyResponse.data.map(async (story) => story.episode_id ? api<ApiEnvelope<StoryVersion[]>>(`/api/v1/stories/${story.id}/versions`).then((value) => value.data.map((version) => ({ story, version }))) : []));
        if (!live) return;
        const approved = versionsByStory.flat().filter(({ version }) => approvalResponse.data.some((approval) => approval.story_version_id === version.id && approval.decision === "approved"));
        setSources(approved);
        const assetVersionLists = await Promise.all(assetResponse.data.map(async (asset) => api<ApiEnvelope<ProjectAssetVersion[]>>(`/api/v1/assets/${asset.id}/versions`).then((value) => value.data)));
        if (live) setAssetVersions(assetVersionLists.flat());
        setEpisodeId((current) => episodeResponse.data.some((episode) => episode.id === current) ? current : episodeResponse.data[0]?.id ?? "");
      } catch (reason) { if (live) setError(reason instanceof Error ? reason.message : "Could not load storyboard resources."); }
    }
    void loadProject();
    return () => { live = false; };
  }, [selectedProject]);

  useEffect(() => { setBoard(null); void refreshBoard(episodeId); }, [episodeId, refreshBoard]);
  useEffect(() => { void refreshReviews(); }, [refreshReviews]);

  const historical = versions.find((item) => item.id === viewVersionId);
  const preview = historical?.snapshot ?? board;
  const currentApproval = approvals.find((item) => item.storyboard_version_id === versions[0]?.id);
  const approvedSources = useMemo(() => sources.filter(({ story }) => story.episode_id === episodeId), [sources, episodeId]);

  async function perform(action: () => Promise<unknown>, success: string) {
    setBusy(true); setError(""); setNotice("");
    try { await action(); await refreshBoard(); await refreshReviews(); setNotice(success); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "The storyboard change failed."); }
    finally { setBusy(false); }
  }

  async function generate() {
    if (!episodeId || !sourceId) return;
    await perform(async () => { const response = await api<ApiEnvelope<Storyboard>>(`/api/v1/episodes/${episodeId}/storyboard/generate`, json("POST", { story_version_id: sourceId })); setBoard(response.data); }, "Scene breakdown saved from the approved screenplay.");
  }

  async function submitScene(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    const characterSelect = event.currentTarget.elements.namedItem("character_ids") as HTMLSelectElement;
    const payload = { title: String(form.get("title") ?? "").trim(), description: String(form.get("description") ?? "").trim(), location_id: String(form.get("location_id") ?? "") || null, location_name: String(form.get("location_name") ?? "").trim(), time_of_day: String(form.get("time_of_day") ?? "").trim(), duration_seconds: Number(form.get("duration_seconds") ?? 0), sound_requirements: String(form.get("sounds") ?? "").split("\n").map((item) => item.trim()).filter(Boolean), dialogue: parseDialogue(String(form.get("dialogue") ?? "")), narration: String(form.get("narration") ?? "").split("\n").map((text) => text.trim()).filter(Boolean).map((text) => ({ text, purpose: "" })), character_ids: Array.from(characterSelect.selectedOptions).map((option) => option.value) };
    await perform(async () => { await api(`/api/v1/episodes/${episodeId}/scenes`, json("POST", payload)); setAddingScene(false); }, "Scene added.");
  }

  async function saveScene(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!sceneDraft?.id) return; const form = new FormData(event.currentTarget);
    const characterSelect = event.currentTarget.elements.namedItem("character_ids") as HTMLSelectElement;
    const payload = { title: String(form.get("title") ?? "").trim(), description: String(form.get("description") ?? "").trim(), location_id: String(form.get("location_id") ?? "") || null, location_name: String(form.get("location_name") ?? "").trim(), time_of_day: String(form.get("time_of_day") ?? "").trim(), duration_seconds: Number(form.get("duration_seconds") ?? 0), sound_requirements: String(form.get("sounds") ?? "").split("\n").map((item) => item.trim()).filter(Boolean), dialogue: parseDialogue(String(form.get("dialogue") ?? "")), narration: String(form.get("narration") ?? "").split("\n").map((text) => text.trim()).filter(Boolean).map((text) => ({ text, purpose: "" })), character_ids: Array.from(characterSelect.selectedOptions).map((option) => option.value) };
    await perform(async () => { await api(`/api/v1/scenes/${sceneDraft.id}`, json("PATCH", payload)); setSceneDraft(null); }, "Scene updated.");
  }

  async function addShot(event: FormEvent<HTMLFormElement>, scene: StoryboardScene) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    const characterPositions = String(form.get("positions") ?? "").split("\n").map((line) => line.trim()).filter(Boolean).map((line) => { const [character, ...position] = line.split(":"); return { character: character.trim(), position: position.join(":").trim() }; });
    const payload = { camera_angle: String(form.get("camera_angle") ?? ""), camera_movement: String(form.get("camera_movement") ?? ""), shot_size: String(form.get("shot_size") ?? ""), action: String(form.get("action") ?? "").trim(), expression: String(form.get("expression") ?? "").trim(), duration_seconds: Number(form.get("duration_seconds") ?? 0), character_positions: characterPositions, storyboard_asset_version_id: String(form.get("reference") ?? "") || null };
    await perform(async () => { await api(`/api/v1/scenes/${scene.id}/shots`, json("POST", payload)); setAddingShotTo(""); }, "Shot added.");
  }

  async function saveShot(event: FormEvent<HTMLFormElement>, shot: StoryboardShot) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    const characterPositions = String(form.get("positions") ?? "").split("\n").map((line) => line.trim()).filter(Boolean).map((line) => { const [character, ...position] = line.split(":"); return { character: character.trim(), position: position.join(":").trim() }; });
    const payload = { camera_angle: String(form.get("camera_angle") ?? ""), camera_movement: String(form.get("camera_movement") ?? ""), shot_size: String(form.get("shot_size") ?? ""), action: String(form.get("action") ?? "").trim(), expression: String(form.get("expression") ?? "").trim(), duration_seconds: Number(form.get("duration_seconds") ?? 0), character_positions: characterPositions, storyboard_asset_version_id: String(form.get("reference") ?? "") || null };
    await perform(async () => { await api(`/api/v1/shots/${shot.id}`, json("PATCH", payload)); }, "Shot updated.");
  }

  async function approveVersion() {
    if (!board || !versions[0]) return;
    await perform(async () => { await api(`/api/v1/storyboards/${board.id}/versions/${versions[0].id}/approval`, { method: "POST" }); }, "Storyboard sent for human review.");
  }
  async function decide(approval: Approval, decision: "approved" | "rejected" | "revision_requested") {
    await perform(async () => { await api(`/api/v1/approvals/${approval.id}/decision`, json("POST", { decision })); }, `Storyboard ${decision.replaceAll("_", " ")}.`);
  }

  if (!selectedProject) return <div className="page-content"><section className="page-heading"><div><p className="eyebrow">STORYBOARD</p><h1>Scene manager</h1><p className="heading-sub">Select a project to plan scenes and shots.</p></div><label className="storyboard-select">Project<select value="" onChange={(event) => onSelectProject(event.target.value)}><option value="">Choose project</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label></section><div className="panel storyboard-empty">Choose a project to start planning its storyboard.</div></div>;

  return <div className="page-content storyboard-page">
    <section className="page-heading"><div><p className="eyebrow">PRODUCTION PLANNING · {projectName}</p><h1>Storyboard</h1><p className="heading-sub">Turn an approved screenplay into a versioned scene and shot plan.</p></div><label className="storyboard-select">Episode<select value={episodeId} onChange={(event) => setEpisodeId(event.target.value)}><option value="">Choose episode</option>{episodes.map((episode) => <option key={episode.id} value={episode.id}>E{episode.number} · {episode.title}</option>)}</select></label></section>
    {error && <div className="storyboard-alert error" role="alert">{error}</div>}{notice && <div className="storyboard-alert success" role="status">{notice}</div>}
    {!episodes.length ? <section className="panel storyboard-empty">Create an episode before planning scenes.</section> : <>
      <section className="panel storyboard-source"><div><strong>Approved screenplay</strong><span>Breakdown requires an explicit approval on the exact screenplay version.</span></div><select aria-label="Approved screenplay version" value={sourceId} onChange={(event) => setSourceId(event.target.value)}><option value="">Choose an approved screenplay</option>{approvedSources.map(({ story, version }) => <option key={version.id} value={version.id}>{story.title} · screenplay v{version.version_number}</option>)}</select><button className="primary-button" disabled={busy || !sourceId || !episodeId} onClick={() => void generate()}>{busy ? "Working…" : board ? "Regenerate scene breakdown" : "Generate scene breakdown"}</button></section>
      {board?.stale && <div className="storyboard-alert stale" role="status">This storyboard was created from screenplay v{board.source_story_version_number ?? "?"}; the screenplay has changed since then. Regenerate or review the scenes against the latest approved version.</div>}
      <section className="panel storyboard-toolbar"><div><strong>{board ? `Storyboard v${board.current_version}` : "No storyboard yet"}</strong><span>{board?.scenes.length ?? 0} scenes · {board?.scenes.reduce((sum, scene) => sum + scene.duration_seconds, 0) ?? 0}s planned</span></div><label>History<select value={viewVersionId} disabled={!versions.length} onChange={(event) => setViewVersionId(event.target.value)}><option value="">Current storyboard</option>{versions.map((version) => <option key={version.id} value={version.id}>Storyboard v{version.version_number}</option>)}</select></label>{board && !currentApproval && <button className="quiet-button" disabled={busy || !versions[0]} onClick={() => void approveVersion()}>Request review</button>}{currentApproval && <div className="storyboard-approval"><span>{currentApproval.decision.replaceAll("_", " ")} · {currentApproval.artifact_version}</span>{currentApproval.decision === "pending" && <><button className="quiet-button" disabled={busy} onClick={() => void decide(currentApproval, "revision_requested")}>Request revision</button><button className="danger-button" disabled={busy} onClick={() => void decide(currentApproval, "rejected")}>Reject</button><button className="primary-button" disabled={busy} onClick={() => void decide(currentApproval, "approved")}>Approve</button></>}</div>}</section>
      {historical && <div className="storyboard-alert">Viewing a saved, read-only snapshot from {new Date(historical.created_at).toLocaleString()}.</div>}
      {!historical && <div className="storyboard-add-row"><button className="quiet-button" disabled={busy || !episodeId} onClick={() => { setSceneDraft(null); setAddingScene(!addingScene); }}>＋ Add scene</button></div>}
      {addingScene && !historical && <section className="panel storyboard-scene-form"><h2>New scene</h2><form onSubmit={(event) => void submitScene(event)}><SceneFields characters={characters} locations={locations} /><div className="storyboard-actions"><button type="button" className="quiet-button" onClick={() => setAddingScene(false)}>Cancel</button><button className="primary-button" disabled={busy}>Save scene</button></div></form></section>}
      {!preview?.scenes.length ? <section className="panel storyboard-empty">No scenes yet. Generate from an approved screenplay or add a scene manually.</section> : <div className="storyboard-scene-list">{preview.scenes.map((scene, index) => <article className="panel storyboard-scene" key={scene.id}>
        <header className="storyboard-scene-head"><div><span className="scene-number">SCENE {scene.scene_order}</span><h2>{scene.title}</h2><p>{scene.location_name || "Location not assigned"}{scene.time_of_day ? ` · ${scene.time_of_day}` : ""} · {scene.duration_seconds}s</p></div>{!historical && <div className="storyboard-actions"><button aria-label={`Move scene ${scene.scene_order} up`} disabled={busy || index === 0} onClick={() => { const ids = [...(board?.scenes.map((x) => x.id) ?? [])]; [ids[index], ids[index-1]] = [ids[index-1], ids[index]]; void perform(() => api(`/api/v1/episodes/${episodeId}/scenes/reorder`, json("POST", { ordered_ids: ids })), "Scene order updated."); }}>↑</button><button aria-label={`Move scene ${scene.scene_order} down`} disabled={busy || index === (preview.scenes.length - 1)} onClick={() => { const ids = [...(board?.scenes.map((x) => x.id) ?? [])]; [ids[index], ids[index+1]] = [ids[index+1], ids[index]]; void perform(() => api(`/api/v1/episodes/${episodeId}/scenes/reorder`, json("POST", { ordered_ids: ids })), "Scene order updated."); }}>↓</button><button className="quiet-button" disabled={busy} onClick={() => { setAddingScene(false); setSceneDraft(scene); }}>Edit</button><button className="danger-button" disabled={busy} onClick={() => void perform(() => api(`/api/v1/scenes/${scene.id}`, { method: "DELETE" }), "Scene deleted.")}>Delete</button></div>}</header>
        {sceneDraft?.id === scene.id && !historical ? <form onSubmit={(event) => void saveScene(event)} className="storyboard-edit-form"><SceneFields scene={scene} characters={characters} locations={locations} /><div className="storyboard-actions"><button type="button" className="quiet-button" onClick={() => setSceneDraft(null)}>Cancel</button><button className="primary-button" disabled={busy}>Save scene</button></div></form> : <><p className="scene-description">{scene.description || "No description added."}</p><div className="scene-meta"><span>Characters: {scene.character_ids.map((id) => characters.find((item) => item.id === id)?.name).filter(Boolean).join(", ") || "None assigned"}</span><span>Sound: {scene.sound_requirements.join(", ") || "No sound notes"}</span></div>{(scene.dialogue.length > 0 || scene.narration.length > 0) && <div className="scene-script"><strong>Script notes</strong>{scene.dialogue.map((line, lineIndex) => <p key={`dialogue-${lineIndex}`}><b>{String(line.character ?? "")}</b>: {String(line.line ?? "")}</p>)}{scene.narration.map((item, lineIndex) => <p key={`narration-${lineIndex}`}><em>Narration:</em> {typeof item === "string" ? item : String((item as Record<string, unknown>).text ?? "")}</p>)}</div>}</>}
        <div className="storyboard-shot-list"><div className="shot-list-heading"><strong>Shots ({scene.shots.length})</strong>{!historical && <button className="quiet-button" onClick={() => setAddingShotTo(addingShotTo === scene.id ? "" : scene.id)}>＋ Add shot</button>}</div>{scene.shots.map((shot, shotIndex) => <ShotCard key={shot.id} shot={shot} index={shotIndex} scene={scene} readOnly={!!historical} busy={busy} assetVersions={assetVersions} onMove={(direction) => { const ids = scene.shots.map((item) => item.id); const next = shotIndex + direction; [ids[shotIndex], ids[next]] = [ids[next], ids[shotIndex]]; void perform(() => api(`/api/v1/scenes/${scene.id}/shots/reorder`, json("POST", { ordered_ids: ids })), "Shot order updated."); }} onDelete={() => void perform(() => api(`/api/v1/shots/${shot.id}`, { method: "DELETE" }), "Shot deleted.")} onSave={saveShot} />)}{addingShotTo === scene.id && !historical && <ShotForm busy={busy} assets={assetVersions} onSubmit={(event) => void addShot(event, scene)} />}</div>
      </article>)}</div>}
    </>}
  </div>;
}

function SceneFields({ scene, characters, locations }: { scene?: StoryboardScene; characters: CharacterRecord[]; locations: LocationRecord[] }) {
  const dialogueText = scene?.dialogue.map((line) => `${String(line.character ?? "")}: ${String(line.line ?? "")}`).join("\n") ?? "";
  const narrationText = scene?.narration.map((item) => typeof item === "string" ? item : String((item as Record<string, unknown>).text ?? "")).join("\n") ?? "";
  return <div className="storyboard-form-grid"><label>Title<input name="title" required maxLength={200} defaultValue={scene?.title ?? ""} /></label><label>Location<select name="location_id" defaultValue={scene?.location_id ?? ""}><option value="">Unassigned</option>{locations.map((location) => <option key={location.id} value={location.id}>{location.name}</option>)}</select></label><label>Location note<input name="location_name" maxLength={200} defaultValue={scene?.location_name ?? ""} placeholder="Optional set or area" /></label><label>Time of day<input name="time_of_day" maxLength={80} defaultValue={scene?.time_of_day ?? ""} placeholder="Dawn, night…" /></label><label>Planned duration (seconds)<input name="duration_seconds" type="number" min={0} max={86400} defaultValue={scene?.duration_seconds ?? 0} /></label><label>Characters<select name="character_ids" multiple defaultValue={scene?.character_ids ?? []}>{characters.map((character) => <option key={character.id} value={character.id}>{character.name}</option>)}</select></label><label className="storyboard-wide">Description<textarea name="description" maxLength={12000} rows={3} defaultValue={scene?.description ?? ""} /></label><label className="storyboard-wide">Dialogue <small>One line per entry: Character: dialogue</small><textarea name="dialogue" rows={3} defaultValue={dialogueText} /></label><label className="storyboard-wide">Narration <small>One narration line per row</small><textarea name="narration" rows={2} defaultValue={narrationText} /></label><label className="storyboard-wide">Sound requirements <small>One item per line</small><textarea name="sounds" rows={2} defaultValue={scene?.sound_requirements.join("\n") ?? ""} /></label></div>;
}

function parseDialogue(value: string): Array<{ character: string; line: string; stage_direction: string | null }> {
  return value.split("\n").map((row) => row.trim()).filter(Boolean).map((row) => { const separator = row.indexOf(":"); return { character: separator < 0 ? "Narrator" : row.slice(0, separator).trim(), line: separator < 0 ? row : row.slice(separator + 1).trim(), stage_direction: null }; });
}

function ShotForm({ busy, assets, onSubmit, shot }: { busy: boolean; assets: ProjectAssetVersion[]; onSubmit: (event: FormEvent<HTMLFormElement>) => void; shot?: StoryboardShot }) {
  const positions = shot?.character_positions.map((item) => `${String(item.character ?? "")}: ${String(item.position ?? "")}`).join("\n") ?? "";
  return <form className="storyboard-shot-form" onSubmit={onSubmit}><div className="storyboard-form-grid"><label>Camera angle<input name="camera_angle" maxLength={120} defaultValue={shot?.camera_angle ?? ""} placeholder="Eye level" /></label><label>Camera movement<input name="camera_movement" maxLength={120} defaultValue={shot?.camera_movement ?? ""} placeholder="Slow dolly in" /></label><label>Shot size<input name="shot_size" maxLength={80} defaultValue={shot?.shot_size ?? ""} placeholder="Medium close-up" /></label><label>Duration (seconds)<input name="duration_seconds" type="number" min={0} max={86400} defaultValue={shot?.duration_seconds ?? 0} /></label><label>Storyboard reference<select name="reference" defaultValue={shot?.storyboard_asset_version_id ?? ""}><option value="">No reference image</option>{assets.filter((asset) => asset.mime_type.startsWith("image/")).map((asset) => <option key={asset.id} value={asset.id}>{asset.original_filename} · v{asset.version_number}</option>)}</select></label><label>Character positions <small>One per line: name: position</small><textarea name="positions" rows={2} defaultValue={positions} /></label><label className="storyboard-wide">Action<input name="action" maxLength={8000} defaultValue={shot?.action ?? ""} /></label><label className="storyboard-wide">Expression<input name="expression" maxLength={300} defaultValue={shot?.expression ?? ""} /></label></div><div className="storyboard-actions"><button className="primary-button" disabled={busy}>{shot ? "Save shot" : "Add shot"}</button></div></form>;
}

function ShotCard({ shot, index, scene, readOnly, busy, assetVersions, onMove, onDelete, onSave }: { shot: StoryboardShot; index: number; scene: StoryboardScene; readOnly: boolean; busy: boolean; assetVersions: ProjectAssetVersion[]; onMove: (direction: number) => void; onDelete: () => void; onSave: (event: FormEvent<HTMLFormElement>, shot: StoryboardShot) => void }) {
  const [editing, setEditing] = useState(false);
  return <div className="storyboard-shot"><div className="shot-card-head"><strong>SHOT {shot.shot_order}</strong><span>{shot.shot_size || "Size unset"} · {shot.camera_angle || "Angle unset"} · {shot.duration_seconds}s</span>{!readOnly && <div className="storyboard-actions"><button aria-label={`Move shot ${shot.shot_order} up`} disabled={busy || index === 0} onClick={() => onMove(-1)}>↑</button><button aria-label={`Move shot ${shot.shot_order} down`} disabled={busy || index === scene.shots.length - 1} onClick={() => onMove(1)}>↓</button><button className="quiet-button" onClick={() => setEditing(!editing)}>{editing ? "Close" : "Edit"}</button><button className="danger-button" onClick={onDelete}>Delete</button></div>}</div><p>{shot.action || "No action noted."}{shot.expression ? ` · ${shot.expression}` : ""}{shot.camera_movement ? ` · ${shot.camera_movement}` : ""}</p>{shot.storyboard_asset_version_id && <small>Reference: {assetVersions.find((item) => item.id === shot.storyboard_asset_version_id)?.original_filename ?? "Saved asset version"}</small>}{editing && !readOnly && <ShotForm shot={shot} assets={assetVersions} busy={busy} onSubmit={(event) => onSave(event, shot)} />}</div>;
}
