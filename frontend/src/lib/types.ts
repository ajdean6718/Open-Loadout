// Tones as the server names them. "emerald" is the good tone, drawn in teal.
export type Tone = "emerald" | "amber" | "crimson" | "info" | "plain";

export interface Obs {
  wanted_level: number;
  paused: boolean;
  zone: string;
  region: string;
  street: string;
  zone_known: boolean;
  cash: number | null;
  x: number | null;
  y: number | null;
  heading: number | null;
  position_source: "none" | "zone" | "gps";
  ocr: string;
  gps: "off" | "searching" | "locked";
}

export interface CalloutLine {
  id: number;
  kind: string;
  priority: "priority" | "advisory" | "offer" | "reply";
  text: string;
  zone?: string;
  item_id?: string | null;
  spoken?: boolean;
  wall_time: number;
}

export interface Profile {
  unbanked_cash: number;
  cash_warning_threshold: number;
  wanted_level: number;
  active_vehicle: string;
  id_flags: Record<"face" | "outfit" | "weapon" | "vehicle", boolean>;
  cash_over_threshold: boolean;
}

export interface Stash {
  vehicle_name: string;
  items: string[];
}

export interface Item {
  id: string;
  name: string;
  category: string;
  region: string;
  zone: string;
  x: number | null;
  y: number | null;
  notes: string;
  found: number;
  found_at: string | null;
  source: string;
  verified: number;
  where?: string;
  distance?: number;
}

export interface Clip {
  id: number;
  filename: string;
  thumb: string | null;
  created_at: string;
  duration: number;
  reason: string;
  label: string;
  region: string;
  zone: string;
  transcript: string;
}

export interface LightsStatus {
  scene: string | null;
  label: string;
  enabled: boolean;
  frozen: boolean;
  configured: boolean;
  adapters: { name: string; ok?: boolean; error?: string | null; [k: string]: unknown }[];
  log: { at: number; scene: string; label: string; reason: string; delivered: string[] }[];
}

export interface AgentStatus {
  state: "off" | "no_key" | "no_sdk" | "connecting" | "live" | "reconnecting" | "error";
  mode: "cloud" | "local";
  model: string;
  configured: boolean;
  fallback_used: boolean;
  error: string | null;
  proactive_video: boolean;
  tool_calls: number;
  local_audio: { running: boolean; error: string | null };
}

export interface FeedStatus {
  source: string;
  detail?: string;
  synthetic?: boolean;
  alive: boolean;
  fps?: number;
  width?: number;
  height?: number;
  error?: string | null;
  configured: string;
  fallback_reason: string | null;
}

export interface Toggles {
  mic_muted: boolean;
  proactive: boolean;
  lights_sync: boolean;
  lights_frozen: boolean;
}

export interface AppState {
  version: string;
  obs: Obs;
  comms: { now: CalloutLine | null; held: CalloutLine[]; pinned: CalloutLine[]; snoozed_for: number; proactive: boolean };
  toggles: Toggles;
  engines: { ocr: string; gps: string; map: "none" | "user" | "synthetic" };
  mock: { synthetic: boolean; manual: boolean; scene: Record<string, unknown> | null };
  profile: Profile;
  trunk: Stash[];
  nearby: Item[];
  stats: { found: number; total: number; percent: number; sample_items: number };
  lights: LightsStatus;
  clipper: { available: boolean; running: boolean; buffered_seconds: number; clip_seconds: number; error: string | null };
  agent: AgentStatus;
  feed: FeedStatus;
}

export interface Line {
  id: number;
  role: "handler" | "player";
  text: string;
  final: boolean;
  source: string;
  at: number;
}

export interface Ev {
  id: number;
  at: number;
  kind: string;
  text: string;
  tone: Tone;
  spoken?: boolean;
  item_id?: string | null;
  callout_id?: number; // set when the event is a line the Chair said or showed
  clip_id?: number;
}

export interface RoiBox {
  x: number;
  y: number;
  w: number;
  h: number;
}
