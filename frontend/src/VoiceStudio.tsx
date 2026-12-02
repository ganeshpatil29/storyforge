import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import type { ApiEnvelope, AudioGenerateRequest, AudioGenerationResult, AudioTake, CharacterRecord, Project, ProviderStatus, VoiceProfile } from "../../shared/contracts/api";
import "./voice-studio.css";

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";
type Character = CharacterRecord;

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, init);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.error?.message ?? `Request failed (${response.status})`);
  return (body as ApiEnvelope<T>).data;
}

export default function VoiceStudio({ projects, selectedProject, onSelectProject }: { projects: Project[]; selectedProject: string; onSelectProject: (id: string) => void }) {
  const [profiles, setProfiles] = useState<VoiceProfile[]>([]);
  const [characters, setCharacters] = useState<Character[]>([]);
  const [takes, setTakes] = useState<AudioTake[]>([]);
  const [provider, setProvider] = useState<(ProviderStatus & { message: string }) | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [lineId, setLineId] = useState("");
  const [text, setText] = useState("नमस्ते। आज की कहानी में आपका स्वागत है।");
  const [category, setCategory] = useState("pronunciation");
  const [kind, setKind] = useState("pronunciation");
  const [profileId, setProfileId] = useState("");
  const [characterId, setCharacterId] = useState("");
  const [lastTake, setLastTake] = useState<AudioTake | null>(null);

  const selectedName = useMemo(() => projects.find((project) => project.id === selectedProject)?.name ?? "", [projects, selectedProject]);
  const load = useCallback(async () => {
    setError("");
    if (!selectedProject) { setProfiles([]); setCharacters([]); setTakes([]); return; }
    try {
      const [profileRows, characterRows, takeRows, providerRow] = await Promise.all([
        api<VoiceProfile[]>(`/api/v1/projects/${selectedProject}/voice-profiles`),
        api<Character[]>(`/api/v1/projects/${selectedProject}/characters`),
        api<AudioTake[]>(`/api/v1/projects/${selectedProject}/audio/takes`),
        api<ProviderStatus & { message: string }>("/api/v1/providers/piper/check", { method: "POST" }),
      ]);
      setProfiles(profileRows); setCharacters(characterRows); setTakes(takeRows); setProvider(providerRow);
      if (!profileId && profileRows[0]) setProfileId(profileRows[0].id);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load voice studio data."); }
  }, [selectedProject]);

  useEffect(() => { void load(); }, [load]);

  async function createProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    try {
      const profile = await api<VoiceProfile>(`/api/v1/projects/${selectedProject}/voice-profiles`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: form.get("name"), language: "hi-IN", model_path: form.get("model_path"), config_path: form.get("config_path"), license_label: form.get("license_label"), model_card_path: form.get("model_card_path") || null, license_reviewed: form.get("license_reviewed") === "on" }) });
      setProfiles((items) => [...items, profile]); setProfileId(profile.id); formElement.reset(); setNotice("Voice profile saved. StoryForge did not download or copy the model.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save voice profile."); }
    finally { setBusy(false); }
  }

  async function assignVoice(character: Character, selected: string) {
    if (!selected) return;
    setBusy(true); setError("");
    try {
      const updated = await api<Character>(`/api/v1/characters/${character.id}/voice-assignment`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ voice_profile_id: selected }) });
      setCharacters((items) => items.map((item) => item.id === character.id ? updated : item));
      setNotice(`Voice assigned to ${character.name}; a new character profile version was recorded.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not assign voice."); }
    finally { setBusy(false); }
  }

  async function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setNotice(""); setLastTake(null);
    try {
      const request: AudioGenerateRequest = { text, title: category.replaceAll("_", " ") + " sample", kind: kind as AudioGenerateRequest["kind"], test_category: category as AudioGenerateRequest["test_category"], voice_profile_id: profileId, character_id: kind === "dialogue" ? characterId : null, line_id: lineId || null, create_subtitles: true };
      const result = await api<AudioGenerationResult>(`/api/v1/projects/${selectedProject}/audio/generate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(request) });
      if (!result.take) throw new Error(result.error_message ?? `Audio job ended as ${result.job_status}.`);
      setLastTake(result.take); setLineId(result.take.line_id); setTakes((items) => [result.take!, ...items]); setNotice(`Audio generated and saved as version ${result.take.version_number}. It is awaiting human review.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Audio generation failed."); }
    finally { setBusy(false); }
  }

  if (!selectedProject) return <div className="page-content voice-page"><section className="page-heading"><div><p className="eyebrow">LOCAL AUDIO WORKFLOW</p><h1>Voice Studio</h1><p className="heading-sub">Select a project to configure voices and create audio previews.</p></div></section><section className="panel voice-empty"><label>Project<select value={selectedProject} onChange={(event) => onSelectProject(event.target.value)}><option value="">Choose project</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label></section></div>;

  return <div className="page-content voice-page">
    <section className="page-heading"><div><p className="eyebrow">LOCAL AUDIO WORKFLOW</p><h1>Voice Studio</h1><p className="heading-sub">Hindi voice profiles, pronunciation tests, narration, dialogue, timings, and versioned audio for {selectedName}.</p></div><button className="quiet-button" onClick={() => void load()} disabled={busy}>Refresh</button></section>
    {error && <div className="manager-alert" role="alert">{error}</div>}{notice && <div className="voice-notice" role="status">{notice}</div>}
    <section className="voice-provider panel"><div><span className={`health-dot ${provider?.status === "available" && provider.enabled ? "good" : "bad"}`} /><div><strong>{provider?.enabled && provider.status === "available" ? "Piper ready" : "Piper unavailable or disabled"}</strong><p>{provider?.message ?? "Provider status has not been checked."}</p></div></div><button className="quiet-button" disabled={busy} onClick={() => void load()}>Check provider</button></section>
    <section className="voice-layout">
      <article className="panel voice-panel"><div className="panel-heading"><div><h2>Local Hindi voice profiles</h2><p>Register files already on this computer. No model downloads are performed.</p></div><span className="voice-count">{profiles.length} saved</span></div>
        {profiles.length > 0 ? <div className="voice-profile-list">{profiles.map((profile) => <div className="voice-profile" key={profile.id}><label><input type="radio" name="selected-voice" checked={profileId === profile.id} onChange={() => setProfileId(profile.id)} /><span><strong>{profile.name}</strong><small>{profile.language} · {profile.available ? "model files found" : "model files missing"}</small></span></label><span className={profile.license_reviewed ? "license-ok" : "license-pending"}>{profile.license_reviewed ? "License reviewed" : "Review license"}</span><small>{profile.license_label}</small></div>)}</div> : <p className="voice-empty-copy">No Hindi model profiles yet. Add a local Piper ONNX model and its matching JSON file below.</p>}
        <form className="voice-profile-form" onSubmit={(event) => void createProfile(event)}><h3>Add an installed voice</h3><label>Profile name<input name="name" required maxLength={160} placeholder="Hindi narrator – warm" /></label><label>ONNX model path<input name="model_path" required placeholder="C:\StoryForgeData\models\piper\hi_IN-pratham-medium.onnx" /></label><label>Matching model JSON path<input name="config_path" required placeholder="C:\StoryForgeData\models\piper\hi_IN-pratham-medium.onnx.json" /></label><label>Voice license from MODEL_CARD<input name="license_label" required maxLength={200} placeholder="e.g. CC BY-NC-SA 4.0" /></label><label>Local MODEL_CARD path (optional)<input name="model_card_path" placeholder="C:\StoryForgeData\models\piper\MODEL_CARD" /></label><label className="voice-check"><input name="license_reviewed" type="checkbox" /> I reviewed this voice model’s license and use restrictions</label><button className="primary-button" disabled={busy}>{busy ? "Saving…" : "Save voice profile"}</button></form>
      </article>
      <article className="panel voice-panel"><div className="panel-heading"><div><h2>Character voice assignment</h2><p>Assignments create a new immutable character profile version.</p></div></div>{characters.length ? <div className="character-voices">{characters.map((character) => <label key={character.id}><span>{character.name}<small>Profile v{character.current_version}</small></span><select disabled={!profiles.length || busy} value={character.version.profile.voice_assignment || ""} onChange={(event) => void assignVoice(character, event.target.value)}><option value="">Choose a voice</option>{profiles.map((profile) => <option key={profile.id} value={profile.id}>{profile.name}</option>)}</select></label>)}</div> : <p className="voice-empty-copy">Create characters in the Characters workspace to assign voices.</p>}</article>
    </section>
    <section className="panel voice-panel voice-test"><div className="panel-heading"><div><h2>Hindi voice test and generation</h2><p>Listen and judge pronunciation, distinction, timing, and audio quality yourself; StoryForge does not score quality automatically.</p></div></div>
      {!profiles.length ? <p className="voice-empty-copy">Add an installed Hindi voice profile before generating real audio.</p> : <form onSubmit={(event) => void generate(event)}><div className="voice-form-grid"><label>Test focus<select value={category} onChange={(event) => setCategory(event.target.value)}><option value="pronunciation">Hindi pronunciation</option><option value="voice_differentiation">Character voice differentiation</option><option value="dialogue_timing">Dialogue timing</option><option value="audio_quality">Audio quality</option></select></label><label>Audio type<select value={kind} onChange={(event) => setKind(event.target.value)}><option value="pronunciation">Pronunciation sample</option><option value="narration">Narration</option><option value="dialogue">Character dialogue</option></select></label><label>Voice profile<select required value={profileId} onChange={(event) => setProfileId(event.target.value)}>{profiles.map((profile) => <option key={profile.id} value={profile.id}>{profile.name}{profile.license_reviewed ? "" : " — license not reviewed"}</option>)}</select></label>{kind === "dialogue" && <label>Character<select required value={characterId} onChange={(event) => setCharacterId(event.target.value)}><option value="">Select character</option>{characters.map((character) => <option key={character.id} value={character.id}>{character.name}</option>)}</select></label>}</div><label>Hindi text<textarea value={text} onChange={(event) => setText(event.target.value)} maxLength={5000} rows={4} required /></label><div className="voice-generation-actions"><span>{lineId ? "Regenerating the selected audio line creates a new version." : "A new audio line will be created."}</span><button className="primary-button" disabled={busy || !provider?.enabled || provider.status !== "available"}>{busy ? "Generating locally…" : lineId ? "Regenerate audio version" : "Generate audio preview"}</button></div></form>}
      {lastTake && <AudioTakeCard take={lastTake} profile={profiles.find((profile) => profile.id === lastTake.voice_profile_id)?.name ?? "Voice"} />}
    </section>
    <section className="panel voice-panel"><div className="panel-heading"><div><h2>Audio history</h2><p>Generated WAV files and subtitles stay in project storage with exact version approvals.</p></div><span className="voice-count">{takes.length} takes</span></div>{takes.length ? <div className="voice-history">{takes.map((take) => <AudioTakeCard key={take.id} take={take} profile={profiles.find((profile) => profile.id === take.voice_profile_id)?.name ?? "Voice"} onRegenerate={() => setLineId(take.line_id)} />)}</div> : <p className="voice-empty-copy">No generated audio has been recorded for this project.</p>}</section>
  </div>;
}

function AudioTakeCard({ take, profile, onRegenerate }: { take: AudioTake; profile: string; onRegenerate?: () => void }) {
  return <article className="audio-take"><div className="audio-take-head"><div><strong>{take.title} · v{take.version_number}</strong><small>{profile} · {take.kind} · {(take.duration_ms / 1000).toFixed(2)}s · {take.sample_rate} Hz</small></div>{onRegenerate && <button className="quiet-button" onClick={onRegenerate}>Use for regeneration</button>}</div><audio controls preload="none" src={`${apiBase}${take.audio_url}`}>Audio preview is not supported by this browser.</audio><p className="audio-transcript">{take.source_text}</p><small>Timing: {take.timings.accuracy}; {take.timings.segments.length} estimated subtitle segment(s) · {take.voice_license}</small><div className="audio-links"><a href={`${apiBase}${take.audio_url}`} download>Download WAV</a>{take.subtitle_url && <a href={`${apiBase}${take.subtitle_url}`} download>Download SRT subtitles</a>}</div></article>;
}
