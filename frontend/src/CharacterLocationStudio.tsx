import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import type { ApiEnvelope, Approval, CharacterCostume, CharacterRecord, CharacterProfile, CreativeAssetAssignment, CreativeDependency, LocationProfile, LocationRecord, Project, ProjectAsset, ProjectAssetVersion } from "../../shared/contracts/api";

const API = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";
type Mode = "character" | "location";
type RecordItem = CharacterRecord | LocationRecord;
type FieldValue = string | string[];
type Profile = Record<string, FieldValue>;
type Asset = ProjectAsset & { versions: ProjectAssetVersion[] };
type Props = { mode: Mode; projects: Project[]; selectedProject: string; onSelectProject: (id: string) => void };

const blankCharacter: CharacterProfile = { role: "", description: "", appearance: "", clothing: "", personality: "", age_range: "", voice_assignment: "", rig_information: "", continuity_notes: "" };
const blankLocation: LocationProfile = { description: "", environment_type: "", lighting: "", props: [], continuity_notes: "" };
const characterFields = ["role", "description", "appearance", "clothing", "personality", "age_range", "voice_assignment", "rig_information", "continuity_notes"];
const locationFields = ["description", "environment_type", "lighting", "props", "continuity_notes"];
const labels: Record<string, string> = { role: "Story role", description: "Description", appearance: "Appearance", clothing: "Clothing", personality: "Personality", age_range: "Age range", voice_assignment: "Voice assignment", rig_information: "Rig information", continuity_notes: "Continuity notes", environment_type: "Environment type", lighting: "Lighting", props: "Props" };

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.error?.message ?? `Request failed (${response.status})`);
  return body as T;
}

