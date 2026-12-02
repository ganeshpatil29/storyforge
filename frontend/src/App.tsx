import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import type { ApiEnvelope, Job, Project, SystemStatus } from "../../shared/contracts/api";
import ProjectManager from "./ProjectManager";
import ProviderManager from "./ProviderManager";
import StoryStudio from "./StoryStudio";
import CharacterLocationStudio from "./CharacterLocationStudio";
import StoryboardManager from "./StoryboardManager";
import VoiceStudio from "./VoiceStudio";
import AnimationManager from "./AnimationManager";
import VideoEditor from "./VideoEditor";
import "./video-editor.css";
import "./storyboard.css";
import "./storyboard-preview.css";
import "./providers.css";
import "./story-studio.css";
import "./creative-studio.css";
import "./voice-studio.css";

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";
const sections = ["Dashboard", "Projects", "Episodes", "Providers", "Story Studio", "Characters", "Locations", "Storyboard", "Voice Studio", "Animation", "Video Editor", "Settings"];

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${apiBase}${path}`);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.error?.message ?? `Request failed (${response.status})`);
  return body as T;
}

function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null) return "Unavailable";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let amount = bytes;
  let unit = 0;
  while (amount >= 1024 && unit < units.length - 1) { amount /= 1024; unit += 1; }
  return `${amount.toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`;
}

function Icon({ name }: { name: string }) {
  const paths: Record<string, string> = {
    Dashboard: "M3 3h7v7H3zM14 3h7v4h-7zM14 10h7v11h-7zM3 13h7v8H3z",
    Projects: "M3 6h8l2 2h8v11H3zM3 6V4h7l2 2",
    Episodes: "M5 3h14v18H5zM8 7h8M8 11h8M8 15h5",
    Providers: "M12 3v4m0 10v4M3 12h4m10 0h4M5.6 5.6l2.8 2.8m7.2 7.2 2.8 2.8m0-12.8-2.8 2.8m-7.2 7.2-2.8 2.8M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
    "Story Studio": "M12 3v18M3 12h18M5.6 5.6l12.8 12.8m0-12.8L5.6 18.4",
    Characters: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
    Locations: "M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0zM12 10a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
    Storyboard: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
    "Voice Studio": "M12 3v18M8 7v10m8-10v10M4 10v4m16-4v4",
    Animation: "M4 6h16M4 12h16M4 18h16M8 3v6m8 0v6m-8 0v6",
    "Video Editor": "M4 5h16v14H4zM9 5v14m6-14v14M2 9h2m16 0h2M2 15h2m16 0h2",
    Settings: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-1.8 3.1-.2-.1a1.7 1.7 0 0 0-1.9.3l-.1.1h-3.6l-.1-.2a1.7 1.7 0 0 0-1.5-1 1.7 1.7 0 0 0-1.4 1l-.1.2H5.5l-.1-.1a1.7 1.7 0 0 0-1.9-.3l-.2.1-1.8-3.1.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.4-1v-3.6l.2-.1a1.7 1.7 0 0 0 1-1.5 1.7 1.7 0 0 0-1-1.4l-.2-.1V5.5l.1-.1a1.7 1.7 0 0 0 .3-1.9l-.1-.2 3.1-1.8.1.1a1.7 1.7 0 0 0 1.9.3 1.7 1.7 0 0 0 1-1.4h3.6l.1.2a1.7 1.7 0 0 0 1.5 1 1.7 1.7 0 0 0 1.4-1l.1-.2h3.6l.1.1a1.7 1.7 0 0 0 1.9.3l.2-.1 1.8 3.1-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.4 1v3.6l-.2.1a1.7 1.7 0 0 0-1 1.5 1.7 1.7 0 0 0 1 1.4l.2.1v3.6l-.1.1z",
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" className="nav-icon"><path d={paths[name] ?? paths.Dashboard} /></svg>;
}

function StateMessage({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return <div className="state-message"><span className="state-glyph" aria-hidden="true">◌</span><strong>{title}</strong><p>{children}</p>{action}</div>;
}

export default function App() {
  const [activeSection, setActiveSection] = useState("Dashboard");
  const [projects, setProjects] = useState<Project[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [selectedProject, setSelectedProject] = useState("");
  const [projectMenuOpen, setProjectMenuOpen] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [createBusy, setCreateBusy] = useState(false);
  const [createError, setCreateError] = useState("");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    const results = await Promise.allSettled([
      getJson<ApiEnvelope<SystemStatus>>("/api/v1/system/status"),
      getJson<ApiEnvelope<Project[]>>("/api/v1/projects"),
      getJson<ApiEnvelope<Job[]>>("/api/v1/jobs"),
    ]);
    const nextErrors: Record<string, string> = {};
    if (results[0].status === "fulfilled") setSystem(results[0].value.data); else nextErrors.system = results[0].reason instanceof Error ? results[0].reason.message : "Could not load system status.";
    if (results[1].status === "fulfilled") setProjects(results[1].value.data); else nextErrors.projects = results[1].reason instanceof Error ? results[1].reason.message : "Could not load projects.";
    if (results[2].status === "fulfilled") setJobs(results[2].value.data); else nextErrors.jobs = results[2].reason instanceof Error ? results[2].reason.message : "Could not load jobs.";
    setErrors(nextErrors);
    setLoading(false);
  }, []);

  useEffect(() => { void loadDashboard(); }, [loadDashboard]);

  const selectedProjectName = useMemo(() => projects.find((project) => project.id === selectedProject)?.name ?? "All projects", [projects, selectedProject]);
  const runningJobs = jobs.filter((job) => ["running", "queued"].includes(job.status)).length;
  const usedBytes = system?.database_bytes ?? null;
  const freeBytes = system?.storage_free_bytes ?? null;
  const usedPercent = usedBytes != null && system?.storage_total_bytes ? Math.max(1, Math.min(100, (usedBytes / system.storage_total_bytes) * 100)) : null;

  async function createProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const name = String(form.get("name") ?? "").trim();
    if (!name) return;
    setCreateBusy(true); setCreateError("");
    try {
      const response = await fetch(`${apiBase}/api/v1/projects`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, description: String(form.get("description") ?? "").trim() || null }) });
      const body = await response.json();
      if (!response.ok) throw new Error(body?.error?.message ?? `Could not create project (${response.status})`);
      setCreateOpen(false);
      await loadDashboard();
      setSelectedProject(body.data.id);
      setActiveSection("Projects");
    } catch (reason) { setCreateError(reason instanceof Error ? reason.message : "Could not create project."); }
    finally { setCreateBusy(false); }
  }

  function navigate(section: string) { setActiveSection(section); setMobileNavOpen(false); }

  return (
    <div className="app-frame">
      <aside className={`sidebar ${mobileNavOpen ? "sidebar-open" : ""}`} aria-label="Main navigation">
        <div className="brand-row"><div className="brand-mark">SF</div><div className="brand-copy"><strong>StoryForge</strong><span>AI production</span></div><button className="mobile-close" aria-label="Close navigation" onClick={() => setMobileNavOpen(false)}>×</button></div>
        <div className="workspace-label">WORKSPACE</div>
        <nav className="nav-list">{sections.map((section) => <button key={section} className={`nav-item ${activeSection === section ? "nav-active" : ""}`} aria-current={activeSection === section ? "page" : undefined} onClick={() => navigate(section)}><Icon name={section} /><span>{section}</span>{section === "Dashboard" && <span className="nav-dot" />}</button>)}</nav>
        <div className="sidebar-bottom"><div className="local-badge"><span className="local-pulse" />LOCAL WORKSPACE</div><div className="sidebar-foot">Your projects stay on this device.</div></div>
      </aside>
      {mobileNavOpen && <button className="nav-scrim" aria-label="Close navigation overlay" onClick={() => setMobileNavOpen(false)} />}
      <main className="main-area">
        <header className="app-header"><button className="mobile-menu" aria-label="Open navigation" onClick={() => setMobileNavOpen(true)}>☰</button><div className="breadcrumb">Workspace <span>/</span> <strong>{activeSection}</strong></div><div className="header-actions"><div className="project-select-wrap"><button className="project-select" aria-haspopup="listbox" aria-expanded={projectMenuOpen} onClick={() => setProjectMenuOpen(!projectMenuOpen)}><span className="select-icon">▦</span>{selectedProjectName}<span className="chevron">⌄</span></button>{projectMenuOpen && <div className="project-menu" role="listbox" aria-label="Select project"><button role="option" aria-selected={!selectedProject} onClick={() => { setSelectedProject(""); setProjectMenuOpen(false); }}>All projects</button>{projects.map((project) => <button key={project.id} role="option" aria-selected={selectedProject === project.id} onClick={() => { setSelectedProject(project.id); setProjectMenuOpen(false); }}>{project.name}</button>)}{projects.length === 0 && <span className="menu-empty">No projects yet</span>}</div>}</div><button className="avatar" aria-label="Local user settings" onClick={() => navigate("Settings")}>G</button></div></header>

        {activeSection === "Projects" || activeSection === "Episodes" ? <ProjectManager section={activeSection} initialProjectId={selectedProject} onSelectProject={setSelectedProject} /> : activeSection === "Providers" ? <ProviderManager /> : activeSection === "Story Studio" ? <StoryStudio projects={projects} selectedProject={selectedProject} onSelectProject={setSelectedProject} /> : activeSection === "Characters" || activeSection === "Locations" ? <CharacterLocationStudio mode={activeSection === "Characters" ? "character" : "location"} projects={projects} selectedProject={selectedProject} onSelectProject={setSelectedProject} /> : activeSection === "Storyboard" ? <StoryboardManager projects={projects} selectedProject={selectedProject} onSelectProject={setSelectedProject} /> : activeSection === "Voice Studio" ? <VoiceStudio projects={projects} selectedProject={selectedProject} onSelectProject={setSelectedProject} /> : activeSection === "Animation" ? <AnimationManager projects={projects} selectedProject={selectedProject} onSelectProject={setSelectedProject} /> : activeSection === "Video Editor" ? <VideoEditor projects={projects} selectedProject={selectedProject} /> : activeSection === "Dashboard" ? <div className="page-content">
          <section className="page-heading"><div><p className="eyebrow">{activeSection === "Dashboard" ? "YOUR PRODUCTION OVERVIEW" : "PROJECT LIBRARY"}</p><h1>{activeSection === "Dashboard" ? "Good to see you." : "Your projects"}</h1><p className="heading-sub">{activeSection === "Dashboard" ? "Keep an eye on your stories as they move through production." : "Manage your story projects from one place."}</p></div><button className="primary-button" onClick={() => { setCreateError(""); setCreateOpen(true); }}><span>＋</span> New project</button></section>
          <section className="metric-grid" aria-label="Production summary">
            <article className="metric-card"><div className="metric-head"><span>Projects</span><span className="metric-icon purple">▦</span></div><strong>{loading ? "—" : errors.projects ? "!" : projects.length}</strong><small>{errors.projects ? "Unable to load" : "Saved locally"}</small></article>
            <article className="metric-card"><div className="metric-head"><span>Active jobs</span><span className="metric-icon amber">◷</span></div><strong>{loading ? "—" : errors.jobs ? "!" : runningJobs}</strong><small>{errors.jobs ? "Unable to load" : "Queued or running"}</small></article>
            <article className="metric-card"><div className="metric-head"><span>System</span><span className={`health-dot ${system?.status === "ok" ? "good" : "bad"}`} /></div><strong className="metric-word">{loading ? "Checking" : errors.system ? "Offline" : "Ready"}</strong><small>{system ? `SQLite ${system.sqlite_version}` : errors.system ? "API unavailable" : "Local API"}</small></article>
          </section>

          <section className="detail-grid">
            <article className="panel system-panel"><div className="panel-heading"><div><h2>System status</h2><p>Your local production services</p></div><button className="icon-button" aria-label="Refresh dashboard" title="Refresh dashboard" onClick={() => void loadDashboard()}>↻</button></div>
              {loading && !system && !errors.system ? <LoadingLine /> : errors.system ? <InlineError message={errors.system} retry={() => void loadDashboard()} /> : <div className="service-list"><ServiceRow label="StoryForge API" status={system?.status === "ok" ? "Connected" : "Unavailable"} good={system?.status === "ok"} /><ServiceRow label="SQLite database" status={system?.database === "ok" ? "Connected" : "Unavailable"} good={system?.database === "ok"} /><div className="db-location"><span>Database location</span><code title={system?.database_path}>{system?.database_path ?? "Not reported"}</code></div></div>}
            </article>
            <article className="panel storage-panel"><div className="panel-heading"><div><h2>Storage</h2><p>Available space on the data drive</p></div><span className="storage-glyph">▤</span></div>
              {loading && !system && !errors.system ? <LoadingLine /> : errors.system ? <InlineError message={errors.system} retry={() => void loadDashboard()} /> : <><div className="storage-numbers"><div><strong>{formatBytes(freeBytes)}</strong><span>Available</span></div><div className="storage-used"><strong>{formatBytes(usedBytes)}</strong><span>Database</span></div></div><div className="progress-track" role="progressbar" aria-label="Database share of data drive capacity" aria-valuemin={0} aria-valuemax={100} aria-valuenow={usedPercent == null ? 0 : Math.round(usedPercent)}><div className="progress-fill" style={{ width: `${usedPercent ?? 0}%` }} /></div><div className="storage-caption"><span>Data drive</span><span>{formatBytes(system?.storage_total_bytes)} total</span></div></>}
            </article>
          </section>

          <section className="lower-grid">
            <article className="panel list-panel"><div className="panel-heading"><div><h2>Recent projects</h2><p>{projects.length ? `${projects.length} project${projects.length === 1 ? "" : "s"} in your workspace` : "Your saved story worlds"}</p></div><button className="text-button" onClick={() => navigate("Projects")}>View all <span>→</span></button></div>
              {loading && projects.length === 0 && !errors.projects ? <LoadingList /> : errors.projects ? <InlineError message={errors.projects} retry={() => void loadDashboard()} /> : projects.length === 0 ? <StateMessage title="No projects yet" action={<button className="quiet-button" onClick={() => setCreateOpen(true)}>Create your first project</button>}>Start with a story idea. Your projects will be saved on this device.</StateMessage> : <div className="project-list">{projects.filter((project) => !selectedProject || project.id === selectedProject).slice(0, 4).map((project) => <button className="project-row" key={project.id} onClick={() => { setSelectedProject(project.id); navigate("Episodes"); }}><span className="project-avatar">{project.name.slice(0, 1).toUpperCase()}</span><span className="project-info"><strong>{project.name}</strong><small>{project.description || "No description added"}</small></span><span className={`status-pill ${project.status === "active" ? "status-active" : ""}`}>{project.status}</span><span className="row-arrow">›</span></button>)}</div>}
            </article>
            <article className="panel list-panel jobs-panel"><div className="panel-heading"><div><h2>Recent jobs</h2><p>Production activity across projects</p></div><span className="live-label"><i /> LIVE</span></div>
              {loading && jobs.length === 0 && !errors.jobs ? <LoadingList /> : errors.jobs ? <InlineError message={errors.jobs} retry={() => void loadDashboard()} /> : jobs.length === 0 ? <StateMessage title="Nothing in production" >When a production job is created, its status and progress will appear here.</StateMessage> : <div className="job-list">{jobs.slice(0, 5).map((job) => <JobRow key={job.id} job={job} project={projects.find((item) => item.id === job.project_id)?.name} />)}</div>}
            </article>
          </section>
          <section className="panel production-panel"><div className="panel-heading"><div><h2>Production progress</h2><p>Progress is reported by real backend jobs</p></div><span className="progress-count">{jobs.length} recorded</span></div>{errors.jobs ? <InlineError message={errors.jobs} retry={() => void loadDashboard()} /> : jobs.length === 0 ? <div className="production-empty"><span className="production-line"><i /><i /><i /><i /><i /></span><p>No production stages are running yet. Job progress will show here as work is queued.</p></div> : <div className="production-jobs">{jobs.slice(0, 4).map((job) => <JobRow key={job.id} job={job} project={projects.find((item) => item.id === job.project_id)?.name} expanded />)}</div>}</section>
          <footer className="page-footer"><span>StoryForge AI</span><span>Local-first production workspace</span><button onClick={() => void loadDashboard()}>Refresh data</button></footer>
        </div> : <div className="page-content"><section className="page-heading"><div><p className="eyebrow">WORKSPACE</p><h1>{activeSection}</h1><p className="heading-sub">This section is ready for the next production feature.</p></div></section><section className="panel feature-placeholder"><StateMessage title={`${activeSection} is not connected yet`}>This workspace has no backend workflow yet. No sample content is shown as if it were real.</StateMessage></section></div>}
      </main>

      {createOpen && <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !createBusy) setCreateOpen(false); }}><section className="dialog" role="dialog" aria-modal="true" aria-labelledby="create-title"><button className="dialog-close" aria-label="Close dialog" disabled={createBusy} onClick={() => setCreateOpen(false)}>×</button><p className="eyebrow">NEW WORKSPACE</p><h2 id="create-title">Create a project</h2><p className="dialog-copy">Give your story world a name. You can add episodes and production details later.</p><form onSubmit={(event) => void createProject(event)}><label htmlFor="project-name">Project name</label><input id="project-name" name="name" autoFocus maxLength={160} required placeholder="e.g. The Banyan Tree" /><label htmlFor="project-description">Description <span>Optional</span></label><textarea id="project-description" name="description" rows={3} placeholder="A short note about your story" />{createError && <p className="form-error" role="alert">{createError}</p>}<div className="dialog-actions"><button type="button" className="quiet-button" disabled={createBusy} onClick={() => setCreateOpen(false)}>Cancel</button><button className="primary-button" disabled={createBusy}>{createBusy ? "Creating…" : "Create project"}</button></div></form></section></div>}
    </div>
  );
}

function ServiceRow({ label, status, good }: { label: string; status: string; good: boolean }) { return <div className="service-row"><span className={`service-indicator ${good ? "good" : "bad"}`} /><span>{label}</span><strong className={good ? "good-text" : "bad-text"}>{status}</strong></div>; }
function LoadingLine() { return <div className="loading-lines" aria-label="Loading system status"><i /><i /><i /></div>; }
function LoadingList() { return <div className="loading-list" aria-label="Loading data"><i /><i /><i /></div>; }
function InlineError({ message, retry }: { message: string; retry: () => void }) { return <div className="inline-error" role="alert"><span>!</span><div><strong>Couldn’t load this information</strong><p>{message}</p><button onClick={retry}>Try again</button></div></div>; }
function JobRow({ job, project, expanded = false }: { job: Job; project?: string; expanded?: boolean }) { return <div className={`job-row ${expanded ? "job-expanded" : ""}`}><span className={`job-symbol ${job.status === "completed" ? "job-done" : ""}`}>{job.status === "completed" ? "✓" : "◷"}</span><div className="job-main"><div className="job-title"><strong>{job.kind.replaceAll("_", " ")}</strong><span className={`status-pill status-${job.status}`}>{job.status}</span></div><small>{project ?? "Project unavailable"}</small>{expanded && <div className="job-progress"><div className="progress-track" role="progressbar" aria-label={`${job.kind} progress`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progress}><div className="progress-fill" style={{ width: `${Math.max(0, Math.min(100, job.progress))}%` }} /></div><span>{job.progress}%</span></div>}</div><span className="job-percent">{job.progress}%</span></div>; }
