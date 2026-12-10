import { useMemo, useRef } from 'react';
import { AlertTriangle, Flame, Sparkles, VolumeX } from 'lucide-react';
import { formatTimecode } from '../lib/api';
import type { RetentionPoint, TimelineMarker, TranscriptSegment, VideoShot } from '../types/api';

interface MultiTrackTimelineProps {
  durationSec: number;
  currentTime: number;
  shots: VideoShot[];
  transcripts: TranscriptSegment[];
  retentions: RetentionPoint[];
  markers: TimelineMarker[];
  activeMarkerIndex: number | null;
  onSeek: (sec: number) => void;
  onSelectMarker: (idx: number, marker: TimelineMarker) => void;
}

interface PlacedMarker {
  marker: TimelineMarker;
  origIndex: number;
  anchorPct: number;
  leftPct: number;
  lane: number;
}

function layoutMarkerLanes(markers: TimelineMarker[], safeDur: number): { placed: PlacedMarker[]; laneCount: number } {
  const indexed = markers
    .map((marker, origIndex) => ({ marker, origIndex }))
    .sort((a, b) => a.marker.time_sec - b.marker.time_sec);

  const laneEnds: number[] = [];
  const placed: PlacedMarker[] = [];

  for (const { marker, origIndex } of indexed) {
    const anchorPct = Math.max(0, Math.min(100, (marker.time_sec / safeDur) * 100));
    const estWidthPct = Math.min(30, Math.max(15, marker.tag.length * 1.7 + 8.5));
    const leftPct = Math.max(0, Math.min(100 - estWidthPct, anchorPct));

    let chosenLane = -1;
    for (let l = 0; l < laneEnds.length; l++) {
      if (laneEnds[l] + 1.5 <= leftPct) {
        chosenLane = l;
        break;
      }
    }
    if (chosenLane === -1) {
      chosenLane = laneEnds.length;
      laneEnds.push(0);
    }
    laneEnds[chosenLane] = leftPct + estWidthPct;

    placed.push({ marker, origIndex, anchorPct, leftPct, lane: chosenLane });
  }

  return { placed, laneCount: Math.max(1, laneEnds.length) };
}