export default function CharacterLocationStudio({ mode, projects, selectedProject, onSelectProject }: Props) {
  const resource = mode === "character" ? "characters" : "locations";
  const [records, setRecords] = useState<RecordItem[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [profile, setProfile] = useState<Profile>(mode === "character" ? { ...blankCharacter } : { ...blankLocation });
  const [assets, setAssets] = useState<Asset[]>([]);
  const [otherTargets, setOtherTargets] = useState<Array<{ id: string; name: string; type: string }>>([]);
  const [profileAssets, setProfileAssets] = useState<CreativeAssetAssignment[]>([]);
  const [costumeAssets, setCostumeAssets] = useState<CreativeAssetAssignment[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [dependencies, setDependencies] = useState<CreativeDependency[]>([]);
  const [costumeId, setCostumeId] = useState("");
  const [costumeVersionId, setCostumeVersionId] = useState("");
  const [costumeProfile, setCostumeProfile] = useState<Profile>({ description: "", clothing: "", appearance: "", color_palette: "", continuity_notes: "" });
  const [costumeName, setCostumeName] = useState("");
  const [costumeFormOpen, setCostumeFormOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const blank = useMemo<Profile>(() => mode === "character" ? { ...blankCharacter } : { ...blankLocation }, [mode]);
  const currentRecord = records.find((item) => item.id === selectedId) ?? null;
  const history = currentRecord?.history ?? [];
  const selectedVersion = history.find((item) => item.id === versionId) ?? currentRecord?.version;
  const isCurrentVersion = Boolean(currentRecord && selectedVersion && currentRecord.version.id === selectedVersion.id);
  const selectedCostume = mode === "character" ? (currentRecord as CharacterRecord | null)?.costumes.find((item) => item.id === costumeId) ?? null : null;
  const selectedCostumeVersion = selectedCostume?.history.find((item) => item.id === costumeVersionId) ?? selectedCostume?.version;
  const isCurrentCostume = Boolean(selectedCostume && selectedCostumeVersion?.id === selectedCostume.version.id);
  const ownerType = mode;
  const profileApprovalKey = mode === "character" ? "character_version_id" : "location_version_id";
  const profileApproval = approvals.find((item) => item[profileApprovalKey] === selectedVersion?.id);
  const costumeApproval = approvals.find((item) => item.costume_version_id === selectedCostumeVersion?.id);
  const fields = mode === "character" ? characterFields : locationFields;

  const refresh = useCallback(async (preferredId = selectedId) => {
    if (!selectedProject) { setRecords([]); setSelectedId(""); return; }
    setLoading(true); setError("");
    try {
      const response = await api<ApiEnvelope<RecordItem[]>>(`/api/v1/projects/${selectedProject}/${resource}`);
      setRecords(response.data);
      setSelectedId(response.data.some((item) => item.id === preferredId) ? preferredId : response.data[0]?.id ?? "");
      const [projectAssetsResponse, projectApprovals, otherList] = await Promise.all([
        api<ApiEnvelope<Asset[]>>(`/api/v1/projects/${selectedProject}/assets`),
        api<ApiEnvelope<Approval[]>>(`/api/v1/approvals?project_id=${selectedProject}&limit=500`),
        api<ApiEnvelope<Array<{ id: string; name: string }>>>(`/api/v1/projects/${selectedProject}/${mode === "character" ? "locations" : "characters"}`),
      ]);
      const projectAssets = await Promise.all(projectAssetsResponse.data.map(async (asset) => ({ ...asset, versions: (await api<ApiEnvelope<ProjectAssetVersion[]>>(`/api/v1/assets/${asset.id}/versions`)).data })));
      setAssets(projectAssets); setApprovals(projectApprovals.data); setOtherTargets(otherList.data.map((item) => ({ ...item, type: mode === "character" ? "location" : "character" })));
    } catch (reason) { setError(reason instanceof Error ? reason.message : `Could not load ${resource}.`); }
    finally { setLoading(false); }
  }, [resource, selectedProject, selectedId]);

  useEffect(() => { setRecords([]); setSelectedId(""); setVersionId(""); void refresh(""); }, [selectedProject, resource]);
  useEffect(() => {
    setVersionId(currentRecord?.version.id ?? "");
    setProfile(currentRecord ? { ...(currentRecord.version.profile as object) } : { ...blank });
    setCostumeId(""); setCostumeVersionId(""); setCostumeFormOpen(false);
  }, [currentRecord?.id, currentRecord?.version.id, blank]);
  useEffect(() => {
    const version = history.find((item) => item.id === versionId) ?? currentRecord?.version;
    if (version) setProfile({ ...(version.profile as object) });
  }, [versionId, currentRecord?.id]);
  useEffect(() => {
    if (!selectedCostume) { setCostumeVersionId(""); return; }
    setCostumeName(selectedCostume.name);
    setCostumeVersionId(selectedCostume.version.id);
    setCostumeProfile({ ...(selectedCostume.version.profile as object) });
  }, [costumeId, selectedCostume?.version.id]);
  useEffect(() => {
    if (!currentRecord) { setDependencies([]); return; }
    void api<ApiEnvelope<CreativeDependency[]>>(`/api/v1/creative/${mode}/${currentRecord.id}/dependencies`).then((result) => setDependencies(result.data)).catch(() => setDependencies([]));
  }, [mode, currentRecord?.id]);
  useEffect(() => {
    if (!currentRecord || !versionId) { setProfileAssets([]); return; }
    void api<ApiEnvelope<CreativeAssetAssignment[]>>(`/api/v1/creative-assets/${mode}/${currentRecord.id}?version_id=${versionId}`).then((result) => setProfileAssets(result.data)).catch(() => setProfileAssets([]));
  }, [mode, currentRecord?.id, versionId]);
  useEffect(() => {
    if (!selectedCostume || !costumeVersionId) { setCostumeAssets([]); return; }
    void api<ApiEnvelope<CreativeAssetAssignment[]>>(`/api/v1/creative-assets/costume/${selectedCostume.id}?version_id=${costumeVersionId}`).then((result) => setCostumeAssets(result.data)).catch(() => setCostumeAssets([]));
  }, [selectedCostume?.id, costumeVersionId]);

  function setField(field: string, value: FieldValue) { setProfile((old) => ({ ...old, [field]: value })); }
  function setCostumeField(field: string, value: FieldValue) { setCostumeProfile((old) => ({ ...old, [field]: value })); }

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!selectedProject) return;
    const form = new FormData(event.currentTarget); const name = String(form.get("name") ?? "").trim();
    const body: Record<string, unknown> = { ...profile, name };
    if (mode === "location") body.props = String(profile.props ?? "").split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
    setBusy(true); setError("");
    try {
      const path = currentRecord ? `/api/v1/${resource}/${currentRecord.id}` : `/api/v1/projects/${selectedProject}/${resource}`;
      await api(path, { method: currentRecord ? "PATCH" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      await refresh(currentRecord?.id); setNotice(currentRecord ? "Saved as a new profile version." : `${mode === "character" ? "Character" : "Location"} profile created.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save this profile."); }
    finally { setBusy(false); }
  }

  async function addAsset(event: FormEvent<HTMLFormElement>, owner: { type: string; id: string; version: string }) {
    event.preventDefault(); const form = new FormData(event.currentTarget); const assetVersionId = String(form.get("asset_version_id") ?? "");
    setBusy(true); setError("");
    try {
      await api("/api/v1/creative-assets", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ owner_type: owner.type, owner_id: owner.id, owner_version_id: owner.version, asset_version_id: assetVersionId, purpose: String(form.get("purpose") ?? "other") }) });
      await refresh(currentRecord?.id); setNotice("Project asset linked to this profile version.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not assign this asset."); }
    finally { setBusy(false); }
  }

  async function unassign(assignmentId: string) {
    setBusy(true); setError("");
    try { await api(`/api/v1/creative-assets/${assignmentId}`, { method: "DELETE" }); await refresh(currentRecord?.id); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not remove the asset reference."); }
    finally { setBusy(false); }
  }

  async function requestApproval(type: string, id: string, version: string) {
    setBusy(true); setError("");
    try {
      await api(`/api/v1/creative/${type}/${id}/versions/${version}/approval`, { method: "POST" });
      await refresh(currentRecord?.id); setNotice("Approval requested for this exact profile version.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not request approval."); }
    finally { setBusy(false); }
  }

  async function decideApproval(approval: Approval, decision: "approved" | "rejected" | "revision_requested") {
    setBusy(true); setError("");
    try {
      await api(`/api/v1/approvals/${approval.id}/decision`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ decision }) });
      await refresh(currentRecord?.id); setNotice(`Version marked ${decision.replaceAll("_", " ")}.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save the approval decision."); }
    finally { setBusy(false); }
  }

  async function saveCostume(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!selectedId) return;
    const form = new FormData(event.currentTarget); const name = String(form.get("costume_name") ?? "").trim();
    setBusy(true); setError("");
    try {
      const path = selectedCostume ? `/api/v1/costumes/${selectedCostume.id}` : `/api/v1/characters/${selectedId}/costumes`;
      const saved = await api<ApiEnvelope<CharacterCostume>>(path, { method: selectedCostume ? "PATCH" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...costumeProfile, name }) });
      setCostumeId(saved.data.id); setCostumeName(saved.data.name); setCostumeFormOpen(false);
      await refresh(selectedId); setNotice(selectedCostume ? "Costume saved as a new version." : "Costume created.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save the costume."); }
    finally { setBusy(false); }
  }

  async function addDependency(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!currentRecord) return;
    const form = new FormData(event.currentTarget); const [target_type, target_id] = String(form.get("target") ?? "").split(":");
    if (!target_type || !target_id) return;
    setBusy(true); setError("");
    try {
      await api("/api/v1/creative/dependencies", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ source_type: mode, source_id: currentRecord.id, target_type, target_id, relation: String(form.get("relation") ?? "related to") }) });
      const response = await api<ApiEnvelope<CreativeDependency[]>>(`/api/v1/creative/${mode}/${currentRecord.id}/dependencies`); setDependencies(response.data); setNotice("Dependency recorded.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not record dependency."); }
    finally { setBusy(false); }
  }

  const targets: Array<{ id: string; name: string; type: string }> = useMemo(() => [
    ...records.filter((item) => item.id !== currentRecord?.id).map((item) => ({ id: item.id, name: item.name, type: mode })),
    ...otherTargets,
  ], [mode, records, currentRecord?.id, otherTargets]);

  return <div className="page-content creative-studio">
    <section className="page-heading"><div><p className="eyebrow">PROJECT CREATIVE BIBLE</p><h1>{mode === "character" ? "Character Studio" : "Location Studio"}</h1><p className="heading-sub">Maintain reusable profiles, exact version history, and linked project assets.</p></div><label className="creative-project-select">Project<select value={selectedProject} onChange={(event) => onSelectProject(event.target.value)}><option value="">Choose project</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label></section>
    {error && <div className="manager-alert" role="alert">{error}<button onClick={() => setError("")}>Dismiss</button></div>}{notice && <div className="manager-notice" role="status">{notice}<button onClick={() => setNotice("")}>Dismiss</button></div>}
    <section className="creative-layout"><aside className="panel creative-list"><div className="panel-heading"><div><h2>{mode === "character" ? "Characters" : "Locations"}</h2><p>{records.length} project profiles</p></div><button className="quiet-button" disabled={!selectedProject} onClick={() => { setSelectedId(""); setVersionId(""); setProfile({ ...blank }); setCostumeId(""); }}>＋ New</button></div>{loading ? <p className="creative-muted">Loading…</p> : records.length ? records.map((item) => <button key={item.id} className={`creative-list-item ${selectedId === item.id ? "selected" : ""}`} onClick={() => setSelectedId(item.id)}><strong>{item.name}</strong><span>v{item.current_version}</span></button>) : <p className="creative-muted">{selectedProject ? `No ${resource} added to this project yet.` : "Choose a project to get started."}</p>}</aside>
      <div className="creative-main">{selectedProject ? <section className="panel creative-profile"><div className="panel-heading"><div><h2>{currentRecord?.name ?? (mode === "character" ? "New character profile" : "New location profile")}</h2><p>{currentRecord ? `Current version ${currentRecord.current_version}` : "New project-linked profile"}</p></div>{currentRecord && <label className="creative-version-select">Version<select value={versionId || currentRecord.version.id} onChange={(event) => setVersionId(event.target.value)}>{history.map((version) => <option key={version.id} value={version.id}>v{version.version_number} · {new Date(version.created_at).toLocaleString()}</option>)}</select></label>}</div>
        <form onSubmit={(event) => void saveProfile(event)} className="creative-form"><label>Name<input name="name" maxLength={160} required value={currentRecord?.name ?? ""} onChange={(event) => { if (currentRecord) setRecords((old) => old.map((item) => item.id === currentRecord.id ? { ...item, name: event.target.value } as RecordItem : item)); }} placeholder={mode === "character" ? "Character name" : "Location name"} /></label>
          {fields.map((field) => <label key={field} className={field === "description" || field === "appearance" || field === "clothing" || field === "personality" || field === "lighting" || field === "continuity_notes" || field === "props" ? "creative-field-wide" : ""}>{labels[field]}{field === "props" ? <textarea value={Array.isArray(profile[field]) ? profile[field].join("\n") : String(profile[field] ?? "")} onChange={(event) => setField(field, event.target.value.split(/\r?\n/))} rows={3} disabled={!isCurrentVersion && !!currentRecord} placeholder="One item per line" /> : ["description", "appearance", "clothing", "personality", "lighting", "rig_information", "continuity_notes"].includes(field) ? <textarea value={String(profile[field] ?? "")} onChange={(event) => setField(field, event.target.value)} rows={3} disabled={!isCurrentVersion && !!currentRecord} /> : <input value={String(profile[field] ?? "")} onChange={(event) => setField(field, event.target.value)} disabled={!isCurrentVersion && !!currentRecord} />}</label>)}
          <div className="creative-form-actions"><button className="primary-button" disabled={busy || (!!currentRecord && !isCurrentVersion)}>{busy ? "Saving…" : currentRecord ? "Save new version" : `Create ${mode}`}</button></div>
        </form>
        {currentRecord && <div className="creative-approval-row"><div><strong>Profile approval</strong><span>{profileApproval?.decision ?? "No review requested for this version"} · {selectedVersion?.id === currentRecord.version.id ? "current" : "historical"} version</span></div>{!profileApproval && isCurrentVersion && <button className="quiet-button" disabled={busy} onClick={() => void requestApproval(mode, currentRecord.id, currentRecord.version.id)}>Request approval</button>}{profileApproval?.decision === "pending" && <ApprovalButtons approval={profileApproval} busy={busy} decide={decideApproval} />}</div>}
      </section> : <section className="panel creative-empty"><strong>Choose a project</strong><span>Characters and locations belong to a project, so their references can be reused throughout its production.</span></section>}

      {currentRecord && <AssetGallery title={mode === "character" ? "Character reference gallery" : "Location asset gallery"} ownerType={ownerType} ownerId={currentRecord.id} ownerVersionId={versionId || currentRecord.version.id} assignments={profileAssets} assets={assets} busy={busy} addAsset={addAsset} unassign={unassign} current={isCurrentVersion} />}

      {mode === "character" && currentRecord && <section className="panel costume-panel"><div className="panel-heading"><div><h2>Costumes</h2><p>Costume changes are versioned separately from character profiles.</p></div><button className="quiet-button" onClick={() => { setCostumeId(""); setCostumeProfile({ description: "", clothing: "", appearance: "", color_palette: "", continuity_notes: "" }); }}>＋ Add costume</button></div>
        {(currentRecord as CharacterRecord).costumes.map((costume) => <button className={`creative-list-item costume-select ${costumeId === costume.id ? "selected" : ""}`} key={costume.id} onClick={() => { setCostumeId(costume.id); setCostumeFormOpen(false); }}><strong>{costume.name}</strong><span>v{costume.current_version}</span></button>)}
        <button className="quiet-button" onClick={() => { setCostumeId(""); setCostumeName(""); setCostumeProfile({ description: "", clothing: "", appearance: "", color_palette: "", continuity_notes: "" }); setCostumeFormOpen(true); }}>＋ New costume</button>
        {selectedCostume || costumeFormOpen ? <><form className="creative-form costume-form" onSubmit={(event) => void saveCostume(event)}><label>Name<input name="costume_name" required maxLength={160} value={costumeName} onChange={(event) => setCostumeName(event.target.value)} disabled={!!selectedCostume && !isCurrentCostume} /></label>{["description", "clothing", "appearance", "color_palette", "continuity_notes"].map((field) => <label key={field}>{labels[field] ?? field.replaceAll("_", " ")}{field === "description" || field === "clothing" || field === "appearance" || field === "continuity_notes" ? <textarea value={String(costumeProfile[field] ?? "")} onChange={(event) => setCostumeField(field, event.target.value)} rows={2} disabled={!isCurrentCostume && !!selectedCostume} /> : <input value={String(costumeProfile[field] ?? "")} onChange={(event) => setCostumeField(field, event.target.value)} disabled={!isCurrentCostume && !!selectedCostume} />}</label>)}{selectedCostume && <label>Costume version<select value={costumeVersionId} onChange={(event) => { const version = selectedCostume.history.find((item) => item.id === event.target.value); setCostumeVersionId(event.target.value); if (version) setCostumeProfile({ ...(version.profile as object) }); }}>{selectedCostume.history.map((version) => <option key={version.id} value={version.id}>v{version.version_number} · {new Date(version.created_at).toLocaleString()}</option>)}</select></label>}<div className="creative-form-actions"><button className="primary-button" disabled={busy || (!!selectedCostume && !isCurrentCostume)}>{selectedCostume ? "Save new costume version" : "Create costume"}</button></div></form>{selectedCostume && <><AssetGallery title="Costume references" ownerType="costume" ownerId={selectedCostume.id} ownerVersionId={costumeVersionId || selectedCostume.version.id} assignments={costumeAssets} assets={assets} busy={busy} addAsset={addAsset} unassign={unassign} current={isCurrentCostume} />{costumeApproval?.decision === "pending" ? <ApprovalButtons approval={costumeApproval} busy={busy} decide={decideApproval} /> : !costumeApproval && isCurrentCostume && <button className="quiet-button" disabled={busy} onClick={() => void requestApproval("costume", selectedCostume.id, selectedCostume.version.id)}>Request costume approval</button>}</>}</> : null}
      </section>}

      {currentRecord && <section className="panel dependency-panel"><div className="panel-heading"><div><h2>Dependencies</h2><p>Record related profiles and production dependencies in this project.</p></div></div><form className="dependency-form" onSubmit={(event) => void addDependency(event)}><label>Related profile<select name="target" required defaultValue=""><option value="" disabled>Choose profile</option>{targets.map((item) => <option key={`${item.type}:${item.id}`} value={`${item.type}:${item.id}`}>{item.type} · {item.name}</option>)}</select></label><label>Relationship<input name="relation" required maxLength={80} defaultValue="appears in" /></label><button className="quiet-button" disabled={busy || !targets.length}>Add dependency</button></form>{dependencies.length ? dependencies.map((item) => <div className="dependency-row" key={item.id}><span>{item.target_type} · {item.target_name}</span><strong>{item.relation}</strong><button className="danger-button" onClick={async () => { await api(`/api/v1/creative/dependencies/${item.id}`, { method: "DELETE" }); const result = await api<ApiEnvelope<CreativeDependency[]>>(`/api/v1/creative/${mode}/${currentRecord.id}/dependencies`); setDependencies(result.data); }}>Remove</button></div>) : <p className="creative-muted">No dependencies recorded.</p>}</section>}
      </div>
    </section>
  </div>;
}

