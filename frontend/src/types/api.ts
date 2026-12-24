export interface HealthResponse {
  status: string;
  database: {
    ok: boolean;
    engine?: string;
    tables: string[];
  };
  embeddings?: string;
  groq_configured: boolean;
}

export interface RepoSummary {
  id: number;
  owner: string;
  name: string;
  url: string;
  default_branch: string;
  total_files: number;
  total_chunks: number;
  total_commits: number;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface RepoDetail extends RepoSummary {
  file_tree: string;
  readme_content: string;
  config_summary: string;
}

export interface HeatmapCell {
  weekday: number;
  weekday_label: string;
  hour: number;
  count: number;
}

export interface ContributorStat {
  author_name: string;
  commits: number;
  insertions: number;
  deletions: number;
  late_night_commits: number;
  weekend_commits: number;
  avg_diff_size: number;
  late_night_pct: number;
}

export interface CursedCommit {
  sha: string;
  short_sha: string;
  author_name: string;
  authored_at: string;
  weekday: number;
  hour: number;
  message: string;
  files_changed: number;
  insertions: number;
  deletions: number;
  curse_score: number;
  reasons: string[];
}

export interface FileHotspot {
  file_path: string;
  touch_count: number;
  insertions: number;
  deletions: number;
  total_churn: number;
}

export interface RepoStatsSummary {
  total_commits: number;
  unique_contributors: number;
  total_insertions: number;
  total_deletions: number;
  late_night_commits: number;
  weekend_commits: number;
  avg_diff_size: number;
}

export interface RepoStatsResponse {
  repo_id: number;
  owner: string;
  name: string;
  url: string;
  default_branch: string;
  anonymised: boolean;
  summary: RepoStatsSummary;
  heatmap: HeatmapCell[];
  contributors: ContributorStat[];
  cursed_commits: CursedCommit[];
  file_hotspots: FileHotspot[];
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ChatThreadMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolCalls?: ToolCallEvent[];
  citations?: Citation[];
  error?: string;
  streaming?: boolean;
}

export interface Citation {
  file_path: string;
  symbol: string;
  start_line: number;
  end_line: number;
  url: string;
}

export interface ToolCallEvent {
  step: number;
  tool: string;
  arguments: Record<string, unknown>;
  status: "running" | "completed";
}

export type RoastIntensity = "Mild" | "Medium" | "Brutal";

export interface RoastSessionState {
  intensity: RoastIntensity;
  anonymise: boolean;
  content: string;
  toolCalls: ToolCallEvent[];
  error: string | null;
  streaming: boolean;
}

export interface StreamHandlers {
  onToolCall?: (event: ToolCallEvent) => void;
  onToken?: (token: string) => void;
  onCitations?: (citations: Citation[]) => void;
  onDone?: () => void;
  onError?: (message: string, needsApiKey?: boolean) => void;
}

export interface RoomSummary {
  id: string;
  repo_id: number;
  created_at: string;
}

export interface RoomMessage {
  id: number;
  room_id: string;
  role: "user" | "assistant";
  author_name: string;
  content: string;
  citations: Citation[];
  created_at: string;
}

export interface RoomDetail extends RoomSummary {
  repo_owner: string;
  repo_name: string;
  repo_url: string;
  default_branch: string;
  messages: RoomMessage[];
}

export type RoomWsInboundEvent =
  | {
      type: "presence";
      event: "joined" | "left";
      author_name: string;
      participants: string[];
    }
  | {
      type: "message";
      message: RoomMessage;
    }
  | {
      type: "ai_start";
      stream_id: string;
      triggered_by: string;
    }
  | ({
      type: "ai_tool_call";
      stream_id: string;
    } & ToolCallEvent)
  | {
      type: "ai_token";
      stream_id: string;
      content: string;
    }
  | {
      type: "ai_done";
      stream_id: string;
      message: RoomMessage;
    }
  | {
      type: "ai_error";
      stream_id: string;
      message: string;
      needs_api_key?: boolean;
    };