export function MultiTrackTimeline({
  durationSec,
  currentTime,
  shots,
  transcripts,
  retentions,
  markers,
  activeMarkerIndex,
  onSeek,
  onSelectMarker,
}: MultiTrackTimelineProps) {
  const trackRef = useRef<HTMLDivElement>(null);
  const safeDur = Math.max(durationSec || 1, 1);
  const pct = (sec: number) => `${Math.max(0, Math.min(100, (sec / safeDur) * 100))}%`;

  const handleTrackClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const el = trackRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    onSeek(Number((ratio * safeDur).toFixed(2)));
  };

  const retentionPointsSvg = retentions.map((p) => ({
    ...p,
    x: (p.time_sec / safeDur) * 1000,
    y: 90 - (Math.max(0, Math.min(100, p.retention_pct)) / 100) * 76,
  }));
  const polylinePath = retentionPointsSvg.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  const areaPath =
    retentionPointsSvg.length >= 2
      ? `M ${retentionPointsSvg[0].x.toFixed(1)},100 ` +
        retentionPointsSvg.map((p) => `L ${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ') +
        ` L ${retentionPointsSvg[retentionPointsSvg.length - 1].x.toFixed(1)},100 Z`
      : '';

  const { placed: placedMarkers, laneCount } = useMemo(
    () => layoutMarkerLanes(markers, safeDur),
    [markers, safeDur],
  );

  const tickCount = 8;
  const ticks = Array.from({ length: tickCount + 1 }, (_, i) => (safeDur / tickCount) * i);
  const laneHeightPx = 30;
  const markerTrackHeightPx = Math.max(46, laneCount * laneHeightPx + 14);

  return (
    <div className="apple-glass flex flex-col gap-3 rounded-[20px] p-4 select-none">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2.5">
          <span className="t-primary text-[13px] font-semibold tracking-[-0.01em]">五轨同步时间轴</span>
          <span className="apple-inset t-accent tabular-nums rounded-lg px-2 py-0.5 font-mono text-[11px] font-medium">
            {formatTimecode(currentTime)} / {formatTimecode(safeDur)}
          </span>
        </div>
        <div className="t-tertiary flex flex-wrap items-center gap-3 text-[11px]">
          <span className="flex items-center gap-1.5 whitespace-nowrap">
            <span className="h-2 w-2 rounded-full bg-[#FF3B30]" /> 留存掉点
          </span>
          <span className="flex items-center gap-1.5 whitespace-nowrap">
            <span className="h-2 w-2 rounded-full bg-[#FF9500]" /> 声学冷场
          </span>
          <span className="flex items-center gap-1.5 whitespace-nowrap">
            <span className="h-2 w-2 rounded-full bg-[#34C759]" /> 高价值镜头
          </span>
        </div>
      </div>

      {/* 公共可点击多轨画布 */}
      <div ref={trackRef} onClick={handleTrackClick} className="relative cursor-pointer space-y-3 pt-1">
        {/* 苹果红播放头 */}
        <div
          className="pointer-events-none absolute top-0 bottom-0 z-30 w-[2px] bg-[#FF3B30] shadow-[0_0_8px_rgba(255,59,48,0.65)] transition-[left] duration-75"
          style={{ left: pct(currentTime) }}
        >
          <div className="absolute -top-1 -left-[5px] h-2.5 w-3 rounded-[3px] bg-[#FF3B30]" />
        </div>

        {/* 刻度标尺 */}
        <div className="b-hairline t-tertiary tabular-nums relative h-5 border-b font-mono text-[10px]">
          {ticks.map((t, i) => (
            <div
              key={i}
              className="absolute top-0 whitespace-nowrap"
              style={{
                left: pct(t),
                transform: i === tickCount ? 'translateX(-100%)' : i === 0 ? 'none' : 'translateX(-50%)',
              }}
            >
              {formatTimecode(t)}
            </div>
          ))}
        </div>

        {/* 轨 1：留存折线轨 */}
        <div className="space-y-1.5">
          <div className="t-tertiary flex items-center justify-between pl-2 text-[11px]">
            <span className="font-medium">观众留存曲线 {retentions.length > 0 ? `(${retentions.length} 真实采样点)` : ''}</span>
            {retentions.length > 0 && (
              <span className="tabular-nums font-mono text-[10px]">
                100% → {retentions[retentions.length - 1].retention_pct}%
              </span>
            )}
          </div>
          <div className="apple-inset relative h-20 overflow-hidden rounded-[12px]">
            {retentionPointsSvg.length >= 2 ? (
              <>
                <svg viewBox="0 0 1000 100" preserveAspectRatio="none" className="h-full w-full">
                  <defs>
                    <linearGradient id="appleRetGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#0071E3" stopOpacity="0.28" />
                      <stop offset="100%" stopColor="#0071E3" stopOpacity="0.02" />
                    </linearGradient>
                  </defs>
                  <path d={areaPath} fill="url(#appleRetGrad)" />
                  <polyline fill="none" stroke="#0A84FF" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" points={polylinePath} />
                </svg>
                {retentionPointsSvg.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onSeek(p.time_sec);
                    }}
                    style={{ left: pct(p.time_sec), top: `${p.y}%` }}
                    title={`${formatTimecode(p.time_sec)} · 留存 ${p.retention_pct}%（变化 ${p.slope_delta >= 0 ? '+' : ''}${p.slope_delta}%）`}
                    className={`absolute z-20 -translate-x-1/2 -translate-y-1/2 rounded-full transition-transform hover:scale-125 ${
                      p.is_drop_hotspot
                        ? 'h-3.5 w-3.5 bg-[#FF3B30] ring-4 ring-[#FF3B30]/25'
                        : 'h-2.5 w-2.5 bg-[#0A84FF] ring-2 ring-[var(--bg-canvas)]'
                    }`}
                  />
                ))}
              </>
            ) : (
              <div className="t-tertiary flex h-full items-center justify-center text-xs">
                点击右上角「导入数据」填入后台留存点，即可与视频画面叠加联动
              </div>
            )}
          </div>
        </div>

        {/* 轨 2：AI 诊断多泳道标注轨 */}
        <div className="space-y-1.5">
          <div className="t-tertiary flex items-center justify-between pl-2 text-[11px]">
            <span className="font-medium">AI 诊断定位轨 ({markers.length})</span>
            <span className="text-[10px]">自动分层避让，点击气泡直跳对应画面</span>
          </div>
          <div
            className="apple-inset relative overflow-hidden rounded-[12px]"
            style={{ height: `${markerTrackHeightPx}px` }}
          >
            {placedMarkers.length === 0 ? (
              <div className="t-tertiary flex h-full items-center justify-center text-xs">
                点击右上角「一键 AI 拉片」，自动钉上诊断气泡
              </div>
            ) : (
              placedMarkers.map(({ marker: m, origIndex, anchorPct, leftPct, lane }) => {
                const isSelected = activeMarkerIndex === origIndex;
                const badgeCls =
                  m.severity === 'critical'
                    ? 'badge-danger'
                    : m.severity === 'good'
                      ? 'badge-success'
                      : 'badge-warning';
                const pinColor =
                  m.severity === 'critical'
                    ? 'bg-[#FF3B30]/40'
                    : m.severity === 'good'
                      ? 'bg-[#34C759]/40'
                      : 'bg-[#FF9500]/40';
                const topPx = 7 + lane * laneHeightPx;

                return (
                  <div key={`${m.time_sec}-${origIndex}`}>
                    <div
                      className={`pointer-events-none absolute top-0 bottom-0 w-px ${pinColor}`}
                      style={{ left: `${anchorPct}%` }}
                    />
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onSelectMarker(origIndex, m);
                      }}
                      style={{ left: `${leftPct}%`, top: `${topPx}px` }}
                      className={`absolute z-20 flex h-6 items-center gap-1 rounded-full px-2.5 text-[11px] font-medium backdrop-blur-md transition-all hover:scale-[1.03] ${badgeCls} ${
                        isSelected ? 'z-30 ring-2 ring-[var(--accent)]' : ''
                      }`}
                      title={`${formatTimecode(m.time_sec)} · ${m.title}\n${m.detail}`}
                    >
                      {m.severity === 'critical' ? (
                        <Flame className="h-3 w-3 shrink-0" />
                      ) : m.severity === 'good' ? (
                        <Sparkles className="h-3 w-3 shrink-0" />
                      ) : (
                        <AlertTriangle className="h-3 w-3 shrink-0" />
                      )}
                      <span className="tabular-nums font-mono text-[10px] opacity-80">{formatTimecode(m.time_sec)}</span>
                      <span>{m.tag}</span>
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* 轨 3：分镜缩略图轨 */}
        <div className="space-y-1.5">
          <div className="t-tertiary pl-2 text-[11px] font-medium">镜头分镜轨 ({shots.length} 镜)</div>
          <div className="apple-inset relative h-16 overflow-hidden rounded-[12px]">
            {shots.map((s) => {
              const left = (s.start_sec / safeDur) * 100;
              const width = Math.max(2, ((s.end_sec - s.start_sec) / safeDur) * 100);
              const active = currentTime >= s.start_sec && currentTime < s.end_sec;
              return (
                <div
                  key={s.id}
                  onClick={(e) => {
                    e.stopPropagation();
                    onSeek(s.start_sec);
                  }}
                  style={{ left: `${left}%`, width: `${width}%` }}
                  title={`镜头#${s.shot_index} (${formatTimecode(s.start_sec)}-${formatTimecode(s.end_sec)}) · ${s.framing}\n${s.visual_summary || '待视觉场记补充'}`}
                  className={`absolute top-0 bottom-0 overflow-hidden border-r border-black/30 transition ${
                    active ? 'ring-2 ring-inset ring-[#0A84FF]' : 'opacity-90 hover:opacity-100'
                  }`}
                >
                  {s.keyframe_url ? (
                    <img src={s.keyframe_url} alt={`镜头${s.shot_index}`} className="h-full w-full object-cover" />
                  ) : (
                    <div className="h-full w-full bg-black/20" />
                  )}
                  <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/80 via-black/35 to-transparent px-1.5 py-0.5 text-[10px] text-white">
                    <span className="font-semibold">#{s.shot_index}</span>
                    <span className="tabular-nums ml-1 opacity-80">{s.duration_sec.toFixed(1)}s</span>
                  </div>
                  {s.visual_hook_present && (
                    <span className="absolute top-1 right-1 rounded-[5px] bg-[#34C759] px-1.5 py-0.5 text-[9px] font-bold text-white shadow">
                      HOOK
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* 轨 4：口播字幕与声学冷场轨 */}
        <div className="space-y-1.5">
          <div className="t-tertiary pl-2 text-[11px] font-medium">口播字幕与声学冷场轨</div>
          <div className="apple-inset relative h-10 overflow-hidden rounded-[12px]">
            {transcripts.length === 0 ? (
              <div className="t-tertiary flex h-full items-center justify-center text-xs">
                暂未导入字幕（配置云端 ASR 或点右上角导入 SRT）
              </div>
            ) : (
              transcripts.map((seg) => {
                const left = (seg.start_sec / safeDur) * 100;
                const width = Math.max(1.8, ((seg.end_sec - seg.start_sec) / safeDur) * 100);
                const active = currentTime >= seg.start_sec && currentTime < seg.end_sec;
                return (
                  <div
                    key={seg.id}
                    onClick={(e) => {
                      e.stopPropagation();
                      onSeek(seg.start_sec);
                    }}
                    style={{ left: `${left}%`, width: `${width}%` }}
                    title={`${formatTimecode(seg.start_sec)}-${formatTimecode(seg.end_sec)} ${seg.text}`}
                    className={`absolute top-1 bottom-1 flex items-center gap-1 overflow-hidden rounded-[8px] px-2 text-[11px] transition ${
                      seg.is_silence_gap
                        ? 'badge-warning'
                        : active
                          ? 'badge-accent font-medium'
                          : 'apple-glass t-secondary hover:text-[var(--text-primary)]'
                    }`}
                  >
                    {seg.is_silence_gap && <VolumeX className="h-3 w-3 shrink-0" />}
                    <span className="truncate">{seg.text}</span>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
