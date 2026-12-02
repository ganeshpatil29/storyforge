export interface HealthResponse {
  data: {
    status: "ok";
    service: string;
    api_version: string;
    database: string;
  };
  request_id?: string | null;
}

export interface ApiEnvelope<T> {
  data: T;
  request_id?: string | null;
}

export interface Project {
  id: string;
  name: string;
  description: string | null;
  status: string;
  language: string;
  genre: string;
  target_duration_minutes: number;
  creative_guidelines: string;
}

export interface Episode {
  id: string;
  project_id: string;
  number: number;
  title: string;
  status: string;
  synopsis: string | null;
  target_duration_minutes: number | null;
  progress: number;
}

export interface Job {
  id: string;
  project_id: string | null;
  episode_id: string | null;
  kind: string;
  status: string;
  progress: number;
}

export interface SystemStatus {
  status: string;
  database: string;
  database_path: string;
  database_bytes: number | null;
  sqlite_version: string;
  entities: string[];
  storage_total_bytes: number | null;
  storage_free_bytes: number | null;
}

export interface ProviderStatus {
  key: string;
  name: string;
  category: string;
  enabled: boolean;
  status: "available" | "unavailable";
  version: string | null;
  last_seen_version: string | null;
  models: string[];
  executable_path?: string | null;
}

export interface StoryCharacter { name: string; role: string; description: string; motivation: string }
export interface StoryPlotBeat { act: string; title: string; summary: string }
export interface StoryNarrationBlock { text: string; purpose: string }
export interface StoryDialogueLine { character: string; line: string; stage_direction: string | null }
export interface StoryScene { number: number; heading: string; summary: string; narration_blocks: StoryNarrationBlock[]; dialogue: StoryDialogueLine[] }
export interface StoryContent {
  concept: string;
  logline: string;
  synopsis: string;
  plot_structure: StoryPlotBeat[];
  characters: StoryCharacter[];
  conflict: string;
  twists: string[];
  climax: string;
  ending: string;
  scenes: StoryScene[];
}
export interface StoryVersion {
  id: string;
  story_id: string;
  version_number: number;
  input_data: Record<string, unknown>;
  content: StoryContent;
  provider_key: string;
  provider_model: string;
  created_at: string;
}
export interface Story {
  id: string;
  project_id: string;
  episode_id: string | null;
  title: string;
  current_version: number;
  created_at: string;
  updated_at: string;
  version: StoryVersion;
}

export interface Approval {
  id: string;
  project_id: string;
  episode_id: string | null;
  job_id: string | null;
  asset_version_id: string | null;
  story_version_id?: string | null;
  character_version_id?: string | null;
  location_version_id?: string | null;
  costume_version_id?: string | null;
  storyboard_version_id?: string | null;
  artifact_type: string;
  artifact_version: string;
  decision: "pending" | "approved" | "rejected" | "revision_requested" | "stale";
  feedback: string | null;
}

export interface StoryboardShot {
  id: string; shot_order: number; camera_angle: string; camera_movement: string; shot_size: string;
  character_positions: Array<Record<string, unknown>>; action: string; expression: string; duration_seconds: number;
  storyboard_asset_version_id: string | null;
}
export interface StoryboardScene {
  id: string; scene_order: number; title: string; location_id: string | null; location_name: string; time_of_day: string;
  description: string; character_ids: string[]; duration_seconds: number; dialogue: Array<Record<string, unknown>>;
  narration: unknown[]; sound_requirements: string[]; shots: StoryboardShot[];
}
export interface Storyboard {
  id: string; episode_id: string; project_id: string; current_version: number; source_story_version_id: string | null;
  source_story_version_number: number | null; stale: boolean; scenes: StoryboardScene[]; updated_at: string;
}
export interface StoryboardVersion {
  id: string; storyboard_id: string; version_number: number; source_story_version_id: string | null;
  snapshot: Storyboard; created_at: string;
}

export interface ProfileVersion<T> { id: string; version_number: number; profile: T; created_at: string }
export interface CreativeAssetAssignment {
  id: string; owner_type: string; owner_id: string; owner_version_id: string; asset_id: string; asset_version_id: string;
  asset_type: string; original_filename: string; mime_type: string; current_asset_version: number; assigned_asset_version: number;
  purpose: string; download_url: string;
}
export interface CharacterProfile {
  role: string; description: string; appearance: string; clothing: string; personality: string; age_range: string;
  voice_assignment: string; rig_information: string; continuity_notes: string;
}
export interface CostumeProfile { description: string; clothing: string; appearance: string; color_palette: string; continuity_notes: string }
export interface CharacterCostume {
  id: string; character_id: string; name: string; current_version: number; version: ProfileVersion<CostumeProfile>;
  history: ProfileVersion<CostumeProfile>[]; assets: CreativeAssetAssignment[];
}
export interface CharacterRecord {
  id: string; project_id: string; name: string; current_version: number; version: ProfileVersion<CharacterProfile>;
  history: ProfileVersion<CharacterProfile>[]; costumes: CharacterCostume[]; assets: CreativeAssetAssignment[]; dependencies: CreativeDependency[]; created_at: string; updated_at: string;
}
export interface LocationProfile { description: string; environment_type: string; lighting: string; props: string[]; continuity_notes: string }
export interface LocationRecord {
  id: string; project_id: string; name: string; current_version: number; version: ProfileVersion<LocationProfile>;
  history: ProfileVersion<LocationProfile>[]; assets: CreativeAssetAssignment[]; dependencies: CreativeDependency[]; created_at: string; updated_at: string;
}
export interface CreativeDependency {
  id: string; project_id: string; source_type: string; source_id: string; target_type: string; target_id: string; relation: string; target_name: string; created_at: string;
}

