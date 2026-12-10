import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Check, Clapperboard, Plus, Search, Sparkles, Trash2, X } from 'lucide-react';
import { StageHeader } from '../components/StageHeader';
import { api } from '../lib/api';
import { useAppStore } from '../store/useAppStore';
import type { ViralPattern } from '../types/api';

const CATEGORIES = ['全部', '家居收纳', '知识科普', '美食生活', '数码测评', '通用'];
const HOOK_TYPES = ['全部', '结果前置', '反常识打脸', '痛点场景直击', '视觉强反差', '悬念提问'];

export function LibraryPage() {
  const navigate = useNavigate();
  const { notify } = useAppStore();

  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('全部');
  const [hookType, setHookType] = useState('全部');
  const [patterns, setPatterns] = useState<ViralPattern[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [showAdd, setShowAdd] = useState(false);
  const [showGenModal, setShowGenModal] = useState(false);
  const [genTopic, setGenTopic] = useState('');
  const [genTitle, setGenTitle] = useState('');
  const [busy, setBusy] = useState(false);

  const [newTitle, setNewTitle] = useState('');
  const [newCategory, setNewCategory] = useState('家居收纳');
  const [newHookType, setNewHookType] = useState('结果前置');
  const [newFormula, setNewFormula] = useState('');
  const [newVisual, setNewVisual] = useState('');
  const [newTags, setNewTags] = useState('');

  const runSearch = useCallback(async () => {
    try {
      const list = await api.searchLibrary(
        query,
        category === '全部' ? '' : category,
        hookType === '全部' ? '' : hookType,
      );
      setPatterns(list);
    } catch (e) {
      notify((e as Error).message, 'error');
    }
  }, [query, category, hookType, notify]);

  useEffect(() => {
    const t = setTimeout(() => {
      runSearch();
    }, 180);
    return () => clearTimeout(t);
  }, [runSearch]);

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev.slice(-2), id]));
  };

  const handleCreatePattern = async () => {
    if (!newTitle.trim() || !newFormula.trim()) return notify('请填写标题和钩子公式', 'error');
    setBusy(true);
    try {
      await api.createPattern({
        title: newTitle.trim(),
        category: newCategory,
        hook_type: newHookType,
        hook_formula: newFormula.trim(),
        visual_tactics: newVisual.trim(),
        tags: newTags.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
        structure_blocks: [
          { phase: '0-3s 钩子', sec: 3, goal: '抓取注意力', technique: newHookType },
          { phase: '3-20s 核心展开', sec: 17, goal: '兑现价值', technique: '快节奏演示' },
          { phase: '20-35s 证明与互动', sec: 15, goal: '促收藏评论', technique: '结果展示+提问' },
        ],
      });
      notify('已录入爆款积木并完成 BM25 + 向量双索引', 'success');
      setShowAdd(false);
      setNewTitle('');
      setNewFormula('');
      setNewVisual('');
      setNewTags('');
      runSearch();
    } catch (e) {
      notify((e as Error).message, 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateFromSelected = async () => {
    if (!genTopic.trim()) return notify('请写一句你想拍的新视频主题', 'error');
    setBusy(true);
    try {
      const sb = await api.generateStoryboard({
        title: genTitle.trim() || `爆款结构仿写 · ${genTopic.slice(0, 16)}`,
        topic: genTopic.trim(),
        reference_pattern_ids: selectedIds,
        target_duration_sec: 45,
        shooting_constraints: { crew: '单人室内手机拍摄', budget: '低成本' },
      });
      notify('已按选中爆款骨架生成分镜卡片板', 'success');
      navigate(`/storyboard/${sb.id}`);
    } catch (e) {
      notify((e as Error).message, 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* 唯一单层顶栏 */}
      <StageHeader
        left={
          <div className="flex items-baseline gap-2.5">
            <h1 className="t-primary text-[16px] font-semibold tracking-[-0.02em]">爆款积木库</h1>
            <span className="t-tertiary hidden text-xs sm:inline">Hybrid RAG · 语义 + 关键词混合检索</span>
          </div>
        }
        right={
          patterns.length > 0 ? (
            <button
              onClick={() => setShowAdd(true)}
              className="apple-btn-primary flex items-center gap-1.5 rounded-full px-4 py-1.5 text-xs font-semibold"
            >
              <Plus className="h-3.5 w-3.5" />
              录入积木
            </button>
          ) : null
        }
      />

      {/* 轻量搜索筛选带（仅在有数据或正在搜索时出现，空库保持极致清爽） */}
      {(patterns.length > 0 || query || category !== '全部' || hookType !== '全部') && (
        <div className="b-hairline flex flex-wrap items-center gap-3 border-b px-6 py-3">
          <div className="apple-input flex min-w-[260px] flex-1 items-center gap-2 rounded-full px-3.5 py-1.5">
            <Search className="t-tertiary h-4 w-4 shrink-0" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="语义或关键词检索，例如：前3秒反差对比 抽屉收纳 单人手机可拍..."
              className="t-primary w-full bg-transparent text-[13px] outline-none placeholder:text-[var(--text-tertiary)]"
            />
          </div>

          <div className="apple-segmented flex flex-wrap items-center gap-0.5 text-xs font-medium">
            {CATEGORIES.map((c) => (
              <button
                key={c}
                type="button"
                data-active={category === c}
                onClick={() => setCategory(c)}
                className="apple-segment-btn px-3 py-1"
              >
                {c}
              </button>
            ))}
          </div>

          <select
            value={hookType}
            onChange={(e) => setHookType(e.target.value)}
            className="apple-input rounded-full px-3.5 py-1.5 text-xs font-medium"
          >
            {HOOK_TYPES.map((h) => (
              <option key={h} value={h}>
                钩子：{h}
              </option>
            ))}
          </select>
        </div>
      )}

      {/* 卡片网格或纯净留白空状态 */}
      <div className="flex-1 overflow-y-auto p-6">
        {patterns.length === 0 ? (
          <div className="flex h-full min-h-[380px] items-center justify-center">
            <div className="flex max-w-md flex-col items-center px-6 pb-10 text-center">
              <div className="apple-glass mb-5 flex h-14 w-14 items-center justify-center rounded-[18px]">
                <Sparkles className="t-accent h-6 w-6" />
              </div>
              <h3 className="apple-hero-title text-[26px] font-semibold tracking-[-0.03em]">
                {query || category !== '全部' || hookType !== '全部' ? '没有找到匹配的积木' : '沉淀你的爆款结构库'}
              </h3>
              <p className="t-secondary mt-3 text-[14.5px] leading-[1.75]">
                {query || category !== '全部' || hookType !== '全部'
                  ? '换一个关键词试试，或清空当前筛选条件。'
                  : '录入你拆解过的同行爆款开头公式与节拍结构，或在拉片台一键拆解视频入库。'}
              </p>
              <div className="mt-7 flex items-center gap-3">
                {query || category !== '全部' || hookType !== '全部' ? (
                  <button
                    onClick={() => {
                      setQuery('');
                      setCategory('全部');
                      setHookType('全部');
                    }}
                    className="apple-btn-glass rounded-full px-5 py-2.5 text-[14px] font-medium"
                  >
                    清空筛选条件
                  </button>
                ) : (
                  <button
                    onClick={() => setShowAdd(true)}
                    className="apple-btn-primary flex items-center gap-1.5 rounded-full px-6 py-2.5 text-[14px] font-semibold"
                  >
                    <Plus className="h-4 w-4" />
                    录入第一条爆款积木
                  </button>
                )}
              </div>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {patterns.map((p) => {
            const checked = selectedIds.includes(p.id);
            return (
              <div
                key={p.id}
                onClick={() => toggleSelect(p.id)}
                className={`apple-glass group relative flex cursor-pointer flex-col justify-between gap-3.5 rounded-[20px] p-5 transition-all hover:-translate-y-0.5 ${
                  checked ? 'ring-2 ring-[var(--accent)]' : ''
                }`}
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                      <span className="badge-accent rounded-full px-2.5 py-0.5 font-semibold">{p.hook_type}</span>
                      <span className="apple-inset t-secondary rounded-full px-2.5 py-0.5 font-medium">{p.category}</span>
                      <span className="t-tertiary tabular-nums font-mono">{p.duration_sec}s</span>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      {p.match_channel && p.match_channel !== 'recent' && (
                        <span className="badge-success tabular-nums rounded-full px-2 py-0.5 font-mono text-[10px]">
                          {p.match_channel} · {p.score}
                        </span>
                      )}
                      <div
                        className={`flex h-5 w-5 items-center justify-center rounded-full border transition ${
                          checked
                            ? 'border-[var(--accent)] bg-[var(--accent)] text-white'
                            : 'b-hairline bg-[var(--bg-inset)]'
                        }`}
                      >
                        {checked && <Check className="h-3 w-3" />}
                      </div>
                    </div>
                  </div>

                  <h3 className="t-primary text-[14.5px] font-semibold tracking-[-0.01em]">{p.title}</h3>

                  <div className="apple-inset rounded-[12px] p-3 text-xs">
                    <div className="t-warning mb-1 text-[10px] font-semibold">黄金开头公式</div>
                    <p className="t-primary leading-[1.6]">{p.hook_formula}</p>
                  </div>

                  {p.structure_blocks.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="t-tertiary text-[10px] font-medium">结构节拍骨架</div>
                      <div className="flex flex-wrap gap-1.5">
                        {p.structure_blocks.map((b, i) => (
                          <span
                            key={i}
                            className="apple-inset t-secondary rounded-[8px] px-2 py-0.5 text-[10.5px]"
                            title={`${b.goal} · ${b.technique}`}
                          >
                            {b.phase}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {p.visual_tactics && <p className="t-secondary text-xs leading-relaxed">镜头手法：{p.visual_tactics}</p>}
                  {p.comment_insights && (
                    <p className="badge-indigo rounded-[10px] !whitespace-normal px-3 py-2 text-[11.5px] leading-relaxed">
                      评论区痛点：{p.comment_insights}
                    </p>
                  )}
                </div>

                <div className="b-hairline flex items-center justify-between border-t pt-3 text-[11px]">
                  <div className="t-tertiary flex flex-wrap gap-1.5">
                    {p.tags.slice(0, 3).map((t) => (
                      <span key={t}>#{t}</span>
                    ))}
                  </div>
                  <button
                    onClick={async (e) => {
                      e.stopPropagation();
                      await api.deletePattern(p.id);
                      notify('已删除该积木', 'info');
                      runSearch();
                    }}
                    className="t-tertiary rounded-lg p-1 opacity-0 transition group-hover:opacity-100 hover:bg-[var(--danger-soft)] hover:text-[var(--danger-text)]"
                    title="删除积木"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
          </div>
        )}
      </div>

      {/* 底部多选液态玻璃悬浮胶囊 */}
      {selectedIds.length > 0 && (
        <div className="apple-glass-strong fixed bottom-6 left-1/2 z-40 flex -translate-x-1/2 items-center gap-4 rounded-full px-5 py-2.5">
          <span className="t-primary text-xs font-medium whitespace-nowrap">
            已勾选 <strong className="t-accent">{selectedIds.length}</strong> 条爆款积木
          </span>
          <button
            onClick={() => setShowGenModal(true)}
            className="apple-btn-primary flex items-center gap-1.5 rounded-full px-4 py-1.5 text-xs font-semibold"
          >
            <Clapperboard className="h-3.5 w-3.5" />
            套用结构生成分镜
          </button>
          <button onClick={() => setSelectedIds([])} className="t-secondary text-xs hover:text-[var(--text-primary)]">
            清空
          </button>
        </div>
      )}

      {/* 套用骨架弹窗 */}
      {showGenModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-md">
          <div className="apple-glass-strong w-full max-w-md space-y-4 rounded-[22px] p-6">
            <div className="flex items-center justify-between">
              <h3 className="t-primary flex items-center gap-1.5 text-[15px] font-semibold">
                <Sparkles className="t-accent h-4 w-4" />
                基于 {selectedIds.length} 条爆款骨架生成分镜
              </h3>
              <button onClick={() => setShowGenModal(false)} className="apple-btn-glass rounded-full p-1.5">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div>
              <label className="t-secondary mb-1.5 block text-xs font-medium">分镜标题</label>
              <input
                value={genTitle}
                onChange={(e) => setGenTitle(e.target.value)}
                placeholder="例如：租房党 30 元厨房台面改造"
                className="apple-input w-full rounded-[10px] px-3 py-2 text-[13px]"
              />
            </div>
            <div>
              <label className="t-secondary mb-1.5 block text-xs font-medium">你想拍的产品 / 核心卖点 / 选题说明</label>
              <textarea
                rows={4}
                value={genTopic}
                onChange={(e) => setGenTopic(e.target.value)}
                placeholder="例如：展示 30 元免打孔调料架怎么把凌乱灶台整理出双倍备菜空间，突出租房党搬家可直接拆走。"
                className="apple-input w-full rounded-[12px] p-3 text-[13px]"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button onClick={() => setShowGenModal(false)} className="apple-btn-glass rounded-full px-4 py-2 text-xs font-medium">
                取消
              </button>
              <button
                disabled={busy}
                onClick={handleGenerateFromSelected}
                className="apple-btn-primary rounded-full px-5 py-2 text-xs font-semibold disabled:opacity-50"
              >
                {busy ? 'LangGraph 编排中...' : '立即生成分镜卡片'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 手工新增弹窗 */}
      {showAdd && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-md">
          <div className="apple-glass-strong w-full max-w-lg space-y-3.5 rounded-[22px] p-6 text-sm">
            <div className="flex items-center justify-between">
              <h3 className="t-primary text-[16px] font-semibold">录入同行爆款积木</h3>
              <button onClick={() => setShowAdd(false)} className="apple-btn-glass rounded-full p-1.5">
                <X className="h-4 w-4" />
              </button>
            </div>
            <input
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="爆款标题，如：3秒反差开箱 · 29元衣柜扩容"
              className="apple-input w-full rounded-[10px] px-3 py-2 text-[13px]"
            />
            <div className="grid grid-cols-2 gap-3">
              <select value={newCategory} onChange={(e) => setNewCategory(e.target.value)} className="apple-input rounded-[10px] px-3 py-2 text-xs">
                {CATEGORIES.filter((c) => c !== '全部').map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
              <select value={newHookType} onChange={(e) => setNewHookType(e.target.value)} className="apple-input rounded-[10px] px-3 py-2 text-xs">
                {HOOK_TYPES.filter((h) => h !== '全部').map((h) => (
                  <option key={h} value={h}>
                    {h}
                  </option>
                ))}
              </select>
            </div>
            <textarea
              rows={3}
              value={newFormula}
              onChange={(e) => setNewFormula(e.target.value)}
              placeholder="提炼出的通用开头钩子公式..."
              className="apple-input w-full rounded-[12px] p-3 text-xs"
            />
            <textarea
              rows={2}
              value={newVisual}
              onChange={(e) => setNewVisual(e.target.value)}
              placeholder="镜头景别与剪辑手法说明..."
              className="apple-input w-full rounded-[12px] p-3 text-xs"
            />
            <input
              value={newTags}
              onChange={(e) => setNewTags(e.target.value)}
              placeholder="标签（逗号分隔，如：单人可拍, 结果前置）"
              className="apple-input w-full rounded-[10px] px-3 py-2 text-xs"
            />
            <div className="flex justify-end gap-2 pt-2">
              <button onClick={() => setShowAdd(false)} className="apple-btn-glass rounded-full px-4 py-2 text-xs font-medium">
                取消
              </button>
              <button
                disabled={busy}
                onClick={handleCreatePattern}
                className="apple-btn-primary rounded-full px-5 py-2 text-xs font-semibold"
              >
                {busy ? '建立索引中...' : '保存并入库'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
