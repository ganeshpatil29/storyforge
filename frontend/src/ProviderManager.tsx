import { useCallback, useEffect, useState, type FormEvent } from "react";

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

interface Provider {
  key: string; name: string; category: string; description: string; enabled: boolean;
  status: "available" | "unavailable"; version: string | null; last_seen_version: string | null;
  last_checked_at: string | null; capabilities: string[]; message: string;
  base_url: string | null; executable_path: string | null; timeout_seconds: number;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, init);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.error?.message ?? `Request failed (${response.status})`);
  return body.data as T;
}

export default function ProviderManager() {
  const [providers, setProviders] = useState<Provider[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const load = useCallback(async () => {
    setLoading(true); setError("");
    try { setProviders(await request<Provider[]>("/api/v1/providers")); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load provider status."); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function check(key: string) {
    setBusy(key); setError("");
    try { const updated = await request<Provider>(`/api/v1/providers/${key}/check`, { method: "POST" }); setProviders((items) => items.map((item) => item.key === key ? updated : item)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Provider check failed."); }
    finally { setBusy(""); }
  }

  async function save(event: FormEvent<HTMLFormElement>, provider: Provider) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(provider.key); setError("");
    try {
      const updated = await request<Provider>(`/api/v1/providers/${provider.key}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: form.get("enabled") === "on", base_url: String(form.get("base_url") ?? "").trim() || null, executable_path: String(form.get("executable_path") ?? "").trim() || null, timeout_seconds: Number(form.get("timeout_seconds") ?? 3) }) });
      setProviders((items) => items.map((item) => item.key === provider.key ? updated : item));
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save provider settings."); }
    finally { setBusy(""); }
  }

  return <div className="page-content provider-page">
    <section className="page-heading"><div><p className="eyebrow">LOCAL INTEGRATIONS</p><h1>AI providers</h1><p className="heading-sub">Check local tools and configure which providers StoryForge may use.</p></div><button className="quiet-button provider-refresh" onClick={() => void load()} disabled={loading || !!busy}>↻ Refresh status</button></section>
    {error && <div className="manager-alert" role="alert"><span>{error}</span></div>}
    <section className="provider-notice"><strong>Providers stay optional</strong><span>StoryForge remains usable while they are offline. Checks never generate content or download models. Blender is discovered from install locations. Piper runs locally; add an already installed Hindi voice model in Voice Studio and review its license before generating audio.</span></section>
    {loading ? <section className="panel provider-empty">Checking local providers…</section> : providers.length === 0 ? <section className="panel provider-empty">No provider status was returned by the API.</section> : <section className="provider-grid">{providers.map((provider) => <article className="panel provider-card" key={provider.key}>
      <div className="provider-card-head"><div><p className="eyebrow">{provider.category.replaceAll("_", " ")}</p><h2>{provider.name}</h2></div><span className={`status-pill ${provider.status === "available" ? "status-active" : "status-unavailable"}`}>{provider.status}</span></div>
      <p className="provider-description">{provider.description}</p>
      <div className="provider-message" role="status">{provider.message}</div>
      <dl className="provider-details"><div><dt>Version</dt><dd>{provider.version ?? (provider.last_seen_version ? `Last seen ${provider.last_seen_version}` : "Not detected")}</dd></div><div><dt>Capabilities</dt><dd>{provider.capabilities.length ? provider.capabilities.join(", ") : "None confirmed"}</dd></div><div><dt>Last checked</dt><dd>{provider.last_checked_at ? new Date(provider.last_checked_at).toLocaleString() : "Not checked"}</dd></div></dl>
      <form className="provider-settings" onSubmit={(event) => void save(event, provider)}>
        {provider.key === "ollama" || provider.key === "comfyui" ? <label>Local API address<input name="base_url" defaultValue={provider.base_url ?? ""} autoComplete="url" /></label> : null}
        {provider.key === "blender" || provider.key === "piper" ? <label>{provider.key === "blender" ? "Blender executable path (optional)" : "Piper executable path (optional)"}<input name="executable_path" defaultValue={provider.executable_path ?? ""} placeholder="Detected automatically when blank" autoComplete="off" /></label> : null}
        <label className="provider-timeout">Timeout (seconds)<input name="timeout_seconds" type="number" min="1" max="20" defaultValue={provider.timeout_seconds} /></label>
        <label className="provider-enabled"><input type="checkbox" name="enabled" defaultChecked={provider.enabled} /> Enable for provider aware jobs</label>
        <div className="provider-actions"><button type="button" className="quiet-button" disabled={!!busy} onClick={() => void check(provider.key)}>{busy === provider.key ? "Checking…" : "Check connection"}</button><button type="submit" className="primary-button" disabled={!!busy}>{busy === provider.key ? "Saving…" : "Save settings"}</button></div>
      </form>
    </article>)}</section>}
  </div>;
}