export interface ProjectAsset {
  id: string; project_id: string; asset_type: string; original_filename: string; mime_type: string;
  size_bytes: number; sha256: string; current_version: number; is_approved: boolean;
}
export interface ProjectAssetVersion { id: string; asset_id: string; version_number: number; original_filename: string; mime_type: string; size_bytes: number; sha256: string; created_at: string }

export interface VoiceProfile {
  id: string; project_id: string; name: string; provider_key: "piper"; language: string; model_path: string; config_path: string;
  license_label: string; model_card_path: string | null; license_reviewed: boolean; available: boolean; created_at: string; updated_at: string;
}
export interface AudioTimingSegment { text: string; start_ms: number; end_ms: number; timing_source: "estimated_by_text_length" }
export interface AudioTimings {
  method: "sentence_duration_estimate"; accuracy: "estimated; not phoneme-aligned"; duration_ms: number; segments: AudioTimingSegment[];
}
export interface AudioTake {
  id: string; project_id: string; episode_id: string | null; character_id: string | null; voice_profile_id: string;
  asset_id: string; asset_version_id: string; subtitle_asset_version_id: string | null; job_id: string | null;
  line_id: string; version_number: number; kind: "pronunciation" | "narration" | "dialogue"; test_category: string | null;
  title: string; source_text: string; duration_ms: number; sample_rate: number; timings: AudioTimings; provider_version: string;
  voice_license: string; created_at: string; audio_url: string; subtitle_url: string | null;
}
export interface AudioGenerateRequest {
  text: string; title: string; kind: "pronunciation" | "narration" | "dialogue";
  test_category: "pronunciation" | "voice_differentiation" | "dialogue_timing" | "audio_quality" | null;
  voice_profile_id: string; episode_id?: string | null; character_id?: string | null; line_id?: string | null;
  create_subtitles: boolean; timeout_seconds?: number;
}
export interface AudioGenerationResult { job_id: string; job_status: string; take: AudioTake | null; error_message: string | null }

export interface AnimationScene {
  id: string; project_id: string; episode_id: string | null; title: string; character_asset_version_id: string;
  location_asset_version_id: string; current_version: number;
  config: { action: "idle" | "walk" | "run" | "gesture"; duration_seconds: number; fps: 24 | 30;
    position: [number, number, number]; rotation_degrees: [number, number, number];
    camera_motion: "static" | "dolly_in" | "pan" | "orbit"; expression: "neutral" | "smile" | "sad" | "angry" | "surprised"; width: number; height: number };
  created_at: string; updated_at: string;
}
export interface AnimationSceneVersion { id: string; scene_id: string; version_number: number; snapshot: Record<string, unknown>; created_at: string }
export interface AnimationRenderResult {
  animation_scene_id: string; scene_version: number; blender_version: string; action: string; action_method: string;
  camera_motion: string; camera_keyframes: number; facial_expression_supported: boolean; rig_detected: boolean;
  resolution: [number, number]; blend_asset_id: string; blend_asset_version_id: string;
  preview_start_asset_id: string; preview_start_asset_version_id: string;
  preview_end_asset_id: string; preview_end_asset_version_id: string;
}

export type TimelineTrackType = "video" | "dialogue" | "narration" | "music" | "sound_effects" | "subtitles";
export interface TimelineClip {
  id: string; track_id: string; clip_order: number; title: string; asset_id: string; asset_version_id: string;
  audio_take_id: string | null; source_duration_ms: number; source_in_ms: number; start_ms: number; duration_ms: number;
  end_ms: number; volume: number; media_status: "available" | "missing" | "changed"; media_url: string; mime_type: string;
}
export interface TimelineTrack {
  id: string; timeline_id: string; track_order: number; track_type: TimelineTrackType; name: string;
  volume: number; muted: boolean; clips: TimelineClip[];
}
export interface TimelineProject {
  id: string; project_id: string; episode_id: string | null; name: string; revision: number;
  duration_ms: number; created_at: string; updated_at: string; tracks: TimelineTrack[];
}


export interface VideoExport {
  id: string; project_id: string; timeline_id: string; job_id: string; timeline_revision: number;
  settings: { width: number; height: number; fps: 24 | 30; video_bitrate_kbps: number; quality_crf: number; container: "mp4"; video_codec: "h264"; audio_codec: "aac"; audio_channels: 2; subtitle_format: "srt" };
  status: "queued" | "running" | "completed" | "failed" | "cancelled" | "interrupted";
  progress: number; output_asset_id: string | null; output_asset_version_id: string | null;
  subtitle_asset_id: string | null; subtitle_asset_version_id: string | null;
  metadata_asset_id: string | null; metadata_asset_version_id: string | null;
  metadata: Record<string, unknown> | null; error_message: string | null; created_at: string; updated_at: string;
}
