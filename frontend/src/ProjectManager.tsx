import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import type { ApiEnvelope, Episode, Project } from "../../shared/contracts/api";

const API = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";
type Props = { initialProjectId: string; onSelectProject: (id: string) => void; section: "Projects" | "Episodes" };
type ConfirmAction = { title: string; message: string; confirmLabel: string; action: () => Promise<void> } | null;

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.error?.message ?? `Request failed (${response.status})`);
  return body as T;
}

export default function ProjectManager({ initialProjectId, onSelectProject, section }: Props) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [episodes, setEpisodes] = useState<Episode[]>([]);
  const [selectedId, setSelectedId] = useState(initialProjectId);
  const [detailOpen, setDetailOpen] = useState(section === "Episodes" && Boolean(initialProjectId));
  const [tab, setTab] = useState<"episodes" | "settings">("episodes");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [projectDialog, setProjectDialog] = useState<"create" | "edit" | null>(null);
  const [episodeDialog, setEpisodeDialog] = useState<Episode | "create" | null>(null);
  const [confirmAction, setConfirmAction] = useState<ConfirmAction>(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async (preferredId = selectedId) => {
    setLoading(true); setError("");
    try {
      const projectResponse = await api<ApiEnvelope<Project[]>>(`/api/v1/projects?status=all${query ? `&search=${encodeURIComponent(query)}` : ""}`);
      const visible = filter === "all" ? projectResponse.data : projectResponse.data.filter((item) => item.status === filter);
      setProjects(visible);
      const stillExists = visible.some((item) => item.id === preferredId);
      const nextId = stillExists ? preferredId : section === "Episodes" ? "" : "";
      setSelectedId(nextId); onSelectProject(nextId);
      if (nextId) {
        const [detail, episodeList] = await Promise.all([
          api<ApiEnvelope<Project>>(`/api/v1/projects/${nextId}`),
          api<ApiEnvelope<Episode[]>>(`/api/v1/projects/${nextId}/episodes`),
        ]);
        setProject(detail.data); setEpisodes(episodeList.data);
      } else { setProject(null); setEpisodes([]); }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load projects.");
    } finally { setLoading(false); }
  }, [filter, onSelectProject, query, section, selectedId]);

  useEffect(() => { void refresh(initialProjectId); // initial load and filter/search refresh
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter, query, initialProjectId]);

  const visibleProjects = useMemo(() => projects, [projects]);

  async function submitProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError("");
    const form = new FormData(event.currentTarget);
    const body = {
      name: String(form.get("name") ?? "").trim(),
      description: String(form.get("description") ?? "").trim() || null,
      language: String(form.get("language") ?? "hi"),
      genre: String(form.get("genre") ?? "drama").trim(),
      target_duration_minutes: Number(form.get("target_duration_minutes")),
      creative_guidelines: String(form.get("creative_guidelines") ?? "").trim(),
    };
    try {
      const result = projectDialog === "edit" && project
        ? await api<ApiEnvelope<Project>>(`/api/v1/projects/${project.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
        : await api<ApiEnvelope<Project>>("/api/v1/projects", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      setProjectDialog(null); setNotice(projectDialog === "edit" ? "Project settings saved." : "Project created.");
      setDetailOpen(true);
      await refresh(result.data.id);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save project."); }
    finally { setBusy(false); }
  }

  async function submitEpisode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!project) return; setBusy(true); setError("");
    const form = new FormData(event.currentTarget);
    const duration = String(form.get("target_duration_minutes") ?? "");
    const body = { number: Number(form.get("number")), title: String(form.get("title") ?? "").trim(), synopsis: String(form.get("synopsis") ?? "").trim() || null, target_duration_minutes: duration ? Number(duration) : null };
    try {
      const url = `/api/v1/projects/${project.id}/episodes`;
      if (episodeDialog && episodeDialog !== "create") {
        await api(`/api/v1/projects/${project.id}/episodes/${episodeDialog.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...body, status: form.get("status") }) });
      } else {
        await api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      }
      setEpisodeDialog(null); setNotice(episodeDialog === "create" ? "Episode created." : "Episode updated."); await refresh(project.id);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save episode."); }
    finally { setBusy(false); }
  }

  async function runConfirm() {
    if (!confirmAction) return; setBusy(true); setError("");
    try { await confirmAction.action(); setConfirmAction(null); await refresh(""); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Action failed."); }
    finally { setBusy(false); }
  }

  function selectProject(id: string) { setSelectedId(id); setProject(projects.find((item) => item.id === id) ?? null); onSelectProject(id); setDetailOpen(true); setTab("episodes"); void refresh(id); }
  const editingEpisode = episodeDialog && episodeDialog !== "create" ? episodeDialog : null;

  return <div className="page-content manager-page">
    <section className="page-heading"><div><p className="eyebrow">STORY WORKSPACES</p><h1>{section === "Episodes" && project ? project.name : "Projects"}</h1><p className="heading-sub">{section === "Episodes" && project ? `${project.language.toUpperCase()} · ${project.genre} · ${project.target_duration_minutes} min target` : "Organize story worlds and plan each episode."}</p></div><button className="primary-button" onClick={() => { setProjectDialog("create"); setError(""); }}>＋ New project</button></section>
    {error && <div className="manager-alert" role="alert"><span>{error}</span><button onClick={() => setError("")}>Dismiss</button></div>}
    {notice && <div className="manager-notice" role="status">{notice}<button onClick={() => setNotice("")}>×</button></div>}
    {(section === "Projects" && !detailOpen) || !project ? <section className="panel manager-list-panel"><div className="manager-toolbar"><label className="search-field"><span aria-hidden="true">⌕</span><input aria-label="Search projects" placeholder="Search projects" value={query} onChange={(event) => setQuery(event.target.value)} /></label><label className="filter-select"><span className="visually-hidden">Filter projects</span><select value={filter} onChange={(event) => setFilter(event.target.value)}><option value="all">All projects</option><option value="active">Active</option><option value="archived">Archived</option></select></label></div>
      {loading ? <div className="manager-empty">Loading projects…</div> : error && !visibleProjects.length ? <div className="manager-empty">Project list could not be loaded.</div> : visibleProjects.length === 0 ? <div className="manager-empty"><span className="empty-art">▧</span><strong>{query ? "No matching projects" : "No projects here yet"}</strong><p>{query ? "Try a different search term." : "Create a project to start organizing your stories."}</p><button className="quiet-button" onClick={() => setProjectDialog("create")}>Create project</button></div> : <div className="manager-project-grid">{visibleProjects.map((item) => <article className="manager-project-card" key={item.id}><button className="manager-project-open" onClick={() => selectProject(item.id)}><span className="project-avatar large">{item.name.slice(0, 1).toUpperCase()}</span><span className={`status-pill status-${item.status}`}>{item.status}</span><h2>{item.name}</h2><p>{item.description || "No description added yet."}</p><div className="manager-project-meta"><span>{item.language.toUpperCase()}</span><span>{item.genre}</span><span>{item.target_duration_minutes} min</span></div></button><div className="manager-card-actions">{item.status === "archived" ? <button onClick={() => void api(`/api/v1/projects/${item.id}/restore`, { method: "POST" }).then(() => refresh()).catch((reason) => setError(reason.message))}>Restore</button> : <button onClick={() => selectProject(item.id)}>Manage episodes <span>→</span></button>}<button aria-label={`Edit ${item.name}`} onClick={() => { selectProject(item.id); setProjectDialog("edit"); }}>Edit</button></div></article>)}</div>}
    </section> : <>
      <div className="manager-detail-top"><button className="back-button" onClick={() => { setSelectedId(""); onSelectProject(""); setDetailOpen(false); }}>← All projects</button><div className="manager-detail-actions"><button className="quiet-button" onClick={() => setProjectDialog("edit")}>Project settings</button>{project.status === "active" ? <button className="quiet-button" onClick={() => setConfirmAction({ title: "Archive project?", message: `“${project.name}” will be hidden from active projects. Its episodes and job history will be kept.`, confirmLabel: "Archive project", action: async () => { await api(`/api/v1/projects/${project.id}/archive`, { method: "POST" }); } })}>Archive</button> : <button className="quiet-button" onClick={() => void api(`/api/v1/projects/${project.id}/restore`, { method: "POST" }).then(() => refresh(project.id)).catch((reason) => setError(reason.message))}>Restore</button>}<button className="danger-button" onClick={() => setConfirmAction({ title: "Delete project permanently?", message: `“${project.name}”, its episodes, and approvals will be deleted. Job history will be retained without its project link. This cannot be undone.`, confirmLabel: "Delete project", action: async () => { await api(`/api/v1/projects/${project.id}`, { method: "DELETE" }); } })}>Delete</button></div></div>
      <section className="panel manager-project-summary"><div className="summary-monogram">{project.name.slice(0, 1).toUpperCase()}</div><div className="summary-copy"><div className="summary-title"><h2>{project.name}</h2><span className={`status-pill status-${project.status}`}>{project.status}</span></div><p>{project.description || "Add a project description in Project settings."}</p><div className="manager-project-meta"><span>{project.language.toUpperCase()}</span><span>{project.genre}</span><span>{project.target_duration_minutes} min target</span></div></div></section>
      <div className="manager-tabs" role="tablist" aria-label="Project sections"><button role="tab" aria-selected={tab === "episodes"} className={tab === "episodes" ? "selected" : ""} onClick={() => setTab("episodes")}>Episodes <span>{episodes.length}</span></button><button role="tab" aria-selected={tab === "settings"} className={tab === "settings" ? "selected" : ""} onClick={() => setTab("settings")}>Creative settings</button></div>
      {tab === "settings" ? <section className="panel project-settings"><div className="panel-heading"><div><h2>Creative guidelines</h2><p>Defaults used to guide this story world.</p></div><button className="quiet-button" onClick={() => setProjectDialog("edit")}>Edit settings</button></div><div className="settings-grid"><Setting label="Language" value={project.language.toUpperCase()} /><Setting label="Genre" value={project.genre} /><Setting label="Target episode length" value={`${project.target_duration_minutes} minutes`} /></div><div className="guideline-box">{project.creative_guidelines || "No creative guidelines saved yet."}</div></section> : <section className="panel episode-panel"><div className="panel-heading"><div><h2>Episodes</h2><p>{episodes.length} planned episode{episodes.length === 1 ? "" : "s"}</p></div><button className="primary-button" disabled={project.status === "archived"} title={project.status === "archived" ? "Restore this project to add episodes" : "Create episode"} onClick={() => setEpisodeDialog("create")}>＋ New episode</button></div>
        {loading ? <div className="manager-empty">Loading episodes…</div> : episodes.length === 0 ? <div className="manager-empty"><span className="empty-art">▤</span><strong>No episodes yet</strong><p>Create the first episode for this project. Episode status and production progress will appear here.</p><button className="quiet-button" disabled={project.status === "archived"} onClick={() => setEpisodeDialog("create")}>Create episode</button></div> : <div className="episode-table-wrap"><table className="episode-table"><thead><tr><th>EPISODE</th><th>STATUS</th><th>TARGET</th><th>PRODUCTION PROGRESS</th><th><span className="visually-hidden">Actions</span></th></tr></thead><tbody>{episodes.map((episode) => <tr key={episode.id}><td><div className="episode-title"><span className="episode-number">{String(episode.number).padStart(2, "0")}</span><div><strong>{episode.title}</strong><small>{episode.synopsis || "No synopsis"}</small></div></div></td><td><span className={`status-pill status-${episode.status}`}>{episode.status.replaceAll("_", " ")}</span></td><td>{episode.target_duration_minutes ?? project.target_duration_minutes} min</td><td><div className="episode-progress"><div className="progress-track" role="progressbar" aria-label={`${episode.title} production progress`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={episode.progress}><div className="progress-fill" style={{ width: `${episode.progress}%` }} /></div><span>{episode.progress}%</span></div></td><td><button className="row-action" aria-label={`Edit ${episode.title}`} title="Edit episode" onClick={() => setEpisodeDialog(episode)}>Edit</button></td></tr>)}</tbody></table></div>}
      </section>}
    </>}

    {projectDialog && <div className="modal-backdrop" role="presentation"><section className="dialog manager-dialog" role="dialog" aria-modal="true" aria-labelledby="manager-project-title"><button className="dialog-close" aria-label="Close dialog" onClick={() => setProjectDialog(null)}>×</button><p className="eyebrow">{projectDialog === "edit" ? "PROJECT SETTINGS" : "NEW STORY WORLD"}</p><h2 id="manager-project-title">{projectDialog === "edit" ? "Edit project" : "Create a project"}</h2><form onSubmit={(event) => void submitProject(event)}><label htmlFor="pm-name">Project name</label><input id="pm-name" name="name" required maxLength={160} defaultValue={projectDialog === "edit" ? project?.name : ""} /><label htmlFor="pm-description">Description</label><textarea id="pm-description" name="description" rows={2} maxLength={10000} defaultValue={projectDialog === "edit" ? project?.description ?? "" : ""} /><div className="settings-grid form-grid"><div><label htmlFor="pm-language">Language</label><input id="pm-language" name="language" required maxLength={20} defaultValue={projectDialog === "edit" ? project?.language : "hi"} /></div><div><label htmlFor="pm-genre">Genre</label><input id="pm-genre" name="genre" required maxLength={80} defaultValue={projectDialog === "edit" ? project?.genre : "drama"} /></div></div><label htmlFor="pm-duration">Target episode duration (minutes)</label><input id="pm-duration" name="target_duration_minutes" type="number" min={1} max={240} required defaultValue={projectDialog === "edit" ? project?.target_duration_minutes : 15} /><label htmlFor="pm-guidelines">Creative guidelines</label><textarea id="pm-guidelines" name="creative_guidelines" rows={4} maxLength={10000} placeholder="Tone, themes, continuity rules…" defaultValue={projectDialog === "edit" ? project?.creative_guidelines : ""} />{error && <p className="form-error" role="alert">{error}</p>}<div className="dialog-actions"><button type="button" className="quiet-button" onClick={() => setProjectDialog(null)}>Cancel</button><button className="primary-button" disabled={busy}>{busy ? "Saving…" : projectDialog === "edit" ? "Save changes" : "Create project"}</button></div></form></section></div>}
    {episodeDialog && <div className="modal-backdrop" role="presentation"><section className="dialog manager-dialog" role="dialog" aria-modal="true" aria-labelledby="episode-title"><button className="dialog-close" aria-label="Close dialog" onClick={() => setEpisodeDialog(null)}>×</button><p className="eyebrow">EPISODE PLANNING</p><h2 id="episode-title">{editingEpisode ? "Edit episode" : "Create an episode"}</h2><form onSubmit={(event) => void submitEpisode(event)}><label htmlFor="ep-number">Episode number</label><input id="ep-number" name="number" type="number" min={1} max={9999} required defaultValue={editingEpisode?.number ?? (Math.max(0, ...episodes.map((item) => item.number)) + 1)} /><label htmlFor="ep-name">Title</label><input id="ep-name" name="title" required maxLength={200} defaultValue={editingEpisode?.title ?? ""} /><label htmlFor="ep-synopsis">Synopsis</label><textarea id="ep-synopsis" name="synopsis" rows={3} maxLength={10000} defaultValue={editingEpisode?.synopsis ?? ""} /><label htmlFor="ep-duration">Target duration (minutes) <span>Optional override</span></label><input id="ep-duration" name="target_duration_minutes" type="number" min={1} max={240} defaultValue={editingEpisode?.target_duration_minutes ?? ""} />{editingEpisode && <><label htmlFor="ep-status">Status</label><select id="ep-status" name="status" defaultValue={editingEpisode.status}>{["draft", "planned", "in_production", "review", "completed", "on_hold"].map((status) => <option key={status} value={status}>{status.replaceAll("_", " ")}</option>)}</select></>}{error && <p className="form-error" role="alert">{error}</p>}<div className="dialog-actions"><button type="button" className="quiet-button" onClick={() => setEpisodeDialog(null)}>Cancel</button><button className="primary-button" disabled={busy}>{busy ? "Saving…" : editingEpisode ? "Save changes" : "Create episode"}</button></div></form></section></div>}
    {confirmAction && <div className="modal-backdrop" role="presentation"><section className="dialog confirm-dialog" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title" aria-describedby="confirm-copy"><div className="confirm-icon">!</div><h2 id="confirm-title">{confirmAction.title}</h2><p id="confirm-copy">{confirmAction.message}</p>{error && <p role="alert" className="form-error">{error}</p>}<div className="dialog-actions"><button className="quiet-button" disabled={busy} onClick={() => setConfirmAction(null)}>Cancel</button><button className="danger-button" disabled={busy} onClick={() => void runConfirm()}>{busy ? "Working…" : confirmAction.confirmLabel}</button></div></section></div>}
  </div>;
}

function Setting({ label, value }: { label: string; value: string }) { return <div className="setting-item"><span>{label}</span><strong>{value}</strong></div>; }
