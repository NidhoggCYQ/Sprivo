import { useCallback, useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { Download, FileText, Loader2, Plus, RefreshCw, Save, Sparkles, Wand2, X } from 'lucide-react';
import { StageHeader } from '../components/StageHeader';
import { api } from '../lib/api';
import { useAppStore } from '../store/useAppStore';
import type { Storyboard, StoryboardCard } from '../types/api';

const ROLE_STYLES: Record<string, { label: string; cls: string }> = {
  hook: { label: '黄金钩子', cls: 'badge-danger' },
  pain: { label: '痛点共鸣', cls: 'badge-warning' },
  demo: { label: '步骤演示', cls: 'badge-accent' },
  proof: { label: '结果证明', cls: 'badge-success' },
  twist: { label: '反转高潮', cls: 'badge-indigo' },
  cta: { label: '互动收尾', cls: 'badge-indigo' },
};

export function StoryboardPage() {
  const { storyboardId } = useParams();
  const { notify } = useAppStore();

  const [list, setList] = useState<Storyboard[]>([]);
  const [active, setActive] = useState<Storyboard | null>(null);
  const [rewriteTargetId, setRewriteTargetId] = useState<string | null>(null);
  const [rewritePrompt, setRewritePrompt] = useState('');
  const [rewriting, setRewriting] = useState(false);

  const [showCreate, setShowCreate] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newTopic, setNewTopic] = useState('');
  const [newDur, setNewDur] = useState(40);
  const [creating, setCreating] = useState(false);

  const loadAll = useCallback(
    async (preferId?: string) => {
      const sbs = await api.listStoryboards();
      setList(sbs);
      const target = sbs.find((s) => s.id === (preferId || storyboardId)) || sbs[0] || null;
      setActive(target);
    },
    [storyboardId],
  );

  useEffect(() => {
    loadAll().catch((e) => notify(e.message, 'error'));
  }, [loadAll, notify]);

  const handleCardFieldSave = async (card: StoryboardCard, patch: Partial<StoryboardCard>) => {
    if (!active) return;
    try {
      const updated = await api.updateCard(active.id, card.id, patch);
      setActive(updated);
      notify(`第 #${card.card_index} 镜已保存`, 'success');
    } catch (e) {
      notify((e as Error).message, 'error');
    }
  };

  const handleRewriteCard = async (cardId: string) => {
    if (!active || !rewritePrompt.trim()) return;
    setRewriting(true);
    try {
      const updated = await api.rewriteCard(active.id, cardId, rewritePrompt.trim());
      setActive(updated);
      setRewriteTargetId(null);
      setRewritePrompt('');
      notify('已完成单卡局部 AI 重写（其他卡片保持原样）', 'success');
    } catch (e) {
      notify((e as Error).message, 'error');
    } finally {
      setRewriting(false);
    }
  };

  const handleCreate = async () => {
    if (!newTitle.trim() || !newTopic.trim()) return notify('请填写标题和选题描述', 'error');
    setCreating(true);
    try {
      const sb = await api.generateStoryboard({
        title: newTitle.trim(),
        topic: newTopic.trim(),
        target_duration_sec: newDur,
        shooting_constraints: { crew: '单人室内手机拍摄', budget: '0 元' },
      });
      notify('LangGraph 分镜画布已生成并通过语速质检', 'success');
      setShowCreate(false);
      setNewTitle('');
      setNewTopic('');
      await loadAll(sb.id);
    } catch (e) {
      notify((e as Error).message, 'error');
    } finally {
      setCreating(false);
    }
  };

  const totalSec = active ? active.cards.reduce((acc, c) => acc + c.duration_sec, 0) : 0;

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* 唯一单层顶栏 */}
      <StageHeader
        subtleBorder={list.length > 0}
        left={
          list.length > 0 ? (
            <>
              <select
                value={active?.id || ''}
                onChange={(e) => setActive(list.find((s) => s.id === e.target.value) || null)}
                className="apple-input max-w-[340px] min-w-[180px] truncate rounded-[10px] px-3 py-1.5 text-[13px] font-semibold"
              >
                {list.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.title} ({s.cards.length} 镜)
                  </option>
                ))}
              </select>
              {active && (
                <span className="apple-inset t-accent tabular-nums shrink-0 rounded-full px-3 py-1 font-mono text-[11px] font-medium whitespace-nowrap">
                  {totalSec.toFixed(1)}s · {active.cards.length} 镜
                </span>
              )}
            </>
          ) : (
            <span className="t-secondary text-[13.5px] font-medium">分镜创作画布</span>
          )
        }
        right={
          active ? (
            <>
              <a
                href={`/api/storyboards/${active.id}/export?fmt=txt`}
                className="apple-btn-glass flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium"
              >
                <FileText className="t-warning h-3.5 w-3.5" />
                提词稿
              </a>
              <a
                href={`/api/storyboards/${active.id}/export?fmt=md`}
                className="apple-btn-glass flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium"
              >
                <Download className="t-accent h-3.5 w-3.5" />
                Markdown
              </a>
              <a
                href={`/api/storyboards/${active.id}/export?fmt=docx`}
                className="apple-btn-glass flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium"
              >
                <Download className="t-success h-3.5 w-3.5" />
                Word
              </a>
              <button
                onClick={() => setShowCreate(true)}
                className="apple-btn-primary flex items-center gap-1.5 rounded-full px-4 py-1.5 text-xs font-semibold"
              >
                <Plus className="h-3.5 w-3.5" />
                新建分镜
              </button>
            </>
          ) : null
        }
      />

      {/* 分镜卡片区 */}
      <div className="flex-1 overflow-y-auto p-6">
        {active ? (
          <div className="space-y-5">
            <div className="apple-glass flex flex-wrap items-center justify-between gap-2 rounded-[16px] px-4 py-3 text-xs">
              <span className="t-secondary">
                <strong className="t-primary font-semibold">本片选题：</strong>
                {active.topic}
              </span>
              <span className="t-tertiary">任意卡片可独立保存，或用「AI 局部重写此镜」微调单镜</span>
            </div>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 2xl:grid-cols-3">
              {active.cards.map((card) => (
                <StoryboardCardEditor
                  key={card.id}
                  card={card}
                  isRewriting={rewriteTargetId === card.id}
                  rewritePrompt={rewritePrompt}
                  rewritingBusy={rewriting}
                  onOpenRewrite={() => {
                    setRewriteTargetId(rewriteTargetId === card.id ? null : card.id);
                    setRewritePrompt('');
                  }}
                  onChangeRewritePrompt={setRewritePrompt}
                  onSubmitRewrite={() => handleRewriteCard(card.id)}
                  onSave={(patch) => handleCardFieldSave(card, patch)}
                />
              ))}
            </div>
          </div>
        ) : (
          <div className="flex h-full min-h-[380px] items-center justify-center">
            <div className="flex max-w-md flex-col items-center px-6 pb-10 text-center">
              <div className="apple-glass mb-5 flex h-14 w-14 items-center justify-center rounded-[18px]">
                <Sparkles className="t-accent h-6 w-6" />
              </div>
              <h3 className="apple-hero-title text-[26px] font-semibold tracking-[-0.03em]">把想法拆成可拍分镜</h3>
              <p className="t-secondary mt-3 text-[14.5px] leading-[1.75]">
                按镜头卡片编排画面、口播与花字，自动校验语速并支持单镜局部 AI 重写，一键导出提词稿与 Word 执行表。
              </p>
              <button
                onClick={() => setShowCreate(true)}
                className="apple-btn-primary mt-7 flex items-center gap-1.5 rounded-full px-6 py-2.5 text-[14px] font-semibold"
              >
                <Plus className="h-4 w-4" />
                新建第一份分镜画布
              </button>
            </div>
          </div>
        )}
      </div>

      {/* 新建弹窗 */}
      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-md">
          <div className="apple-glass-strong w-full max-w-md space-y-4 rounded-[22px] p-6">
            <div className="flex items-center justify-between">
              <h3 className="t-primary flex items-center gap-1.5 text-[15px] font-semibold">
                <Sparkles className="t-accent h-4 w-4" />
                LangGraph 智能生成分镜画布
              </h3>
              <button onClick={() => setShowCreate(false)} className="apple-btn-glass rounded-full p-1.5">
                <X className="h-4 w-4" />
              </button>
            </div>
            <input
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="分镜标题"
              className="apple-input w-full rounded-[10px] px-3 py-2 text-[13px]"
            />
            <textarea
              rows={4}
              value={newTopic}
              onChange={(e) => setNewTopic(e.target.value)}
              placeholder="描述想拍的内容、目标受众和希望突出的卖点..."
              className="apple-input w-full rounded-[12px] p-3 text-[13px]"
            />
            <div className="flex items-center justify-between text-xs">
              <span className="t-secondary">目标计划时长（秒）</span>
              <input
                type="number"
                min={15}
                max={180}
                value={newDur}
                onChange={(e) => setNewDur(Number(e.target.value))}
                className="apple-input tabular-nums w-24 rounded-[10px] px-2.5 py-1.5 text-right font-mono"
              />
            </div>
            <div className="flex justify-end gap-2 pt-1">
              <button onClick={() => setShowCreate(false)} className="apple-btn-glass rounded-full px-4 py-2 text-xs font-medium">
                取消
              </button>
              <button
                disabled={creating}
                onClick={handleCreate}
                className="apple-btn-primary rounded-full px-5 py-2 text-xs font-semibold"
              >
                {creating ? '编排校验中...' : '生成分镜卡片'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function StoryboardCardEditor({
  card,
  isRewriting,
  rewritePrompt,
  rewritingBusy,
  onOpenRewrite,
  onChangeRewritePrompt,
  onSubmitRewrite,
  onSave,
}: {
  card: StoryboardCard;
  isRewriting: boolean;
  rewritePrompt: string;
  rewritingBusy: boolean;
  onOpenRewrite: () => void;
  onChangeRewritePrompt: (v: string) => void;
  onSubmitRewrite: () => void;
  onSave: (patch: Partial<StoryboardCard>) => void;
}) {
  const [framing, setFraming] = useState(card.framing);
  const [duration, setDuration] = useState(card.duration_sec);
  const [visual, setVisual] = useState(card.visual_script);
  const [spoken, setSpoken] = useState(card.spoken_copy);
  const [textOverlay, setTextOverlay] = useState(card.on_screen_text);
  const [broll, setBroll] = useState(card.broll_note);

  useEffect(() => {
    setFraming(card.framing);
    setDuration(card.duration_sec);
    setVisual(card.visual_script);
    setSpoken(card.spoken_copy);
    setTextOverlay(card.on_screen_text);
    setBroll(card.broll_note);
  }, [card]);

  const charCount = spoken.replace(/\s+/g, '').length;
  const cps = duration > 0 ? charCount / duration : 0;
  const tooFast = cps > 5.8;
  const roleMeta = ROLE_STYLES[card.segment_role] || ROLE_STYLES.demo;

  return (
    <div className="apple-glass flex flex-col justify-between gap-3.5 rounded-[20px] p-5">
      <div className="space-y-3 text-xs">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="apple-inset t-primary tabular-nums flex h-6 w-6 items-center justify-center rounded-[8px] font-mono text-[11px] font-bold">
              #{card.card_index}
            </span>
            <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${roleMeta.cls}`}>{roleMeta.label}</span>
            <span className="t-tertiary font-mono text-[10px]">v{card.revision_count}</span>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <input
              type="number"
              step="0.5"
              min={1}
              value={duration}
              onChange={(e) => setDuration(Number(e.target.value))}
              className="apple-input tabular-nums w-14 rounded-[8px] px-1.5 py-0.5 text-right font-mono text-xs"
            />
            <span className="t-tertiary">秒</span>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <label className="t-tertiary mb-1 block text-[10.5px] font-medium">景别与机位</label>
            <input value={framing} onChange={(e) => setFraming(e.target.value)} className="apple-input w-full rounded-[10px] px-2.5 py-1.5 text-xs" />
          </div>
          <div>
            <label className="t-warning mb-1 block text-[10.5px] font-medium">屏幕大字 / 花字</label>
            <input
              value={textOverlay}
              onChange={(e) => setTextOverlay(e.target.value)}
              className="apple-input w-full rounded-[10px] px-2.5 py-1.5 text-xs font-medium"
            />
          </div>
        </div>

        <div>
          <label className="t-tertiary mb-1 block text-[10.5px] font-medium">画面拍什么（动作与镜头）</label>
          <textarea
            rows={2}
            value={visual}
            onChange={(e) => setVisual(e.target.value)}
            className="apple-input w-full rounded-[10px] p-2.5 text-xs leading-relaxed"
          />
        </div>

        <div>
          <div className="mb-1 flex items-center justify-between text-[10.5px]">
            <span className="t-tertiary font-medium">口播台词</span>
            <span className={`tabular-nums ${tooFast ? 't-danger font-semibold' : 't-tertiary'}`}>
              {charCount} 字 · {cps.toFixed(1)} 字/秒 {tooFast ? '(偏快，建议精简)' : ''}
            </span>
          </div>
          <textarea
            rows={3}
            value={spoken}
            onChange={(e) => setSpoken(e.target.value)}
            className="apple-input w-full rounded-[10px] p-2.5 text-xs leading-relaxed"
          />
        </div>

        <div>
          <label className="t-tertiary mb-1 block text-[10.5px] font-medium">剪辑 / 音效 / 补拍提示</label>
          <input value={broll} onChange={(e) => setBroll(e.target.value)} className="apple-input w-full rounded-[10px] px-2.5 py-1.5 text-xs" />
        </div>

        {card.reference_citation && (
          <div className="badge-accent rounded-[10px] !whitespace-normal px-2.5 py-1.5 text-[10.5px]">
            溯源：{card.reference_citation}
          </div>
        )}

        {isRewriting && (
          <div className="apple-inset space-y-2 rounded-[12px] border-[var(--accent-border)] p-3">
            <input
              value={rewritePrompt}
              onChange={(e) => onChangeRewritePrompt(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && onSubmitRewrite()}
              placeholder="告诉 AI 怎么只改这一镜，如：改成一人桌前手机能拍的动作"
              className="apple-input w-full rounded-[8px] px-2.5 py-1.5 text-xs"
            />
            <div className="flex justify-end gap-1.5">
              <button onClick={onOpenRewrite} className="apple-btn-glass rounded-full px-3 py-1 text-[11px]">
                取消
              </button>
              <button
                disabled={rewritingBusy || !rewritePrompt.trim()}
                onClick={onSubmitRewrite}
                className="apple-btn-primary flex items-center gap-1 rounded-full px-3 py-1 text-[11px] font-semibold disabled:opacity-40"
              >
                {rewritingBusy ? <Loader2 className="h-3 w-3 animate-spin" /> : <RefreshCw className="h-3 w-3" />}
                局部重写
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="b-hairline flex items-center justify-between border-t pt-3 text-xs">
        <button
          onClick={onOpenRewrite}
          className="badge-accent flex items-center gap-1 rounded-full px-3 py-1.5 text-[11px] font-medium transition hover:opacity-85"
        >
          <Wand2 className="h-3.5 w-3.5" />
          AI 局部重写
        </button>
        <button
          onClick={() =>
            onSave({
              framing,
              duration_sec: duration,
              visual_script: visual,
              spoken_copy: spoken,
              on_screen_text: textOverlay,
              broll_note: broll,
            })
          }
          className="apple-btn-glass flex items-center gap-1 rounded-full px-3 py-1.5 text-[11px] font-medium"
        >
          <Save className="t-success h-3.5 w-3.5" />
          保存修改
        </button>
      </div>
    </div>
  );
}
