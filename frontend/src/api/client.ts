import type {
  ChatTurn,
  HealthResponse,
  RepoDetail,
  RepoStatsResponse,
  RepoSummary,
  RoastIntensity,
  RoomDetail,
  RoomSummary,
  StreamHandlers,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, "") ?? "";

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const data = (await response.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // Ignore non-JSON error body
    }
    throw new Error(detail);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/api/health");
}

export function listRepos(): Promise<RepoSummary[]> {
  return requestJson<RepoSummary[]>("/api/repos");
}

export function ingestRepo(url: string): Promise<RepoSummary> {
  return requestJson<RepoSummary>("/api/repos", {
    method: "POST",
    body: JSON.stringify({ url }),
  });
}

export function getRepoDetail(repoId: number): Promise<RepoDetail> {
  return requestJson<RepoDetail>(`/api/repos/${repoId}`);
}

export function deleteRepo(repoId: number): Promise<void> {
  return requestJson<void>(`/api/repos/${repoId}`, { method: "DELETE" });
}

export function getRepoStats(repoId: number, anonymise = false): Promise<RepoStatsResponse> {
  const query = anonymise ? "?anonymise=true" : "";
  return requestJson<RepoStatsResponse>(`/api/repos/${repoId}/stats${query}`);
}

function dispatchSseBlock(block: string, handlers: StreamHandlers): void {
  const trimmed = block.trim();
  if (!trimmed) return;

  let eventName = "message";
  const dataLines: string[] = [];

  for (const line of trimmed.split(/\r?\n/)) {
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }

  if (dataLines.length === 0) return;

  let payload: Record<string, unknown>;
  try {
    payload = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
  } catch {
    return;
  }

  switch (eventName) {
    case "tool_call":
      handlers.onToolCall?.(payload as unknown as Parameters<NonNullable<StreamHandlers["onToolCall"]>>[0]);
      break;
    case "token":
      if (typeof payload.content === "string") {
        handlers.onToken?.(payload.content);
      }
      break;
    case "citations":
      if (Array.isArray(payload.citations)) {
        handlers.onCitations?.(
          payload.citations as Parameters<NonNullable<StreamHandlers["onCitations"]>>[0]
        );
      }
      break;
    case "error":
      handlers.onError?.(
        typeof payload.message === "string" ? payload.message : "Streaming error",
        Boolean(payload.needs_api_key)
      );
      break;
    case "done":
      handlers.onDone?.();
      break;
  }
}

async function consumeSsePost(
  path: string,
  body: unknown,
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });

  if (!response.ok) {
    let detail = `Stream request failed (${response.status})`;
    try {
      const data = (await response.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // Ignore parse failure
    }
    throw new Error(detail);
  }

  if (!response.body) {
    throw new Error("Response body was empty");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split(/\r?\n\r?\n/);
    buffer = frames.pop() ?? "";

    for (const frame of frames) {
      dispatchSseBlock(frame, handlers);
    }
  }

  if (buffer.trim()) {
    dispatchSseBlock(buffer, handlers);
  }
}

export function streamChat(
  params: { repoId: number; message: string; history: ChatTurn[]; apiKey?: string },
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  return consumeSsePost(
    "/api/chat",
    {
      repo_id: params.repoId,
      message: params.message,
      history: params.history,
      ...(params.apiKey ? { api_key: params.apiKey } : {}),
    },
    handlers,
    signal
  );
}

export function streamRoast(
  params: {
    repoId: number;
    intensity: RoastIntensity;
    anonymise: boolean;
    apiKey?: string;
  },
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  return consumeSsePost(
    "/api/roast",
    {
      repo_id: params.repoId,
      intensity: params.intensity,
      anonymise: params.anonymise,
      ...(params.apiKey ? { api_key: params.apiKey } : {}),
    },
    handlers,
    signal
  );
}

export function createRoom(repoId: number): Promise<RoomSummary> {
  return requestJson<RoomSummary>("/api/rooms", {
    method: "POST",
    body: JSON.stringify({ repo_id: repoId }),
  });
}

export function listRooms(repoId: number): Promise<RoomSummary[]> {
  return requestJson<RoomSummary[]>(`/api/rooms?repo_id=${repoId}`);
}

export function getRoomDetail(roomId: string): Promise<RoomDetail> {
  return requestJson<RoomDetail>(`/api/rooms/${encodeURIComponent(roomId)}`);
}

export function buildRoomWsUrl(roomId: string, displayName: string): string {
  const encodedRoom = encodeURIComponent(roomId);
  const encodedName = encodeURIComponent(displayName);
  if (API_BASE) {
    const wsBase = API_BASE.replace(/^http/, "ws");
    return `${wsBase}/ws/rooms/${encodedRoom}?name=${encodedName}`;
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/rooms/${encodedRoom}?name=${encodedName}`;
}
