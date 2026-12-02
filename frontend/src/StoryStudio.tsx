import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import type { ApiEnvelope, Approval, Project, ProviderStatus, Story, StoryContent, StoryVersion } from "../../shared/contracts/api";

const API = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";
const sectionLabels: Record<keyof StoryContent, string> = { concept: "Story concept", logline: "Logline", synopsis: "Synopsis", plot_structure: "Plot structure", characters: "Characters", conflict: "Central conflict", twists: "Twists", climax: "Climax", ending: "Ending", scenes: "Scenes and screenplay" };
const textSections = new Set<keyof StoryContent>(["concept", "logline", "synopsis", "conflict", "climax", "ending"]);

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.error?.message ?? `Request failed (${response.status})`);
  return body as T;
}

export default function StoryStudio({ projects, selectedProject, onSelectProject }: { projects: Project[]; selectedProject: string; onSelectProject: (id: string) => void }) {
  const [stories, setStories] = useState<Story[]>([]);
  const [story, setStory] = useState<Story | null>(null);
  const [versions, setVersions] = useState<StoryVersion[]>([]);
  const [activeVersion, setActiveVersion] = useState<StoryVersion | null>(null);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [provider, setProvider] = useState<ProviderStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [section, setSection] = useState<keyof StoryContent>("logline");
  const [sectionValue, setSectionValue] = useState("");
  const [model, setModel] = useState("");

  const loadProvider = useCallback(async () => {
    try {
      const response = await api<ApiEnvelope<ProviderStatus & { models: string[] }>>("/api/v1/providers/ollama/check", { method: "POST" });
      setProvider(response.data);
      setModel((current) => current && response.data.models.includes(current) ? current : response.data.models[0] ?? "");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not check the local language model."); }
  }, []);

  const loadStories = useCallback(async (projectId: string) => {
    if (!projectId) { setStories([]); setStory(null); setActiveVersion(null); setVersions([]); setApprovals([]); return; }
    setLoading(true); setError("");
    try {
      const response = await api<ApiEnvelope<Story[]>>(`/api/v1/projects/${projectId}/stories`);
      setStories(response.data);
      if (!response.data.some((item) => item.id === story?.id)) { setStory(null); setActiveVersion(null); setVersions([]); setApprovals([]); }
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load stories."); }
    finally { setLoading(false); }
  }, [story?.id]);

  const refreshStory = useCallback(async (storyId: string, versionId?: string) => {
    const [detail, history, review] = await Promise.all([
      api<ApiEnvelope<Story>>(`/api/v1/stories/${storyId}`),
      api<ApiEnvelope<StoryVersion[]>>(`/api/v1/stories/${storyId}/versions`),
      api<ApiEnvelope<Approval[]>>(`/api/v1/approvals?limit=500`),
    ]);
    setStory(detail.data);
    setVersions(history.data);
    const selected = versionId ? history.data.find((item) => item.id === versionId) : detail.data.version;
    if (selected && selected.id !== detail.data.version.id) {
      const historical = await api<ApiEnvelope<StoryVersion>>(`/api/v1/stories/${storyId}/versions/${selected.id}`);
      setActiveVersion(historical.data);
    } else setActiveVersion(selected ?? detail.data.version);
    setApprovals(review.data.filter((item) => history.data.some((version) => version.id === item.story_version_id)));
  }, []);

  useEffect(() => { void loadStories(selectedProject); }, [loadStories, selectedProject]);
  useEffect(() => { void loadProvider(); }, [loadProvider]);
  useEffect(() => { setSectionValue(""); }, [activeVersion, section]);

  const selectedApproval = useMemo(() => approvals.find((item) => item.story_version_id === activeVersion?.id), [approvals, activeVersion?.id]);
  const isCurrentVersion = Boolean(story && activeVersion && story.version.id === activeVersion.id);

  async function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedProject || !model) return;
    const form = new FormData(event.currentTarget);
    const lines = (value: FormDataEntryValue | null) => String(value ?? "").split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
    const payload = { title: String(form.get("title") ?? "").trim(), story_idea: String(form.get("story_idea") ?? "").trim(), genre: String(form.get("genre") ?? "drama"), language: String(form.get("language") ?? "hi"), target_duration_minutes: Number(form.get("target_duration_minutes") ?? 15), audience: String(form.get("audience") ?? "General audience"), tone: String(form.get("tone") ?? "Cinematic"), creative_constraints: lines(form.get("creative_constraints")), character_requirements: lines(form.get("character_requirements")), model };
    setBusy("generate"); setError(""); setNotice("The local model is generating a structured story. This can take a while.");
    try {
      const result = await api<ApiEnvelope<Story>>(`/api/v1/projects/${selectedProject}/stories/generate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      await loadStories(selectedProject);
      await refreshStory(result.data.id);
      setNotice("Story saved as version 1 from the selected local model.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Story generation failed."); setNotice(""); }
    finally { setBusy(""); }
  }

  async function saveSection(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!story || !isCurrentVersion) return;
    let value: unknown = sectionValue;
    if (!textSections.has(section)) { try { value = JSON.parse(sectionValue); } catch { setError("Enter valid JSON for this structured section."); return; } }
    setBusy("edit"); setError("");
    try {
      await api(`/api/v1/stories/${story.id}/sections`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ section, value }) });
      await refreshStory(story.id); await loadStories(selectedProject); setNotice("Saved as a new story version.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save this section."); }
    finally { setBusy(""); }
  }

  async function regenerate() {
    if (!story || !isCurrentVersion || !model) return;
    setBusy("regenerate"); setError(""); setNotice("The selected section is being regenerated by the local model.");
    try {
      await api(`/api/v1/stories/${story.id}/sections/${section}/regenerate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ model }) });
      await refreshStory(story.id); await loadStories(selectedProject); setNotice(`Regenerated ${sectionLabels[section]} as a new version.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Section regeneration failed."); setNotice(""); }
    finally { setBusy(""); }
  }

  async function requestApproval() {
    if (!story || !activeVersion || !isCurrentVersion || selectedApproval) return;
    setBusy("approval"); setError("");
    try {
      await api(`/api/v1/stories/${story.id}/versions/${activeVersion.id}/approval`, { method: "POST" });
      await refreshStory(story.id); setNotice("Review requested for this exact story version.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not request review."); }
    finally { setBusy(""); }
  }

  async function decide(decision: "approved" | "rejected" | "revision_requested") {
    if (!selectedApproval) return;
    setBusy("approval"); setError("");
    try {
      await api(`/api/v1/approvals/${selectedApproval.id}/decision`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ decision }) });
      await refreshStory(story!.id); setNotice(`Version ${activeVersion?.version_number} marked ${decision.replaceAll("_", " ")}.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save the approval decision."); }
    finally { setBusy(""); }
  }

  async function exportStory(format: "markdown" | "html") {
    if (!story || !activeVersion || selectedApproval?.decision !== "approved") return;
    setBusy("export"); setError("");
    try {
      const response = await fetch(`${API}/api/v1/stories/${story.id}/versions/${activeVersion.id}/export?format=${format}`);
      if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(body?.error?.message ?? `Export failed (${response.status})`); }
      const url = URL.createObjectURL(await response.blob()); const link = document.createElement("a"); link.href = url; link.download = `${story.title.replace(/[^\p{L}\p{N}-]+/gu, "-").replace(/^-|-$/g, "") || "story"}-v${activeVersion.version_number}.${format === "markdown" ? "md" : "html"}`; link.click(); URL.revokeObjectURL(url); setNotice("Approved story version exported.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Export failed."); }
    finally { setBusy(""); }
  }

  const currentContent = activeVersion?.content;
  const displayedValue = sectionValue || (currentContent ? textSections.has(section) ? String(currentContent[section]) : JSON.stringify(currentContent[section], null, 2) : "");

  return <div className="page-content story-studio">
    <section className="page-heading"><div><p className="eyebrow">STORY AND SCREENPLAY</p><h1>Story Studio</h1><p className="heading-sub">Build structured stories with your installed local language model.</p></div><label className="story-project-select">Project<select value={selectedProject} onChange={(event) => onSelectProject(event.target.value)}><option value="">Choose project</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label></section>
    {error && <div className="manager-alert" role="alert">{error}<button onClick={() => setError("")}>Dismiss</button></div>}
    {notice && <div className="manager-notice" role="status">{notice}<button onClick={() => setNotice("")}>Dismiss</button></div>}
    <section className="panel local-model-panel"><div><strong>Local language model</strong><span>{provider ? `${provider.status}${provider.version ? ` · ${provider.version}` : ""}${provider.enabled ? " · enabled" : " · disabled"}` : "Checking Ollama…"}</span></div><label>Installed model<select value={model} onChange={(event) => setModel(event.target.value)} disabled={!provider?.models.length}><option value="">{provider?.models.length ? "Choose installed model" : "No local models detected"}</option>{provider?.models.map((name) => <option key={name} value={name}>{name}</option>)}</select></label><button className="quiet-button" onClick={() => void loadProvider()} disabled={!!busy}>Check Ollama</button>{provider && !provider.enabled && <p>Enable Ollama in Providers before requesting generation.</p>}</section>
    <section className="story-layout">
      <aside className="panel story-list"><div className="panel-heading"><div><h2>Stories</h2><p>{stories.length} saved</p></div></div>{loading ? <p className="story-muted">Loading stories…</p> : !selectedProject ? <p className="story-muted">Choose a project to view or create stories.</p> : stories.length === 0 ? <p className="story-muted">No generated stories in this project yet.</p> : stories.map((item) => <button key={item.id} className={`story-list-item ${story?.id === item.id ? "selected" : ""}`} onClick={() => { setError(""); setNotice(""); void refreshStory(item.id); }}><strong>{item.title}</strong><span>Version {item.current_version}</span></button>)}</aside>
      <div className="story-main">
        <details className="panel story-generate" open={!stories.length}>
          <summary><span><strong>Generate a story</strong><small>Generation requires an enabled Ollama provider and a model already installed locally.</small></span></summary>
          <form onSubmit={(event) => void generate(event)} className="story-generate-form">
            <label>Working title<input name="title" required maxLength={200} placeholder="A title for this draft" /></label>
            <label className="story-field-wide">Story idea<textarea name="story_idea" required maxLength={12000} rows={3} placeholder="Describe the premise you want to develop" /></label>
            <label>Genre<input name="genre" defaultValue="drama" required maxLength={80} /></label>
            <label>Language<input name="language" defaultValue="hi" required maxLength={40} placeholder="hi or en" /></label>
            <label>Target duration (minutes)<input name="target_duration_minutes" type="number" min={1} max={240} defaultValue={15} required /></label>
            <label>Audience<input name="audience" defaultValue="General audience" required maxLength={200} /></label>
            <label>Tone<input name="tone" defaultValue="Cinematic" required maxLength={200} /></label>
            <label>Creative constraints<textarea name="creative_constraints" rows={2} placeholder="One constraint per line" /></label>
            <label>Character requirements<textarea name="character_requirements" rows={2} placeholder="One requirement per line" /></label>
            <button className="primary-button" disabled={!!busy || !selectedProject || !model || provider?.status !== "available" || !provider.enabled}>{busy === "generate" ? "Generating with local model…" : "Generate structured story"}</button>
          </form>
        </details>
        {story && activeVersion && currentContent ? <section className="panel story-editor">
          <div className="panel-heading"><div><h2>{story.title}</h2><p>Saved version {activeVersion.version_number} · {activeVersion.provider_key} / {activeVersion.provider_model}</p></div><label className="story-version-select">Version<select value={activeVersion.id} onChange={(event) => { setSectionValue(""); void refreshStory(story.id, event.target.value); }}>{versions.map((version) => <option key={version.id} value={version.id}>v{version.version_number} · {new Date(version.created_at).toLocaleString()}</option>)}</select></label></div>
          <div className="story-version-notice">{isCurrentVersion ? "Editing or regenerating a section creates a new version." : "Viewing a historical, read-only version."}</div>
          <form onSubmit={(event) => void saveSection(event)} className="story-section-editor"><label>Section<select value={section} onChange={(event) => setSection(event.target.value as keyof StoryContent)}>{Object.entries(sectionLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label><textarea aria-label={`${sectionLabels[section]} content`} value={displayedValue} onChange={(event) => setSectionValue(event.target.value)} rows={textSections.has(section) ? 9 : 16} readOnly={!isCurrentVersion} spellCheck lang={String(activeVersion.input_data.language ?? "hi")} /><div className="story-editor-actions"><button type="button" className="quiet-button" disabled={!isCurrentVersion || !!busy || !model || provider?.status !== "available" || !provider.enabled} onClick={() => void regenerate()}>{busy === "regenerate" ? "Regenerating…" : "Regenerate this section"}</button><button className="primary-button" disabled={!isCurrentVersion || !!busy}>{busy === "edit" ? "Saving…" : "Save as new version"}</button></div></form>
          <div className="story-approval-row"><div><strong>Human review</strong><span>{selectedApproval ? `${selectedApproval.decision.replaceAll("_", " ")} · ${selectedApproval.artifact_version}` : "No review requested for this version"}</span></div>{!selectedApproval && isCurrentVersion && <button className="quiet-button" disabled={!!busy} onClick={() => void requestApproval()}>Request approval</button>}{selectedApproval?.decision === "pending" && <div className="story-editor-actions"><button className="quiet-button" disabled={!!busy} onClick={() => void decide("revision_requested")}>Request revision</button><button className="danger-button" disabled={!!busy} onClick={() => void decide("rejected")}>Reject</button><button className="primary-button" disabled={!!busy} onClick={() => void decide("approved")}>Approve this version</button></div>}{selectedApproval?.decision === "approved" && <div className="story-editor-actions"><button className="quiet-button" disabled={!!busy} onClick={() => void exportStory("markdown")}>Export Markdown</button><button className="quiet-button" disabled={!!busy} onClick={() => void exportStory("html")}>Export HTML</button></div>}</div>
        </section> : <section className="panel story-empty"><strong>Choose or create a story</strong><span>Generated concepts, plot, characters, dialogue, narration, and scene breakdowns appear here.</span></section>}
      </div>
    </section>
  </div>;
}
