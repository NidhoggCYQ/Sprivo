export interface VideoSummary {
  id: string;
  title: string;
  purpose: string;
  source_type: string;
  duration_sec: number;
  shot_count: number;
  avg_shot_sec: number;
  cut_count_first_5s: number;
  speech_rate_cps: number;
  silence_ratio: number;
  views: number | null;
  likes: number | null;
  completion_rate: number | null;
  retention_5s: number | null;
  status: string;
  is_demo: boolean;
  tags: string[];
  has_report: boolean;
  latest_hook_score: number | null;
  created_at: string;
}

export interface VideoShot {
  id: string;
  shot_index: number;
  start_sec: number;
  end_sec: number;
  duration_sec: number;
  keyframe_url: string | null;
  framing: string;
  visual_summary: string;
  on_screen_text: string;
  visual_hook_present: boolean;
  motion_score: number;
}

export interface TranscriptSegment {
  id: string;
  seg_index: number;
  start_sec: number;
  end_sec: number;
  text: string;
  speech_rate_cps: number;
  is_silence_gap: boolean;
  energy_db: number | null;
}

export interface RetentionPoint {
  id: string;
  time_sec: number;
  retention_pct: number;
  slope_delta: number;
  is_drop_hotspot: boolean;
  metric_name: string;
}

export interface VideoComment {
  id: string;
  content: string;
  likes: number;
  intent_tag: string;
  sentiment: string;
}

export interface TimelineMarker {
  time_sec: number;
  end_sec?: number;
  severity: 'critical' | 'warning' | 'good' | string;
  tag: string;
  title: string;
  detail: string;
  citation?: string;
}

export interface DropAttribution {
  time_sec: number;
  drop_pct: number;
  observation: string;
  hypothesis: string;
  fix: string;
  citation?: string;
}

export interface ActionItem {
  priority: string;
  operation: string;
  time_range: string;
  before: string;
  after: string;
  expected_impact: string;
}

export interface TeardownReport {
  id: string;
  video_id: string;
  route_mode: string;
  summary: string;
  hook_score: number;
  pacing_score: number;
  structure_score: number;
  timeline_markers: TimelineMarker[];
  hook_diagnosis: {
    first_3s_verdict?: string;
    cut_count_first_5s?: number;
    visual_hook_found?: boolean;
    rewrite_hooks?: string[];
  };
  drop_attributions: DropAttribution[];
  action_items: ActionItem[];
  referenced_pattern_ids: string[];
  critic_passed: boolean;
  critic_notes: string;
  critic_rounds: number;
  trace_id: string | null;
  created_at: string;
}

export interface VideoTimeline {
  video: VideoSummary;
  video_stream_url: string | null;
  shooting_constraints: Record<string, string>;
  shots: VideoShot[];
  transcripts: TranscriptSegment[];
  retentions: RetentionPoint[];
  comments: VideoComment[];
  latest_report: TeardownReport | null;
}

export interface ViralPattern {
  id: string;
  source_video_id: string | null;
  title: string;
  category: string;
  hook_type: string;
  duration_sec: number;
  pacing_style: string;
  hook_formula: string;
  structure_blocks: Array<{ phase: string; sec: number; goal: string; technique: string }>;
  visual_tactics: string;
  comment_insights: string;
  tags: string[];
  source_url: string | null;
  is_demo: boolean;
  score: number | null;
  match_channel: string | null;
  created_at: string;
}

export interface StoryboardCard {
  id: string;
  card_index: number;
  segment_role: string;
  duration_sec: number;
  framing: string;
  visual_script: string;
  spoken_copy: string;
  on_screen_text: string;
  broll_note: string;
  reference_citation: string;
  revision_count: number;
}

export interface Storyboard {
  id: string;
  title: string;
  topic: string;
  source_video_id: string | null;
  reference_pattern_ids: string[];
  target_duration_sec: number;
  shooting_constraints: Record<string, string>;
  status: string;
  trace_id: string | null;
  cards: StoryboardCard[];
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  citations: Array<{ label: string; time_sec: number }>;
  trace_id: string | null;
  created_at: string;
}

export interface ModelPreset {
  id: string;
  name: string;
  provider_type: string;
  role: string;
  base_url: string;
  model_id: string;
  supports_vision: boolean;
  supports_video: boolean;
  input_price_per_1m: number;
  output_price_per_1m: number;
  hint: string;
}

export interface ModelProfile {
  id: string;
  name: string;
  provider_type: string;
  role: string;
  base_url: string;
  model_id: string;
  supports_vision: boolean;
  supports_video: boolean;
  is_active: boolean;
  has_api_key: boolean;
  masked_key: string | null;
  input_price_per_1m: number;
  output_price_per_1m: number;
  created_at: string;
}

export interface RoutingStatus {
  mode: 'native_video' | 'dual_relay' | 'text_rhythm' | 'demo' | string;
  notes: string[];
  slots: Record<string, string | null>;
}

export interface AgentTraceStep {
  node: string;
  label: string;
  duration_ms: number;
  model?: string;
  input_tokens?: number;
  output_tokens?: number;
  cost_cny?: number;
  summary?: string;
}

export interface AgentTrace {
  id: string;
  workflow_name: string;
  target_id: string | null;
  status: string;
  route_mode: string;
  total_duration_ms: number;
  total_input_tokens: number;
  total_output_tokens: number;
  estimated_cost_cny: number;
  critic_retries: number;
  steps: AgentTraceStep[];
  error_message: string | null;
  created_at: string;
}

export interface AgentBridgeConfig {
  api_base: string;
  web_base: string;
  skill_md_url: string;
  mcp_endpoint: string;
  mcp_http_config: Record<string, unknown>;
  mcp_stdio_config: Record<string, unknown>;
  quick_prompt: string;
  douyin_cli: {
    installed: boolean;
    executable: string | null;
    version?: string;
    message: string;
    install_hint?: string;
  };
}

export interface SkillItem {
  id: string;
  name: string;
  description: string;
  content: string;
  rubric: string;
}
