import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  BookOpen,
  CheckCircle2,
  Copy,
  Cpu,
  KeyRound,
  Plug,
  RefreshCw,
  Shield,
  Terminal,
  Trash2,
} from 'lucide-react';
import { StageHeader } from '../components/StageHeader';
import { api } from '../lib/api';
import { useAppStore } from '../store/useAppStore';
import type { AgentBridgeConfig, AgentTrace, ModelPreset, ModelProfile, SkillItem } from '../types/api';

export function HubPage() {
  const { routing, setRouting, notify } = useAppStore();
  const [tab, setTab] = useState<'models' | 'bridge' | 'traces'>('models');

  const [presets, setPresets] = useState<ModelPreset[]>([]);
  const [profiles, setProfiles] = useState<ModelProfile[]>([]);
  const [formName, setFormName] = useState('');
  const [formProvider, setFormProvider] = useState('deepseek');
  const [formRole, setFormRole] = useState('reasoning');
  const [formBaseUrl, setFormBaseUrl] = useState('https://api.deepseek.com/v1');
  const [formModelId, setFormModelId] = useState('deepseek-chat');
  const [formKey, setFormKey] = useState('');
  const [formVision, setFormVision] = useState(false);
  const [formVideo, setFormVideo] = useState(false);
  const [testingId, setTestingId] = useState<string | null>(null);

  const [bridge, setBridge] = useState<AgentBridgeConfig | null>(null);
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [selectedSkill, setSelectedSkill] = useState<SkillItem | null>(null);
  const [traces, setTraces] = useState<AgentTrace[]>([]);

  const loadData = useCallback(async () => {
    const [pr, pf, st, br, sk, tr] = await Promise.all([
      api.getModelPresets(),
      api.listModels(),
      api.getRoutingStatus(),
      api.getAgentBridgeConfig(),
      api.listSkills(),
      api.listTraces(),
    ]);
    setPresets(pr);
    setProfiles(pf);
    setRouting(st);
    setBridge(br);
    setSkills(sk);
    setSelectedSkill((prev) => prev || sk[0] || null);
    setTraces(tr);
  }, [setRouting]);

  useEffect(() => {
    loadData().catch((e) => notify(e.message, 'error'));
  }, [loadData, notify]);

  const applyPreset = (p: ModelPreset) => {
    setFormName(p.name);
    setFormProvider(p.provider_type);
    setFormRole(p.role);
    setFormBaseUrl(p.base_url);
    setFormModelId(p.model_id);
    setFormVision(p.supports_vision);
    setFormVideo(p.supports_video);
    notify(`已载入预设「${p.name}」，填入你的 API Key 即可保存`, 'info');
  };

  const handleSaveModel = async () => {
    if (!formName.trim() || !formBaseUrl.trim() || !formModelId.trim()) {
      return notify('请完整填写名称、基础地址与模型编号', 'error');
    }
    try {
      await api.createModel({
        name: formName.trim(),
        provider_type: formProvider,
        role: formRole,
        base_url: formBaseUrl.trim(),
        model_id: formModelId.trim(),
        api_key: formKey.trim() || null,
        supports_vision: formVision,
        supports_video: formVideo,
        is_active: true,
      });
      setFormKey('');
      notify('模型服务已保存（API Key 仅进系统安全凭据库，绝不写进数据库）', 'success');
      await loadData();
    } catch (e) {
      notify((e as Error).message, 'error');
    }
  };

  const handleTest = async (id: string) => {
    setTestingId(id);
    try {
      const r = await api.testModel(id);
      notify(`${r.ok ? '✅' : '❌'} ${r.message} (${r.latency_ms}ms)`, r.ok ? 'success' : 'error');
    } catch (e) {
      notify((e as Error).message, 'error');
    } finally {
      setTestingId(null);
    }
  };

  const copyText = async (txt: string, label: string) => {
    await navigator.clipboard.writeText(txt);
    notify(`已复制：${label}`, 'success');
  };

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* 唯一单层一体化顶栏 */}
      <StageHeader
        left={<h1 className="t-primary text-[16px] font-semibold tracking-[-0.02em]">设置与运行观测</h1>}
        right={
          <div className="apple-segmented flex shrink-0 items-center gap-1 text-xs font-medium">
            {[
              ['models', '国内/海外模型', KeyRound],
              ['bridge', '外部 Agent 接入', Plug],
              ['traces', `Trace 观测 (${traces.length})`, Activity],
            ].map(([k, label, Icon]) => {
              const Comp = Icon as typeof KeyRound;
              return (
                <button
                  key={k as string}
                  type="button"
                  data-active={tab === k}
                  onClick={() => setTab(k as typeof tab)}
                  className="apple-segment-btn flex items-center gap-1.5 px-3 py-1"
                >
                  <Comp className="h-3.5 w-3.5 shrink-0" />
                  <span>{label as string}</span>
                </button>
              );
            })}
          </div>
        }
      />

      <div className="flex-1 overflow-y-auto p-6">
        {/* TAB 1: 国内与海外多模型配置 */}
        {tab === 'models' && (
          <div className="mx-auto max-w-6xl space-y-5">
            {/* 自动能力路由状态横幅 */}
            <div className="apple-glass flex flex-wrap items-center justify-between gap-4 rounded-[20px] p-5">
              <div className="space-y-1">
                <div className="t-accent flex items-center gap-2 text-[14px] font-semibold">
                  <Cpu className="h-4 w-4" />
                  当前自动能力路由：{routing?.mode === 'unconfigured' ? '待配置模型' : routing?.mode || '待配置模型'}
                </div>
                <p className="t-secondary text-xs leading-relaxed">{routing?.notes?.join('；')}</p>
              </div>
              <div className="flex flex-wrap gap-2 text-[11px]">
                {Object.entries(routing?.slots || {}).map(([slot, val]) => (
                  <span
                    key={slot}
                    className={`rounded-full px-3 py-1 font-mono ${
                      val ? 'badge-success font-medium' : 'apple-inset t-tertiary'
                    }`}
                  >
                    {slot}: {val || '未配置'}
                  </span>
                ))}
              </div>
            </div>

            {/* 一键预设 */}
            <div>
              <h2 className="t-secondary mb-2.5 text-xs font-semibold">
                一键载入主流服务商预设（推荐国产黄金组合：通义千问视觉 + DeepSeek 推理）
              </h2>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
                {presets.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => applyPreset(p)}
                    className="apple-glass rounded-[16px] p-4 text-left transition-all hover:-translate-y-0.5 hover:border-[var(--accent-border)]"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="t-primary text-[13px] font-semibold">{p.name}</span>
                      <span className="badge-accent rounded-full px-2 py-0.5 font-mono text-[10px]">{p.role}</span>
                    </div>
                    <p className="t-secondary mt-1.5 text-[11.5px] leading-relaxed">{p.hint}</p>
                  </button>
                ))}
              </div>
            </div>

            {/* 表单与已保存列表 */}
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
              <div className="apple-glass space-y-3 rounded-[20px] p-5 text-xs lg:col-span-5">
                <div className="flex items-center justify-between">
                  <h3 className="t-primary text-[14px] font-semibold">新增 / 激活模型服务</h3>
                  <span className="badge-success flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px]">
                    <Shield className="h-3 w-3" /> 系统凭据安全存储
                  </span>
                </div>
                <input
                  value={formName}
                  onChange={(e) => setFormName(e.target.value)}
                  placeholder="显示名称，如：DeepSeek-V3 导演大脑"
                  className="apple-input w-full rounded-[10px] px-3 py-2"
                />
                <div className="grid grid-cols-2 gap-2.5">
                  <select value={formProvider} onChange={(e) => setFormProvider(e.target.value)} className="apple-input rounded-[10px] px-3 py-2">
                    <option value="deepseek">DeepSeek</option>
                    <option value="qwen">阿里通义千问 (百炼)</option>
                    <option value="doubao">火山引擎豆包</option>
                    <option value="siliconflow">硅基流动</option>
                    <option value="gemini">Google Gemini</option>
                    <option value="openai_compat">其他 OpenAI 兼容</option>
                  </select>
                  <select value={formRole} onChange={(e) => setFormRole(e.target.value)} className="apple-input rounded-[10px] px-3 py-2">
                    <option value="reasoning">reasoning（强推理大脑）</option>
                    <option value="vision">vision（视觉场记眼睛）</option>
                    <option value="asr">asr（云端语音转字幕）</option>
                    <option value="embedding">embedding（RAG 向量）</option>
                    <option value="multimodal">multimodal（原生视频多模态）</option>
                  </select>
                </div>
                <input
                  value={formBaseUrl}
                  onChange={(e) => setFormBaseUrl(e.target.value)}
                  placeholder="API Base URL（例如 https://api.deepseek.com/v1）"
                  className="apple-input w-full rounded-[10px] px-3 py-2 font-mono"
                />
                <input
                  value={formModelId}
                  onChange={(e) => setFormModelId(e.target.value)}
                  placeholder="模型编号（例如 deepseek-chat / qwen-vl-plus）"
                  className="apple-input w-full rounded-[10px] px-3 py-2 font-mono"
                />
                <input
                  type="password"
                  value={formKey}
                  onChange={(e) => setFormKey(e.target.value)}
                  placeholder="粘贴你的 API Key（绝不落盘到数据库或日志）"
                  className="apple-input w-full rounded-[10px] px-3 py-2 font-mono"
                />
                <div className="t-secondary flex items-center gap-4 pt-0.5 text-[11.5px]">
                  <label className="flex cursor-pointer items-center gap-1.5">
                    <input type="checkbox" checked={formVision} onChange={(e) => setFormVision(e.target.checked)} />
                    支持图像输入
                  </label>
                  <label className="flex cursor-pointer items-center gap-1.5">
                    <input type="checkbox" checked={formVideo} onChange={(e) => setFormVideo(e.target.checked)} />
                    支持原生视频
                  </label>
                </div>
                <button
                  onClick={handleSaveModel}
                  className="apple-btn-primary w-full rounded-full py-2.5 text-xs font-semibold"
                >
                  保存并激活此角色
                </button>
              </div>

              <div className="apple-glass space-y-3 rounded-[20px] p-5 lg:col-span-7">
                <h3 className="t-primary text-[14px] font-semibold">已保存的模型配置 ({profiles.length})</h3>
                {profiles.length === 0 ? (
                  <div className="t-tertiary py-12 text-center text-xs leading-relaxed">
                    尚未配置任何模型 API Key。
                    <br />
                    点击上方服务商预设并填入你的国内 Key 即可启用内置 AI 对话与视频分析；或切到「外部 Agent 接入」挂载 MCP。
                  </div>
                ) : (
                  profiles.map((pf) => (
                    <div key={pf.id} className="apple-inset flex flex-wrap items-center justify-between gap-2 rounded-[14px] p-3.5 text-xs">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="t-primary font-semibold">{pf.name}</span>
                          <span className="badge-accent rounded-full px-2 py-0.5 font-mono text-[10px]">{pf.role}</span>
                          {pf.is_active && (
                            <span className="badge-success rounded-full px-2 py-0.5 text-[10px] font-medium">当前激活</span>
                          )}
                        </div>
                        <div className="t-secondary font-mono text-[11px]">
                          {pf.model_id} · {pf.base_url}
                        </div>
                        <div className="t-tertiary text-[11px]">
                          凭据：{pf.has_api_key ? `已安全保存 (${pf.masked_key})` : '未填写 Key'}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          disabled={testingId === pf.id}
                          onClick={() => handleTest(pf.id)}
                          className="apple-btn-glass rounded-full px-3 py-1 text-[11px] font-medium"
                        >
                          {testingId === pf.id ? '测试中...' : '测试连通'}
                        </button>
                        <button
                          onClick={async () => {
                            await api.deleteModel(pf.id);
                            notify('已删除配置并清除凭据', 'info');
                            loadData();
                          }}
                          className="t-tertiary rounded-full p-1.5 transition hover:bg-[var(--danger-soft)] hover:text-[var(--danger-text)]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: Antigravity / Codex 外部接入 & Skills & 抖音 CLI */}
        {tab === 'bridge' && bridge && (
          <div className="mx-auto max-w-6xl space-y-5 text-xs">
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
              {/* 方式 1：MCP Server */}
              <div className="apple-glass space-y-3.5 rounded-[20px] p-5">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="t-primary flex items-center gap-2 text-[14.5px] font-semibold">
                    <Plug className="t-accent h-4 w-4" />
                    方式 1（推荐）：一键接入 FastMCP Server
                  </h3>
                  <button
                    onClick={() => copyText(JSON.stringify(bridge.mcp_http_config, null, 2), 'Streamable HTTP MCP 配置')}
                    className="apple-btn-primary flex items-center gap-1 rounded-full px-3 py-1.5 text-[11px] font-medium"
                  >
                    <Copy className="h-3 w-3" /> 复制 HTTP MCP
                  </button>
                </div>
                <p className="t-secondary leading-relaxed">
                  把下面 JSON 粘贴到 Antigravity / Codex / Claude Code 的 MCP 设置中，
                  <strong className="t-primary">完全不需要打开工作台源码</strong>，AI 即可直接调用 10 个短视频业务工具并把结果写回可视化界面：
                </p>
                <pre className="apple-code overflow-x-auto rounded-[12px] p-3.5 font-mono text-[11.5px] leading-relaxed">
                  {JSON.stringify(bridge.mcp_http_config, null, 2)}
                </pre>
                <div className="t-secondary flex items-center justify-between pt-1 text-[11px]">
                  <span>如需本地 stdio 模式（免常驻端口）：</span>
                  <button
                    onClick={() => copyText(JSON.stringify(bridge.mcp_stdio_config, null, 2), 'stdio MCP 配置')}
                    className="t-accent font-medium hover:underline"
                  >
                    复制 stdio JSON
                  </button>
                </div>
              </div>

              {/* 方式 2：零配置一句话咒语 + 抖音 CLI */}
              <div className="apple-glass flex flex-col justify-between gap-4 rounded-[20px] p-5">
                <div className="space-y-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="t-primary flex items-center gap-2 text-[14.5px] font-semibold">
                      <Terminal className="t-warning h-4 w-4" />
                      方式 2：零配置「一句话启动咒语」
                    </h3>
                    <button
                      onClick={() => copyText(bridge.quick_prompt, '外部 Agent 启动咒语')}
                      className="apple-btn-glass flex items-center gap-1 rounded-full px-3 py-1.5 text-[11px] font-medium"
                    >
                      <Copy className="h-3 w-3" /> 复制发给 AI
                    </button>
                  </div>
                  <p className="t-secondary leading-relaxed">
                    不想配 MCP？把下面这段话直接发给 Antigravity 或 Codex，它会自动读取{' '}
                    <code className="t-accent font-mono font-medium">/skill.md</code> 说明书并理解如何调用工作台：
                  </p>
                  <div className="apple-inset t-primary rounded-[12px] p-3.5 text-[12.5px] leading-[1.65]">
                    {bridge.quick_prompt}
                  </div>
                </div>

                {/* 抖音官方 CLI 状态卡 */}
                <div className="apple-inset flex items-center justify-between gap-3 rounded-[14px] p-3.5">
                  <div className="min-w-0">
                    <div className="t-primary font-semibold">
                      抖音官方 CLI (`douyin-open-cli`)：{bridge.douyin_cli.installed ? '已就绪' : '未安装（可选）'}
                    </div>
                    <p className="t-secondary mt-1 text-[11.5px] leading-relaxed">{bridge.douyin_cli.message}</p>
                  </div>
                  <button
                    onClick={async () => {
                      const r = await api.syncDouyinCli();
                      notify(r.message, r.ok ? 'success' : 'info');
                    }}
                    className="apple-btn-glass shrink-0 rounded-full px-3.5 py-1.5 text-[11px] font-medium"
                  >
                    尝试同步
                  </button>
                </div>
              </div>
            </div>

            {/* 内外通用 Skill 查阅器 */}
            <div className="apple-glass grid grid-cols-12 gap-5 rounded-[20px] p-5">
              <div className="col-span-12 space-y-2.5 md:col-span-4">
                <h3 className="t-primary flex items-center gap-2 text-[14.5px] font-semibold">
                  <BookOpen className="t-accent h-4 w-4" />
                  内外通用领域 Skills ({skills.length})
                </h3>
                <p className="t-secondary text-[11.5px] leading-relaxed">
                  同一份 SKILL.md 同时驱动内置 LangGraph 引擎与外部 Antigravity / Codex。
                </p>
                <div className="space-y-2 pt-1">
                  {skills.map((s) => {
                    const active = selectedSkill?.id === s.id;
                    return (
                      <button
                        key={s.id}
                        type="button"
                        onClick={() => setSelectedSkill(s)}
                        className={`w-full rounded-[12px] p-3 text-left transition ${
                          active ? 'badge-accent !whitespace-normal' : 'apple-inset t-primary hover:border-[var(--border-strong)]'
                        }`}
                      >
                        <div className="font-mono text-xs font-semibold">{s.id}</div>
                        <div className={`mt-1 line-clamp-2 text-[11px] leading-relaxed ${active ? 'opacity-90' : 't-secondary'}`}>
                          {s.description}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
              <div className="col-span-12 md:col-span-8">
                {selectedSkill && (
                  <pre className="apple-code max-h-[420px] overflow-y-auto rounded-[14px] p-4 font-mono text-[12px] leading-[1.7] whitespace-pre-wrap">
                    {selectedSkill.content}
                    {selectedSkill.rubric ? `\n\n==================== RUBRIC ====================\n\n${selectedSkill.rubric}` : ''}
                  </pre>
                )}
              </div>
            </div>
          </div>
        )}

        {/* TAB 3: Agent 全链路可观测 Trace */}
        {tab === 'traces' && (
          <div className="mx-auto max-w-6xl space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="t-primary text-[15px] font-semibold">LangGraph 工作流全链路 Trace（耗时 · Token · 成本 · Critic 反思）</h2>
              <button onClick={() => loadData()} className="apple-btn-glass flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-medium">
                <RefreshCw className="h-3.5 w-3.5" /> 刷新记录
              </button>
            </div>

            {traces.length === 0 ? (
              <div className="apple-glass t-tertiary rounded-[20px] py-16 text-center text-xs">
                还没有执行记录，去「视听拉片台」点一次「一键 AI 拉片」即可在这里看到完整节点级 Trace 观测。
              </div>
            ) : (
              traces.map((tr) => (
                <div key={tr.id} className="apple-glass space-y-3.5 rounded-[20px] p-5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <CheckCircle2 className={`h-4 w-4 ${tr.status === 'completed' ? 't-success' : 't-danger'}`} />
                      <span className="t-primary font-mono text-[13px] font-semibold">{tr.workflow_name}</span>
                      <span className="badge-accent rounded-full px-2.5 py-0.5 font-mono text-[10px]">{tr.route_mode}</span>
                      <span className="t-secondary">Critic 重试 {tr.critic_retries} 次</span>
                    </div>
                    <div className="t-secondary tabular-nums flex items-center gap-4 font-mono text-[11px]">
                      <span>总耗时 {tr.total_duration_ms}ms</span>
                      <span>
                        Tokens {tr.total_input_tokens} / {tr.total_output_tokens}
                      </span>
                      <span className="t-success font-semibold">估算成本 ¥{tr.estimated_cost_cny.toFixed(4)}</span>
                    </div>
                  </div>

                  <div className="space-y-2">
                    {tr.steps.map((st, idx) => {
                      const ratio = tr.total_duration_ms > 0 ? Math.max(5, (st.duration_ms / tr.total_duration_ms) * 100) : 20;
                      return (
                        <div key={idx} className="apple-inset grid grid-cols-12 items-center gap-3 rounded-[12px] px-3.5 py-2.5">
                          <div className="t-primary col-span-3 truncate font-medium">{st.label}</div>
                          <div className="t-accent col-span-2 truncate font-mono text-[10.5px]">{st.model || '-'}</div>
                          <div className="col-span-2">
                            <div className="h-1.5 overflow-hidden rounded-full bg-[var(--border-hairline)]">
                              <div className="h-full rounded-full bg-[var(--accent)]" style={{ width: `${Math.min(100, ratio)}%` }} />
                            </div>
                            <div className="t-tertiary tabular-nums mt-1 font-mono text-[10px]">{st.duration_ms}ms</div>
                          </div>
                          <div className="t-secondary col-span-5 truncate text-[11.5px]" title={st.summary}>
                            {st.summary}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}
