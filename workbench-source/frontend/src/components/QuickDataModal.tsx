import { useState } from 'react';
import { Upload, X } from 'lucide-react';
import { api } from '../lib/api';
import { useAppStore } from '../store/useAppStore';

interface QuickDataModalProps {
  mode: 'upload' | 'data';
  videoId?: string;
  initialConstraints?: Record<string, string>;
  onClose: () => void;
  onSuccess: (newVideoId?: string) => void;
}

export function QuickDataModal({ mode, videoId, initialConstraints, onClose, onSuccess }: QuickDataModalProps) {
  const { notify } = useAppStore();
  const [busy, setBusy] = useState(false);

  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState('');
  const [purpose, setPurpose] = useState('own');
  const [tags, setTags] = useState('');

  const [tab, setTab] = useState<'retention' | 'srt' | 'comments' | 'constraints'>('retention');
  const [retentionText, setRetentionText] = useState('0,100\n2,76\n4,54\n10,44\n20,31\n30,22');
  const [srtText, setSrtText] = useState('');
  const [commentsText, setCommentsText] = useState('前面节奏有点慢差点划走\n请问尺寸怎么选？\n最后成品对比挺震撼的');
  const [crew, setCrew] = useState(initialConstraints?.crew || '单人室内拍摄');
  const [device, setDevice] = useState(initialConstraints?.device || '一部手机 + 桌面支架');
  const [budget, setBudget] = useState(initialConstraints?.budget || '0 元补拍预算');
  const [avoid, setAvoid] = useState(initialConstraints?.avoid || '不露脸，只拍手部与物品');

  const handleUpload = async () => {
    if (!file) return notify('请先选择一个 MP4 / MOV 视频文件', 'error');
    setBusy(true);
    try {
      const res = await api.uploadVideo(file, title || file.name.replace(/\.[^.]+$/, ''), purpose, tags);
      notify(`导入成功：已切出 ${res.shots.length} 个镜头并完成声学冷场分析`, 'success');
      onSuccess(res.video.id);
      onClose();
    } catch (e) {
      notify((e as Error).message, 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveData = async () => {
    if (!videoId) return;
    setBusy(true);
    try {
      if (tab === 'retention') {
        const pts = retentionText
          .split(/\r?\n/)
          .map((ln) => ln.trim())
          .filter(Boolean)
          .map((ln) => {
            const [t, v] = ln.split(/[,，\t\s]+/);
            return { time_sec: Number(t), retention_pct: Number(v) };
          })
          .filter((p) => !Number.isNaN(p.time_sec) && !Number.isNaN(p.retention_pct));
        if (pts.length < 2) throw new Error('请至少输入 2 行「秒数,留存%」数据');
        const r = await api.replaceRetentions(videoId, pts);
        notify(`已更新 ${r.count} 个真实留存点，锁定 ${r.hotspots} 个掉粉热点`, 'success');
      } else if (tab === 'srt') {
        const r = await api.importSrt(videoId, srtText);
        notify(`成功导入 ${r.imported_segments} 条时间码字幕`, 'success');
      } else if (tab === 'comments') {
        const rows = commentsText
          .split(/\r?\n/)
          .map((c) => c.trim())
          .filter(Boolean)
          .map((content) => ({ content, likes: 1 }));
        const r = await api.addComments(videoId, rows);
        notify(`已导入 ${r.imported} 条评论并自动打标`, 'success');
      } else {
        await api.updateVideoMetrics(videoId, {
          shooting_constraints: { crew, device, budget, avoid },
        });
        notify('已保存现实拍摄条件，Critic 审片官将自动拦截超条件改法', 'success');
      }
      onSuccess();
      onClose();
    } catch (e) {
      notify((e as Error).message, 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-md">
      <div className="apple-glass-strong w-full max-w-lg rounded-[22px] p-6">
        <div className="mb-5 flex items-center justify-between">
          <h3 className="t-primary text-[16px] font-semibold tracking-[-0.02em]">
            {mode === 'upload' ? '上传视频（自动切镜与声学分析）' : '补充视频数据'}
          </h3>
          <button onClick={onClose} className="apple-btn-glass rounded-full p-1.5">
            <X className="h-4 w-4" />
          </button>
        </div>

        {mode === 'upload' ? (
          <div className="space-y-4 text-[13px]">
            <label className="apple-inset flex cursor-pointer flex-col items-center justify-center gap-2 rounded-[14px] border-dashed p-7 transition hover:border-[var(--accent)]">
              <Upload className="t-accent h-6 w-6" />
              <span className="t-primary font-medium">{file ? file.name : '点击选择本地 MP4 / MOV 文件'}</span>
              <span className="t-tertiary text-xs">自动运行 PySceneDetect 切镜、FFmpeg 智能抽帧与声学冷场检测</span>
              <input
                type="file"
                accept="video/mp4,video/quicktime,video/*"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0] || null;
                  setFile(f);
                  if (f && !title) setTitle(f.name.replace(/\.[^.]+$/, ''));
                }}
              />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="t-secondary mb-1.5 block text-xs font-medium">视频标题</label>
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="例如：30秒收纳改造实测"
                  className="apple-input w-full rounded-[10px] px-3 py-2 text-[13px]"
                />
              </div>
              <div>
                <label className="t-secondary mb-1.5 block text-xs font-medium">用途分类</label>
                <select
                  value={purpose}
                  onChange={(e) => setPurpose(e.target.value)}
                  className="apple-input w-full rounded-[10px] px-3 py-2 text-[13px]"
                >
                  <option value="own">我的作品（复盘优化）</option>
                  <option value="benchmark">同行爆款（拆解入库）</option>
                </select>
              </div>
            </div>
            <div>
              <label className="t-secondary mb-1.5 block text-xs font-medium">标签（逗号分隔）</label>
              <input
                value={tags}
                onChange={(e) => setTags(e.target.value)}
                placeholder="家居收纳, 测评, 口播"
                className="apple-input w-full rounded-[10px] px-3 py-2 text-[13px]"
              />
            </div>
            <div className="flex justify-end gap-2.5 pt-2">
              <button onClick={onClose} className="apple-btn-glass rounded-full px-4 py-2 text-xs font-medium">
                取消
              </button>
              <button
                disabled={busy}
                onClick={handleUpload}
                className="apple-btn-primary rounded-full px-5 py-2 text-xs font-medium disabled:opacity-50"
              >
                {busy ? '正在解析视频...' : '上传并自动拉片'}
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-4 text-[13px]">
            <div className="apple-segmented grid grid-cols-4 gap-1 text-xs font-medium">
              {[
                ['retention', '留存曲线'],
                ['srt', 'SRT 字幕'],
                ['comments', '评论样本'],
                ['constraints', '拍摄条件'],
              ].map(([k, label]) => (
                <button
                  key={k}
                  data-active={tab === k}
                  onClick={() => setTab(k as typeof tab)}
                  className="apple-segment-btn py-1.5"
                >
                  {label}
                </button>
              ))}
            </div>

            {tab === 'retention' && (
              <div>
                <p className="t-secondary mb-2 text-xs">每行输入「秒数,留存百分比」（严守口径，绝不插值造假）：</p>
                <textarea
                  rows={6}
                  value={retentionText}
                  onChange={(e) => setRetentionText(e.target.value)}
                  className="apple-input w-full rounded-[12px] p-3 font-mono text-xs"
                />
              </div>
            )}

            {tab === 'srt' && (
              <div>
                <p className="t-secondary mb-2 text-xs">粘贴剪映或字幕工具导出的 SRT 原文：</p>
                <textarea
                  rows={7}
                  value={srtText}
                  onChange={(e) => setSrtText(e.target.value)}
                  placeholder={'1\n00:00:00,000 --> 00:00:03,200\n别再买网红收纳盒了...'}
                  className="apple-input w-full rounded-[12px] p-3 font-mono text-xs"
                />
              </div>
            )}

            {tab === 'comments' && (
              <div>
                <p className="t-secondary mb-2 text-xs">每行粘贴 1 条高频评论，系统自动聚类疑问与吐槽：</p>
                <textarea
                  rows={6}
                  value={commentsText}
                  onChange={(e) => setCommentsText(e.target.value)}
                  className="apple-input w-full rounded-[12px] p-3 text-xs leading-relaxed"
                />
              </div>
            )}

            {tab === 'constraints' && (
              <div className="grid grid-cols-2 gap-3 text-xs">
                <div>
                  <label className="t-secondary mb-1 block font-medium">人员与场地</label>
                  <input value={crew} onChange={(e) => setCrew(e.target.value)} className="apple-input w-full rounded-[10px] px-3 py-2" />
                </div>
                <div>
                  <label className="t-secondary mb-1 block font-medium">设备条件</label>
                  <input value={device} onChange={(e) => setDevice(e.target.value)} className="apple-input w-full rounded-[10px] px-3 py-2" />
                </div>
                <div>
                  <label className="t-secondary mb-1 block font-medium">补拍预算</label>
                  <input value={budget} onChange={(e) => setBudget(e.target.value)} className="apple-input w-full rounded-[10px] px-3 py-2" />
                </div>
                <div>
                  <label className="t-secondary mb-1 block font-medium">避忌项</label>
                  <input value={avoid} onChange={(e) => setAvoid(e.target.value)} className="apple-input w-full rounded-[10px] px-3 py-2" />
                </div>
              </div>
            )}

            <div className="flex justify-end gap-2.5 pt-2">
              <button onClick={onClose} className="apple-btn-glass rounded-full px-4 py-2 text-xs font-medium">
                取消
              </button>
              <button
                disabled={busy}
                onClick={handleSaveData}
                className="apple-btn-primary rounded-full px-5 py-2 text-xs font-medium disabled:opacity-50"
              >
                {busy ? '保存中...' : '保存并刷新时间轴'}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
