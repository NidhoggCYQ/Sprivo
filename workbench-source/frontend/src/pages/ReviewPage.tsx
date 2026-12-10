import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import {
  Blocks,
  CheckCircle2,
  Clapperboard,
  Database,
  Loader2,
  MessageSquare,
  Play,
  Send,
  ShieldCheck,
  Sparkles,
  Upload,
} from 'lucide-react';
import { MultiTrackTimeline } from '../components/MultiTrackTimeline';
import { QuickDataModal } from '../components/QuickDataModal';
import { StageHeader } from '../components/StageHeader';
import { api, consumeSSE, formatTimecode } from '../lib/api';
import { useAppStore } from '../store/useAppStore';
import type { AgentTraceStep, ChatMessage, TimelineMarker, VideoSummary, VideoTimeline } from '../types/api';

const PLAYBACK_RATES = [0.75, 1, 1.25, 1.5, 2];

export function ReviewPage() {
  const { videoId: routeVideoId } = useParams();
  const navigate = useNavigate();
  const { notify } = useAppStore();

  const videoRef = useRef<HTMLVideoElement>(null);
  const [videos, setVideos] = useState<VideoSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [timeline, setTimeline] = useState<VideoTimeline | null>(null);
  const [currentTime, setCurrentTime] = useState(0);
  const [playbackRate, setPlaybackRate] = useState(1);
  const [activeMarkerIdx, setActiveMarkerIdx] = useState<number | null>(null);

  const [rightTab, setRightTab] = useState<'report' | 'chat' | 'comments'>('report');
  const [runningTeardown, setRunningTeardown] = useState(false);
  const [liveSteps, setLiveSteps] = useState<AgentTraceStep[]>([]);

  const [chatHistory, setChatHistory] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState('');
  const [streamingReply, setStreamingReply] = useState('');
  const [chatBusy, setChatBusy] = useState(false);

  const [modalMode, setModalMode] = useState<'upload' | 'data' | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [droppingBusy, setDroppingBusy] = useState(false);

  const loadVideos = useCallback(
    async (preferId?: string) => {
      try {
        const list = await api.listVideos();
        setVideos(list);
        const target = preferId || routeVideoId || list[0]?.id || '';
        setSelectedId(target);
        if (!target) {
          setTimeline(null);
          setChatHistory([]);
        }
      } finally {
        setLoaded(true);
      }
    },
    [routeVideoId],
  );

  const handleDirectDropFile = async (file: File) => {
    if (!file.type.startsWith('video/') && !/\.(mp4|mov|mkv|webm)$/i.test(file.name)) {
      return notify('请拖入 MP4 / MOV 等常见视频文件', 'error');
    }
    setDroppingBusy(true);
    try {
      const res = await api.uploadVideo(file, file.name.replace(/\.[^.]+$/, ''), 'own', '');
      notify(`导入成功：已切出 ${res.shots.length} 个镜头并完成声学冷场分析`, 'success');
      await loadVideos(res.video.id);
    } catch (e) {
      notify((e as Error).message, 'error');
    } finally {
      setDroppingBusy(false);
    }
  };

  const loadTimeline = useCallback(async (vid: string) => {
    if (!vid) return;
    const [tl, history] = await Promise.all([api.getTimeline(vid), api.getChatHistory(vid)]);
    setTimeline(tl);
    setChatHistory(history);
    setActiveMarkerIdx(null);
  }, []);

  useEffect(() => {
    loadVideos().catch((e) => notify(e.message, 'error'));
  }, [loadVideos, notify]);

  useEffect(() => {
    if (selectedId) {
      loadTimeline(selectedId).catch((e) => notify(e.message, 'error'));
    }
  }, [selectedId, loadTimeline, notify]);

  const seekTo = useCallback((sec: number) => {
    const v = videoRef.current;
    if (v) {
      v.currentTime = Math.max(0, sec);
      v.play().catch(() => {});
    }
    setCurrentTime(sec);
  }, []);

  const handleSelectMarker = (idx: number, marker: TimelineMarker) => {
    setActiveMarkerIdx(idx);
    setRightTab('report');
    seekTo(marker.time_sec);
  };

  const handleRunTeardown = async () => {
    if (!selectedId || runningTeardown) return;
    setRunningTeardown(true);
    setRightTab('report');
    setLiveSteps([]);
    try {
      await consumeSSE(`/api/videos/${selectedId}/teardown/stream`, undefined, (evt, data) => {
        if (evt === 'node_update' && data.step) {
          setLiveSteps((prev) => [...prev, data.step as AgentTraceStep]);
        } else if (evt === 'completed') {
          notify(`LangGraph 拉片完成（耗时 ${data.total_duration_ms}ms）`, 'success');
        } else if (evt === 'error') {
          notify(`拉片失败：${String(data.message || '')}`, 'error');
        }
      });
      await loadTimeline(selectedId);
      await loadVideos(selectedId);
    } catch (e) {
      notify((e as Error).message, 'error');
    } finally {
      setRunningTeardown(false);
    }
  };

  const handleSendChat = async () => {
    const msg = chatInput.trim();
    if (!msg || !selectedId || chatBusy) return;
    setChatInput('');
    setChatBusy(true);
    setStreamingReply('');
    setChatHistory((prev) => [
      ...prev,
      { id: `tmp-${Date.now()}`, role: 'user', content: msg, citations: [], trace_id: null, created_at: new Date().toISOString() },
    ]);

    try {
      await consumeSSE(
        '/api/chat/stream',
        { video_id: selectedId, message: msg, focus_time_sec: Number(currentTime.toFixed(1)) },
        (evt, data) => {
          if (evt === 'delta' && typeof data.text === 'string') {
            setStreamingReply((prev) => prev + data.text);
          }
        },
      );
      setStreamingReply('');
      const refreshed = await api.getChatHistory(selectedId);
      setChatHistory(refreshed);
    } catch (e) {
      notify((e as Error).message, 'error');
    } finally {
      setChatBusy(false);
    }
  };

  const handleCreateStoryboardFromReport = async () => {
    if (!timeline) return;
    try {
      const sb = await api.generateStoryboard({
        title: `改进分镜 · ${timeline.video.title.slice(0, 18)}`,
        topic: timeline.latest_report?.summary || timeline.video.title,
        source_video_id: timeline.video.id,
        reference_pattern_ids: timeline.latest_report?.referenced_pattern_ids || [],
        target_duration_sec: Math.max(20, Math.round(timeline.video.duration_sec || 40)),
        shooting_constraints: timeline.shooting_constraints,
      });
      notify('已根据复盘病灶生成可执行分镜画布', 'success');
      navigate(`/storyboard/${sb.id}`);
    } catch (e) {
      notify((e as Error).message, 'error');
    }
  };

  const handleDecomposeToLibrary = async () => {
    if (!selectedId) return;
    try {
      const r = await api.decomposeVideo(selectedId);
      notify(`已解剖为爆款积木「${r.title}」并同步至 Hybrid RAG`, 'success');
    } catch (e) {
      notify((e as Error).message, 'error');
    }
  };

  const report = timeline?.latest_report || null;
  const activeShot = timeline?.shots.find((s) => currentTime >= s.start_sec && currentTime < s.end_sec) || timeline?.shots[0];

  // 新用户纯净空白首屏（Apple 极简无框聚焦构图，零重复按钮、零 AI 模板套娃盒子）
  if (loaded && videos.length === 0) {
    return (
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          const f = e.dataTransfer.files?.[0];
          if (f) handleDirectDropFile(f);
        }}
        className={`relative flex h-full flex-col overflow-hidden transition-all ${
          dragging ? 'ring-2 ring-inset ring-[var(--accent)]' : ''
        }`}
      >
        <StageHeader
          subtleBorder={false}
          left={<span className="t-secondary text-[13.5px] font-medium">视听拉片台</span>}
        />

        <div className="relative flex flex-1 flex-col items-center justify-center px-8 pb-14 text-center">
          {/* 极柔和中心环境微光 */}
          <div
            className="pointer-events-none absolute top-1/2 left-1/2 h-[340px] w-[560px] -translate-x-1/2 -translate-y-1/2 rounded-full opacity-55 blur-[90px]"
            style={{ background: 'radial-gradient(circle, rgba(39,137,238,0.22) 0%, rgba(32,184,201,0.12) 48%, transparent 75%)' }}
          />

          <div className="relative z-10 flex max-w-[580px] flex-col items-center">
            <div className="apple-glass mb-7 flex h-16 w-16 items-center justify-center rounded-[20px] p-3.5">
              {droppingBusy ? (
                <Loader2 className="t-accent h-8 w-8 animate-spin" />
              ) : (
                <img src="/brand/sprivo-logo.svg" alt="Sprivo" className="h-full w-full" />
              )}
            </div>

            <h1 className="apple-hero-title text-[34px] font-semibold tracking-[-0.035em] leading-[1.2]">
              {droppingBusy ? '正在解析视频镜头与声学特征' : '让每一秒画面，都经得起复盘'}
            </h1>

            <p className="t-secondary mt-3.5 max-w-[460px] text-[15px] leading-[1.75]">
              将本地 MP4 / MOV 拖入窗口任意位置，即刻生成镜头、声学与留存同步时间轴。
            </p>

            {/* 唯一聚焦主操作 */}
            <div className="mt-8 flex items-center gap-3">
              <button
                disabled={droppingBusy}
                onClick={() => setModalMode('upload')}
                className="apple-btn-primary flex items-center gap-2 rounded-full px-7 py-3 text-[14.5px] font-semibold disabled:opacity-50"
              >
                <Upload className="h-4 w-4" />
                {droppingBusy ? '解析中...' : '导入视频'}
              </button>
            </div>

            {/* 极克制文字辅助入口（零盒套盒噪音） */}
            <div className="t-tertiary mt-7 flex flex-wrap items-center justify-center gap-x-4 gap-y-1 text-[13px]">
              <button
                type="button"
                onClick={() => navigate('/hub')}
                className="transition hover:text-[var(--text-primary)]"
              >
                配置国内大模型 Key →
              </button>
              <span className="opacity-35">·</span>
              <button
                type="button"
                onClick={() => navigate('/hub')}
                className="transition hover:text-[var(--text-primary)]"
              >
                接入 Antigravity / Codex MCP →
              </button>
            </div>
          </div>
        </div>

        {modalMode && (
          <QuickDataModal
            mode={modalMode}
            onClose={() => setModalMode(null)}
            onSuccess={(newId) => {
              if (newId) loadVideos(newId);
            }}
          />
        )}
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* 唯一单层一体化顶栏 */}
      <StageHeader
        left={
          <>
            <select
              value={selectedId}
              onChange={(e) => setSelectedId(e.target.value)}
              className="apple-input max-w-[340px] min-w-[180px] truncate rounded-[10px] px-3 py-1.5 text-[13px] font-medium"
            >
              {videos.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.is_demo ? '★ ' : ''}
                  {v.title} ({v.duration_sec.toFixed(0)}s)
                </option>
              ))}
            </select>
            {timeline?.video.is_demo && (
              <span className="badge-indigo shrink-0 rounded-full px-2.5 py-0.5 text-[11px] font-medium">
                演示样例
              </span>
            )}
          </>
        }
        right={
          <>
            <button
              onClick={() => setModalMode('upload')}
              className="apple-btn-glass flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium"
            >
              <Upload className="t-accent h-3.5 w-3.5" />
              上传视频
            </button>
            <button
              onClick={() => setModalMode('data')}
              className="apple-btn-glass flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium"
            >
              <Database className="t-warning h-3.5 w-3.5" />
              导入数据
            </button>
            <button
              onClick={handleDecomposeToLibrary}
              className="apple-btn-glass flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium"
            >
              <Blocks className="t-success h-3.5 w-3.5" />
              拆入爆款库
            </button>
            <button
              disabled={runningTeardown || !selectedId}
              onClick={handleRunTeardown}
              className="apple-btn-primary flex items-center gap-1.5 rounded-full px-4 py-1.5 text-xs font-semibold disabled:opacity-50"
            >
              {runningTeardown ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
              {runningTeardown ? '拉片分析中...' : '一键 AI 拉片'}
            </button>
          </>
        }
      />

      {/* 核心两栏工作区：左 8 列 Final Cut 风格拉片台 | 右 4 列 macOS Inspector */}
      <div className="grid min-h-0 flex-1 grid-cols-12 gap-4 overflow-hidden p-4">
        <div className="col-span-12 flex min-h-0 flex-col gap-4 overflow-y-auto pr-1 lg:col-span-8">
          {/* 影院播放器 + 客观体检卡 */}
          <div className="apple-glass grid grid-cols-12 gap-4 rounded-[20px] p-4">
            <div className="col-span-12 flex flex-col gap-2.5 md:col-span-7">
              <div className="relative aspect-video overflow-hidden rounded-[12px] bg-black shadow-inner">
                {timeline?.video_stream_url ? (
                  <video
                    ref={videoRef}
                    key={timeline.video.id}
                    src={timeline.video_stream_url}
                    poster={timeline.shots[0]?.keyframe_url || undefined}
                    controls
                    onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
                    className="h-full w-full object-contain"
                  />
                ) : (
                  <div className="flex h-full items-center justify-center text-sm text-neutral-500">暂无视频源</div>
                )}
              </div>

              {/* 严格单行倍速与节奏摘要 */}
              <div className="flex items-center justify-between gap-2 text-[11px]">
                <div className="flex shrink-0 items-center gap-1.5">
                  <span className="t-tertiary whitespace-nowrap">倍速</span>
                  <div className="apple-segmented flex items-center gap-0.5 !p-0.5">
                    {PLAYBACK_RATES.map((rate) => (
                      <button
                        key={rate}
                        type="button"
                        data-active={playbackRate === rate}
                        onClick={() => {
                          setPlaybackRate(rate);
                          if (videoRef.current) videoRef.current.playbackRate = rate;
                        }}
                        className="apple-segment-btn tabular-nums px-2 py-0.5 font-mono text-[11px]"
                      >
                        {rate}x
                      </button>
                    ))}
                  </div>
                </div>
                {timeline?.video.avg_shot_sec ? (
                  <span className="t-tertiary tabular-nums truncate whitespace-nowrap font-mono">
                    均镜 {timeline.video.avg_shot_sec}s · 前5s切镜 {timeline.video.cut_count_first_5s}次
                  </span>
                ) : null}
              </div>
            </div>

            {/* 右侧 2x2 苹果大数字指标 + 当前镜头场记 */}
            <div className="col-span-12 flex flex-col justify-between gap-3 md:col-span-5">
              <div className="grid grid-cols-2 gap-2.5">
                <MetricTile
                  label="5 秒留存"
                  value={timeline?.video.retention_5s != null ? `${timeline.video.retention_5s}%` : '—'}
                  tone="accent"
                />
                <MetricTile
                  label="完播率"
                  value={timeline?.video.completion_rate != null ? `${timeline.video.completion_rate}%` : '—'}
                  tone="success"
                />
                <MetricTile label="镜头总数" value={`${timeline?.shots.length ?? 0}`} unit="镜" />
                <MetricTile
                  label="声学冷场"
                  value={`${Math.round((timeline?.video.silence_ratio ?? 0) * 100)}%`}
                  tone={(timeline?.video.silence_ratio ?? 0) > 0.06 ? 'warning' : undefined}
                />
              </div>

              <div className="apple-inset flex flex-1 flex-col justify-between rounded-[12px] p-3.5 text-xs">
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="t-accent tabular-nums truncate font-semibold">
                      镜头 #{activeShot?.shot_index ?? '-'} ·{' '}
                      {activeShot ? `${formatTimecode(activeShot.start_sec)}–${formatTimecode(activeShot.end_sec)}` : '--'}
                    </span>
                    <span className="t-tertiary shrink-0 text-[11px]">{activeShot?.framing || '未知景别'}</span>
                  </div>
                  <p className="t-primary leading-relaxed">
                    {activeShot?.visual_summary || '尚未进行视觉场记转译（配置国产视觉模型或点击「一键 AI 拉片」自动生成）'}
                  </p>
                </div>
                {activeShot?.on_screen_text && (
                  <div className="badge-warning mt-2.5 truncate rounded-[8px] px-2.5 py-1 text-[11px]">
                    花字：{activeShot.on_screen_text}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* 五轨同步时间轴 */}
          {timeline && (
            <MultiTrackTimeline
              durationSec={timeline.video.duration_sec}
              currentTime={currentTime}
              shots={timeline.shots}
              transcripts={timeline.transcripts}
              retentions={timeline.retentions}
              markers={report?.timeline_markers || []}
              activeMarkerIndex={activeMarkerIdx}
              onSeek={seekTo}
              onSelectMarker={handleSelectMarker}
            />
          )}
        </div>

        {/* 右侧 macOS Inspector 检视器面板 */}
        <aside className="apple-glass col-span-12 flex min-h-0 flex-col overflow-hidden rounded-[20px] lg:col-span-4">
          <div className="b-hairline shrink-0 border-b p-3">
            <div className="apple-segmented grid grid-cols-3 gap-1 text-xs font-medium">
              {[
                ['report', '拉片诊断', Sparkles],
                ['chat', 'AI 导演', MessageSquare],
                ['comments', `评论 (${timeline?.comments.length ?? 0})`, Database],
              ].map(([k, label, Icon]) => {
                const Comp = Icon as typeof Sparkles;
                return (
                  <button
                    key={k as string}
                    type="button"
                    data-active={rightTab === k}
                    onClick={() => setRightTab(k as typeof rightTab)}
                    className="apple-segment-btn flex items-center justify-center gap-1.5 py-1.5"
                  >
                    <Comp className="h-3.5 w-3.5 shrink-0" />
                    <span>{label as string}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Tab 1：结构化拉片诊断 */}
          {rightTab === 'report' && (
            <div className="flex-1 space-y-4 overflow-y-auto p-4 text-[13px]">
              {liveSteps.length > 0 && (
                <div className="apple-inset space-y-2 rounded-[12px] p-3.5">
                  <div className="t-accent text-[11px] font-semibold">LangGraph 多步编排轨迹</div>
                  {liveSteps.map((st, idx) => (
                    <div key={idx} className="flex items-start gap-2 text-xs">
                      <CheckCircle2 className="t-success mt-0.5 h-3.5 w-3.5 shrink-0" />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="t-primary font-medium">{st.label}</span>
                          <span className="t-tertiary tabular-nums font-mono text-[10px]">{st.duration_ms}ms</span>
                        </div>
                        <p className="t-secondary mt-0.5 text-[11px] leading-relaxed">{st.summary}</p>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {report ? (
                <>
                  {/* 三维度苹果健康风评分卡 */}
                  <div className="grid grid-cols-3 gap-2.5">
                    <ScoreTile label="黄金3秒" score={report.hook_score} />
                    <ScoreTile label="视听节奏" score={report.pacing_score} />
                    <ScoreTile label="信息结构" score={report.structure_score} />
                  </div>

                  {/* 核心结论卡 */}
                  <div className="apple-inset space-y-3 rounded-[14px] p-4">
                    <div className="flex items-center justify-between gap-2">
                      <span className="t-primary text-[13px] font-semibold">核心体检结论</span>
                      <span className="badge-success flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium">
                        <ShieldCheck className="h-3 w-3" />
                        Critic 第 {report.critic_rounds} 轮{report.critic_passed ? '通过' : '提醒'}
                      </span>
                    </div>
                    <p className="t-secondary text-[12.5px] leading-[1.65]">{report.summary}</p>
                    <button
                      onClick={handleCreateStoryboardFromReport}
                      className="apple-btn-primary flex w-full items-center justify-center gap-1.5 rounded-[10px] py-2 text-xs font-semibold"
                    >
                      <Clapperboard className="h-3.5 w-3.5" />
                      基于本轮病灶生成新分镜
                    </button>
                  </div>

                  {/* 留存掉点交叉归因 */}
                  {report.drop_attributions.length > 0 && (
                    <div className="space-y-2.5">
                      <h4 className="t-primary text-xs font-semibold">掉点交叉归因（点击跳画面）</h4>
                      {report.drop_attributions.map((d, idx) => (
                        <div key={idx} className="apple-inset space-y-2 rounded-[14px] p-3.5 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <button
                              onClick={() => seekTo(d.time_sec)}
                              className="badge-danger flex items-center gap-1 rounded-full px-2.5 py-0.5 font-mono text-[11px] font-semibold transition hover:opacity-85"
                            >
                              <Play className="h-2.5 w-2.5 fill-current" />
                              {formatTimecode(d.time_sec)} ({d.drop_pct > 0 ? `+${d.drop_pct}` : d.drop_pct}%)
                            </button>
                            <span className="t-tertiary truncate text-[10px]">{d.citation}</span>
                          </div>
                          <p className="t-primary leading-[1.6]">{d.observation}</p>
                          <p className="t-secondary leading-[1.55]">{d.hypothesis}</p>
                          <div className="badge-success rounded-[10px] !whitespace-normal px-2.5 py-1.5 text-[11.5px] leading-[1.55]">
                            改法：{d.fix}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {/* 可执行镜头级改法 */}
                  <div className="space-y-2.5">
                    <h4 className="t-primary text-xs font-semibold">可执行镜头级改法</h4>
                    {report.action_items.map((a, idx) => (
                      <div key={idx} className="apple-inset space-y-1.5 rounded-[14px] p-3.5 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="badge-accent rounded-md px-2 py-0.5 text-[11px] font-semibold">
                            {a.priority} · {a.operation}
                          </span>
                          <span className="t-tertiary tabular-nums font-mono text-[10px]">{a.time_range}</span>
                        </div>
                        <p className="t-tertiary line-through">{a.before}</p>
                        <p className="t-primary leading-[1.6]">{a.after}</p>
                      </div>
                    ))}
                  </div>

                  {/* 新开头备选 */}
                  {report.hook_diagnosis?.rewrite_hooks && report.hook_diagnosis.rewrite_hooks.length > 0 && (
                    <div className="apple-inset space-y-2 rounded-[14px] p-3.5 text-xs">
                      <h4 className="t-accent font-semibold">可直接照念的 3 版新开头</h4>
                      {report.hook_diagnosis.rewrite_hooks.map((h, i) => (
                        <div key={i} className="apple-glass t-primary rounded-[10px] px-3 py-2 leading-relaxed">
                          {h}
                        </div>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <div className="t-tertiary flex h-52 flex-col items-center justify-center gap-2 text-xs">
                  <Sparkles className="t-accent h-6 w-6 opacity-70" />
                  <p>点击顶部「一键 AI 拉片」启动多步视听诊断</p>
                </div>
              )}
            </div>
          )}

          {/* Tab 2：内置流式 AI 导演对话 */}
          {rightTab === 'chat' && (
            <div className="flex min-h-0 flex-1 flex-col">
              <div className="flex-1 space-y-3 overflow-y-auto p-4 text-[12.5px]">
                {chatHistory.length === 0 && !streamingReply && (
                  <div className="apple-inset space-y-2 rounded-[14px] p-3.5">
                    <p className="t-primary font-medium">对着当前时间轴直接向 AI 导演发问：</p>
                    {[
                      '把前 4 秒改成反转钩子，给我 3 版台词',
                      '第 15 秒为什么容易划走？怎么补拍？',
                      '根据评论区大家问最多的问题，下期拍什么？',
                    ].map((q) => (
                      <button
                        key={q}
                        onClick={() => setChatInput(q)}
                        className="apple-btn-glass block w-full rounded-[10px] !whitespace-normal px-3 py-2 text-left text-xs"
                      >
                        “{q}”
                      </button>
                    ))}
                  </div>
                )}

                {chatHistory.map((m) => (
                  <div
                    key={m.id}
                    className={`rounded-[14px] p-3.5 leading-[1.65] whitespace-pre-wrap ${
                      m.role === 'user'
                        ? 'ml-6 bg-[var(--accent)] text-white'
                        : 'apple-inset t-primary mr-2'
                    }`}
                  >
                    <div>{m.content}</div>
                    {m.citations?.length > 0 && (
                      <div className="b-hairline mt-2.5 flex flex-wrap gap-1.5 border-t pt-2">
                        {m.citations.map((c, idx) => (
                          <button
                            key={idx}
                            onClick={() => seekTo(c.time_sec)}
                            className="badge-accent flex items-center gap-1 rounded-full px-2 py-0.5 font-mono text-[10px] font-medium"
                          >
                            <Play className="h-2.5 w-2.5 fill-current" />
                            跳转 {c.label}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}

                {streamingReply && (
                  <div className="apple-inset t-primary mr-2 rounded-[14px] p-3.5 leading-[1.65] whitespace-pre-wrap">
                    {streamingReply}
                    <span className="ml-1 inline-block h-3.5 w-1.5 animate-pulse rounded-sm bg-[var(--accent)]" />
                  </div>
                )}
              </div>

              <div className="b-hairline shrink-0 border-t p-3.5">
                <div className="t-tertiary mb-2 flex items-center justify-between text-[11px]">
                  <span className="tabular-nums">绑定播放位置：{formatTimecode(currentTime)}</span>
                  <span>支持国内 API Key 实时流式</span>
                </div>
                <div className="flex gap-2">
                  <input
                    value={chatInput}
                    onChange={(e) => setChatInput(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && !e.shiftKey && handleSendChat()}
                    placeholder="例如：帮我重写前 3 秒钩子..."
                    className="apple-input flex-1 rounded-full px-4 py-2 text-xs"
                  />
                  <button
                    disabled={chatBusy || !chatInput.trim()}
                    onClick={handleSendChat}
                    className="apple-btn-primary flex h-9 w-9 shrink-0 items-center justify-center rounded-full disabled:opacity-40"
                  >
                    <Send className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* Tab 3：评论区洞察 */}
          {rightTab === 'comments' && (
            <div className="flex-1 space-y-2.5 overflow-y-auto p-4 text-xs">
              {timeline?.comments.length ? (
                timeline.comments.map((c, idx) => (
                  <div key={c.id} className="apple-inset space-y-2 rounded-[14px] p-3.5">
                    <div className="flex items-center justify-between">
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[10px] font-medium ${
                          c.sentiment === 'negative'
                            ? 'badge-danger'
                            : c.sentiment === 'positive'
                              ? 'badge-success'
                              : 'badge-indigo'
                        }`}
                      >
                        #{idx + 1} · {c.intent_tag}
                      </span>
                      <span className="t-tertiary tabular-nums text-[11px]">👍 {c.likes}</span>
                    </div>
                    <p className="t-primary leading-relaxed">{c.content}</p>
                  </div>
                ))
              ) : (
                <div className="t-tertiary py-12 text-center">暂无评论样本，点击顶部「导入数据」即可批量粘贴。</div>
              )}
            </div>
          )}
        </aside>
      </div>

      {modalMode && (
        <QuickDataModal
          mode={modalMode}
          videoId={selectedId}
          initialConstraints={timeline?.shooting_constraints}
          onClose={() => setModalMode(null)}
          onSuccess={(newId) => {
            if (newId) {
              loadVideos(newId);
            } else if (selectedId) {
              loadTimeline(selectedId);
            }
          }}
        />
      )}
    </div>
  );
}

function MetricTile({ label, value, unit, tone }: { label: string; value: string; unit?: string; tone?: 'accent' | 'success' | 'warning' }) {
  const toneCls =
    tone === 'accent' ? 't-accent' : tone === 'success' ? 't-success' : tone === 'warning' ? 't-warning' : 't-primary';
  return (
    <div className="apple-inset rounded-[12px] px-3.5 py-2.5">
      <div className="t-tertiary text-[11px] font-medium">{label}</div>
      <div className={`tabular-nums mt-0.5 flex items-baseline gap-1 text-[21px] font-semibold tracking-[-0.03em] ${toneCls}`}>
        <span>{value}</span>
        {unit && <span className="t-tertiary text-xs font-normal">{unit}</span>}
      </div>
    </div>
  );
}

function ScoreTile({ label, score }: { label: string; score: number }) {
  const color = score >= 75 ? 't-success' : score >= 60 ? 't-warning' : 't-danger';
  const bar = score >= 75 ? 'bg-[#34C759]' : score >= 60 ? 'bg-[#FF9500]' : 'bg-[#FF3B30]';
  return (
    <div className="apple-inset space-y-2 rounded-[14px] p-3 text-center">
      <div className={`tabular-nums text-[22px] font-semibold tracking-[-0.03em] ${color}`}>{score}</div>
      <div className="h-1.5 overflow-hidden rounded-full bg-[var(--border-hairline)]">
        <div className={`h-full rounded-full transition-all ${bar}`} style={{ width: `${Math.min(100, Math.max(0, score))}%` }} />
      </div>
      <div className="t-tertiary text-[11px] font-medium">{label}</div>
    </div>
  );
}