function ApprovalButtons({ approval, busy, decide }: { approval: Approval; busy: boolean; decide: (approval: Approval, decision: "approved" | "rejected" | "revision_requested") => Promise<void> }) {
  return <div className="creative-action-row"><button className="quiet-button" disabled={busy} onClick={() => void decide(approval, "revision_requested")}>Request revision</button><button className="danger-button" disabled={busy} onClick={() => void decide(approval, "rejected")}>Reject</button><button className="primary-button" disabled={busy} onClick={() => void decide(approval, "approved")}>Approve version</button></div>;
}

function AssetGallery({ title, ownerType, ownerId, ownerVersionId, assignments, assets, busy, addAsset, unassign, current }: { title: string; ownerType: string; ownerId: string; ownerVersionId: string; assignments: CreativeAssetAssignment[]; assets: Asset[]; busy: boolean; addAsset: (event: FormEvent<HTMLFormElement>, owner: { type: string; id: string; version: string }) => Promise<void>; unassign: (id: string) => Promise<void>; current: boolean }) {
  const owner = { type: ownerType, id: ownerId, version: ownerVersionId };
  return <section className="panel asset-gallery"><div className="panel-heading"><div><h2>{title}</h2><p>References are files with the indicated asset type; a reference image is not a completed 3D model.</p></div></div>
    {assignments.length ? <div className="creative-asset-grid">{assignments.map((item) => <article className="creative-asset-card" key={item.id}>{item.asset_type === "image" ? <img src={`${API}${item.download_url}`} alt={item.original_filename} loading="lazy" /> : <div className="asset-placeholder" aria-hidden="true">▧</div>}<strong title={item.original_filename}>{item.original_filename}</strong><span>{item.purpose.replaceAll("_", " ")} · {item.asset_type} · asset v{item.assigned_asset_version}</span><button className="danger-button" disabled={busy} onClick={() => void unassign(item.id)}>Remove reference</button></article>)}</div> : <p className="creative-muted">No assets assigned yet.</p>}
    {current && <form className="asset-assignment-form" onSubmit={(event) => void addAsset(event, owner)}><label>Existing project asset<select name="asset_version_id" defaultValue="" required><option value="" disabled>Choose asset and version</option>{assets.flatMap((asset) => asset.versions.map((version) => ({ asset, version }))).map(({ asset, version }) => <option key={version.id} value={version.id}>{asset.original_filename} · {asset.asset_type} · v{version.version_number}</option>)}</select></label><label>Purpose<select name="purpose" defaultValue="reference_image">{(ownerType === "location" ? ["reference_image", "blender_asset", "prop_reference", "other"] : ["reference_image", "model_reference", "blender_asset", "rig_reference", "other"]).map((item) => <option key={item} value={item}>{item.replaceAll("_", " ")}</option>)}</select></label><button className="quiet-button" disabled={busy || !assets.length}>Assign asset</button></form>}
  </section>;
}
