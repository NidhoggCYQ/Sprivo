import type {
  AgentBridgeConfig,
  AgentTrace,
  ChatMessage,
  ModelPreset,
  ModelProfile,
  RoutingStatus,
  SkillItem,
  Storyboard,
  VideoSummary,
  VideoTimeline,
  ViralPattern,
} from '../types/api';

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const text = await res.text();
    let msg = text;
    try {
      const parsed = JSON.parse(text);
      msg = parsed.detail || parsed.message || text;
    } catch {
      // ignore
    }
    throw new Error(msg || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export function formatTimecode(sec: number): string {
  const safe = Math.max(0, sec);
  const m = Math.floor(safe / 60);
  const s = (safe - m * 60).toFixed(1).padStart(4, '0');
  return `${String(m).padStart(2, '0')}:${s}`;
}

export async function consumeSSE(
  url: string,
  body: unknown,
  onEvent: (eventName: string, data: Record<string, unknown>) => void,
): Promise<void> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok || !res.body) {
    throw new Error(`流式请求失败 (HTTP ${res.status})`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const chunks = buffer.split(/\r?\n\r?\n/);
    buffer = chunks.pop() || '';

    for (const chunk of chunks) {
      let eventName = 'message';
      const dataLines: string[] = [];
      for (const line of chunk.split(/\r?\n/)) {
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (!dataLines.length) continue;
      const joined = dataLines.join('\n');
      try {
        onEvent(eventName, JSON.parse(joined));
      } catch {
        onEvent(eventName, { text: joined });
      }
    }
  }
}

export const api = {
  getRoutingStatus: () => request<RoutingStatus>('/api/models/status'),
  listVideos: () => request<VideoSummary[]>('/api/videos'),
  getTimeline: (videoId: string) => request<VideoTimeline>(`/api/videos/${videoId}/timeline`),
  deleteVideo: (videoId: string) => request<{ deleted: boolean }>(`/api/videos/${videoId}`, { method: 'DELETE' }),
  uploadVideo: async (file: File, title: string, purpose: string, tags: string) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('title', title);
    fd.append('purpose', purpose);
    fd.append('tags', tags);
    return request<VideoTimeline>('/api/videos/upload', { method: 'POST', body: fd });
  },
  updateVideoMetrics: (videoId: string, payload: Record<string, unknown>) =>
    request(`/api/videos/${videoId}/metrics`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  importSrt: async (videoId: string, srtText: string) => {
    const fd = new FormData();
    fd.append('srt_text', srtText);
    return request<{ imported_segments: number }>(`/api/videos/${videoId}/srt`, { method: 'POST', body: fd });
  },
  replaceRetentions: (videoId: string, points: Array<{ time_sec: number; retention_pct: number }>) =>
    request<{ count: number; hotspots: number }>(`/api/videos/${videoId}/retentions`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(points),
    }),
  addComments: (videoId: string, comments: Array<{ content: string; likes: number }>) =>
    request<{ imported: number }>(`/api/videos/${videoId}/comments`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(comments),
    }),
  getChatHistory: (videoId: string) => request<ChatMessage[]>(`/api/chat/history?video_id=${encodeURIComponent(videoId)}`),

  // 爆款积木库 Hybrid RAG
  searchLibrary: (q = '', category = '', hookType = '') => {
    const sp = new URLSearchParams();
    if (q) sp.set('q', q);
    if (category) sp.set('category', category);
    if (hookType) sp.set('hook_type', hookType);
    return request<ViralPattern[]>(`/api/library/search?${sp.toString()}`);
  },
  createPattern: (payload: Record<string, unknown>) =>
    request<{ id: string; title: string }>('/api/library', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  decomposeVideo: (videoId: string) =>
    request<{ id: string; title: string }>(`/api/library/decompose/${videoId}`, { method: 'POST' }),
  deletePattern: (patternId: string) =>
    request<{ deleted: boolean }>(`/api/library/${patternId}`, { method: 'DELETE' }),

  // 分镜画布
  listStoryboards: () => request<Storyboard[]>('/api/storyboards'),
  getStoryboard: (id: string) => request<Storyboard>(`/api/storyboards/${id}`),
  generateStoryboard: (payload: Record<string, unknown>) =>
    request<Storyboard>('/api/storyboards/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateCard: (sbId: string, cardId: string, payload: Record<string, unknown>) =>
    request<Storyboard>(`/api/storyboards/${sbId}/cards/${cardId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  rewriteCard: (sbId: string, cardId: string, instruction: string) =>
    request<Storyboard>(`/api/storyboards/${sbId}/cards/${cardId}/rewrite`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ instruction }),
    }),
  deleteStoryboard: (sbId: string) =>
    request<{ deleted: boolean }>(`/api/storyboards/${sbId}`, { method: 'DELETE' }),

  // 模型、MCP 接入与 Trace 观测
  getModelPresets: () => request<ModelPreset[]>('/api/models/presets'),
  listModels: () => request<ModelProfile[]>('/api/models'),
  createModel: (payload: Record<string, unknown>) =>
    request<ModelProfile>('/api/models', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateModel: (id: string, payload: Record<string, unknown>) =>
    request<ModelProfile>(`/api/models/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteModel: (id: string) => request<{ deleted: boolean }>(`/api/models/${id}`, { method: 'DELETE' }),
  testModel: (id: string) =>
    request<{ ok: boolean; latency_ms: number; message: string }>(`/api/models/${id}/test`, { method: 'POST' }),
  getAgentBridgeConfig: () => request<AgentBridgeConfig>('/api/agent-bridge/config'),
  listSkills: () => request<SkillItem[]>('/api/skills'),
  listTraces: () => request<AgentTrace[]>('/api/traces'),
  syncDouyinCli: () => request<{ ok: boolean; items: unknown[]; message: string }>('/api/integrations/douyin-cli/sync', { method: 'POST' }),
};
