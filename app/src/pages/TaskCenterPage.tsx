import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Plus, ClipboardList, X, AlertTriangle, CheckCircle2, Clock, Loader2,
  Ticket, Upload, ShoppingBag, ArrowRight,
} from 'lucide-react';
import type { Store } from '@/hooks/useStore';
import { pkgApi } from '@/lib/api';
import { useBatchTasks, useActivationCodes, getCode, remaining, validateCode } from '@/lib/packageMock';
import { findSubItem } from '@/data/mockData';
import type { ActivationCode, BatchStatus, BatchTask } from '@/types';

interface Props { store: Store; }

const STATUS_META: Record<BatchStatus, { label: string; cls: string; icon: typeof Clock; spin?: boolean }> = {
  pending: { label: '待上传数据', cls: 'text-slate-500 bg-slate-100', icon: Upload },
  ingesting: { label: '待跑批', cls: 'text-blue-600 bg-blue-50', icon: Clock },
  running: { label: '跑批中', cls: 'text-blue-600 bg-blue-50', icon: Loader2, spin: true },
  completed: { label: '已完成', cls: 'text-emerald-600 bg-emerald-50', icon: CheckCircle2 },
  failed: { label: '失败', cls: 'text-rose-600 bg-rose-50', icon: AlertTriangle },
};

export default function TaskCenterPage({ store }: Props) {
  const navigate = useNavigate();
  const tasks = useBatchTasks();
  useActivationCodes(); // 订阅：扣份后份数即时刷新

  // 按激活码去重分组（同码多任务归一组）
  const groups = useMemo(() => {
    const m = new Map<string, BatchTask[]>();
    for (const t of tasks) { const a = m.get(t.code); if (a) a.push(t); else m.set(t.code, [t]); }
    const entries = [...m.entries()].map(([code, ts]) => ({ code, tasks: ts.slice().sort((a, b) => b.createdAt.localeCompare(a.createdAt)) }));
    entries.sort((a, b) => b.tasks[0].createdAt.localeCompare(a.tasks[0].createdAt));
    return entries;
  }, [tasks]);

  const [showNew, setShowNew] = useState(false);

  return (
    <div className="pt-20 pb-16 px-6 max-w-5xl mx-auto">
      <div className="flex items-center justify-between mb-6">
        <div>
          <div className="flex items-center gap-2">
            <ClipboardList className="w-5 h-5 text-blue-500" />
            <h1 className="text-xl font-bold text-slate-800">任务中心</h1>
          </div>
          <p className="text-slate-500 text-sm mt-0.5">输入激活码 → 上传病案 → 按套餐细项批量审核</p>
        </div>
        <button onClick={() => setShowNew(true)}
          className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700">
          <Plus className="w-4 h-4" /> 新建任务
        </button>
      </div>

      {tasks.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 p-12 text-center text-slate-400 text-sm">
          还没有任务，点「新建任务」输入激活码开始审核
        </div>
      ) : (
        <div className="space-y-4">
          {groups.map((g) => <CodeGroup key={g.code} code={g.code} tasks={g.tasks} onOpen={(id) => navigate(`/task/${id}`)} />)}
        </div>
      )}

      {showNew && <NewTaskModal store={store} onClose={() => setShowNew(false)} onCreated={(id) => navigate(`/task/${id}`)} />}
    </div>
  );
}

function CodeGroup({ code, tasks, onOpen }: { code: string; tasks: BatchTask[]; onOpen: (id: string) => void }) {
  const ac = getCode(code);
  return (
    <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
      <div className="flex items-center gap-2.5 px-4 py-2.5 bg-slate-50 border-b border-slate-100">
        <Ticket className="w-4 h-4 text-blue-500 shrink-0" />
        <code className="text-sm font-bold tracking-wider text-slate-700">{code}</code>
        {ac && <span className="text-xs px-1.5 py-0.5 rounded bg-white text-slate-500 border border-slate-100">{ac.packageName}</span>}
        <span className="ml-auto text-xs text-slate-400 tabular-nums">
          {ac ? `剩 ${remaining(ac)}/${ac.quotaTotal} 份 · ` : ''}{tasks.length} 个任务
        </span>
      </div>
      <div className="divide-y divide-slate-50">
        {tasks.map((t) => {
          const sm = STATUS_META[t.status];
          const conf = t.cases.reduce((a, c) => a + c.violationCount, 0);
          return (
            <button key={t.id} onClick={() => onOpen(t.id)}
              className="w-full text-left px-4 py-3 hover:bg-blue-50/40 transition-colors flex items-center gap-4">
              <div className="flex-1 min-w-0">
                <div className="font-medium text-slate-800 truncate">{t.name}</div>
                <div className="text-xs text-slate-400 mt-0.5">
                  {t.patientCount > 0 ? `${t.patientCount} 病案` : '未上传'} · {new Date(t.createdAt).toLocaleString('zh-CN')}
                </div>
              </div>
              {t.status === 'completed' && conf > 0 && (
                <span className="px-2 py-0.5 rounded-full bg-rose-50 text-rose-600 text-xs">疑点 {conf}</span>
              )}
              <span className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium ${sm.cls}`}>
                <sm.icon className={`w-3.5 h-3.5 ${sm.spin ? 'animate-spin' : ''}`} /> {sm.label}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function NewTaskModal({ store, onClose, onCreated }: { store: Store; onClose: () => void; onCreated: (id: string) => void }) {
  const navigate = useNavigate();
  const codes = useActivationCodes();
  const available = useMemo(() => codes.filter((c) => validateCode(c.code).ok), [codes]);

  const [selected, setSelected] = useState<ActivationCode | null>(available[0] ?? null);
  const [name, setName] = useState(available[0] ? `${available[0].packageName} 审核任务` : '');
  const [manual, setManual] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const pick = (c: ActivationCode) => {
    setSelected(c); setManual(''); setError('');
    if (!name.trim()) setName(`${c.packageName} 审核任务`);
  };

  const checkManual = async () => {
    setError('');
    if (!manual.trim()) { setError('请输入激活码'); return; }
    setBusy(true);
    const res = await pkgApi.validateActivationCode(manual);
    setBusy(false);
    if (res.ok) pick(res.code); else setError(res.reason);
  };

  const create = async () => {
    if (!selected) { setError('请选择或输入激活码'); return; }
    setBusy(true);
    const task = await pkgApi.createBatchTask(selected, name.trim() || `${selected.packageName} 审核任务`);
    onCreated(task.id);
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-2xl w-full max-w-lg max-h-[88vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-100">
          <h3 className="font-bold text-slate-800">新建审核任务</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-600"><X className="w-5 h-5" /></button>
        </div>
        <div className="p-6 space-y-5">
          {/* 任务名称 */}
          <div>
            <label className="block text-sm font-medium text-slate-600 mb-2">任务名称</label>
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="如：2026年6月病案抽查"
              className="w-full input-blue px-3 py-2.5 text-sm" />
          </div>

          {/* 激活码：点选账户下可用码 */}
          <div>
            <label className="block text-sm font-medium text-slate-600 mb-2">选择激活码（任务将继承其套餐细项与剩余份数）</label>
            {available.length > 0 ? (
              <div className="space-y-2">
                {available.map((c) => (
                  <button key={c.code} onClick={() => pick(c)}
                    className={`w-full text-left rounded-lg border p-3 transition-all ${
                      selected?.code === c.code ? 'border-blue-400 bg-blue-50' : 'border-slate-200 hover:bg-slate-50'
                    }`}>
                    <div className="flex items-center gap-2">
                      <Ticket className={`w-4 h-4 shrink-0 ${selected?.code === c.code ? 'text-blue-500' : 'text-slate-400'}`} />
                      <code className="text-sm font-bold tracking-wider text-slate-700">{c.code}</code>
                      <span className="text-[11px] px-1.5 py-0.5 rounded bg-white text-slate-500 border border-slate-100">{c.packageName}</span>
                      <span className="ml-auto text-sm font-medium text-emerald-600 tabular-nums">剩 {remaining(c)} 份</span>
                    </div>
                  </button>
                ))}
              </div>
            ) : (
              <div className="text-sm text-slate-400 rounded-lg border border-dashed border-slate-200 p-4 text-center">
                账户下暂无可用激活码（需有余份且未过期）
              </div>
            )}

            {/* 手动输入兜底 */}
            <details className="mt-2.5">
              <summary className="text-xs text-slate-400 cursor-pointer select-none hover:text-slate-600">或手动输入激活码</summary>
              <div className="flex gap-2 mt-2">
                <input value={manual} onChange={(e) => setManual(e.target.value)} placeholder="AUTH-XXXXXXXX"
                  className="flex-1 input-blue px-3 py-2 text-sm tracking-wider" />
                <button onClick={checkManual} disabled={busy}
                  className="px-4 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50 disabled:opacity-60">校验</button>
              </div>
            </details>
          </div>

          {error && (
            <div className="rounded-lg bg-rose-50 border border-rose-100 p-3 text-sm text-rose-600 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
              <div>
                {error}
                {error.includes('购买') && (
                  <button onClick={() => { onClose(); navigate('/store'); }} className="ml-2 text-blue-600 underline">去商城</button>
                )}
              </div>
            </div>
          )}

          {/* 已选码细项预览 */}
          {selected && (
            <div className="rounded-lg bg-emerald-50 border border-emerald-100 p-3">
              <div className="flex items-center gap-2 text-emerald-700 text-sm font-medium mb-2">
                <CheckCircle2 className="w-4 h-4" /> 已选 {selected.code} · 继承 {selected.subItemIds.length} 个细项 · 剩 {remaining(selected)} 份
              </div>
              <div className="flex flex-wrap gap-1.5">
                {selected.subItemIds.map((id) => {
                  const s = findSubItem(id);
                  return s ? <span key={id} className="text-[11px] px-1.5 py-0.5 rounded bg-white text-slate-500 border border-slate-200">{s.name}</span> : null;
                })}
              </div>
            </div>
          )}
        </div>
        <div className="px-6 py-4 border-t border-slate-100 flex justify-between items-center">
          <button onClick={() => { onClose(); navigate('/store'); }} className="text-sm text-slate-400 hover:text-slate-600 flex items-center gap-1">
            <ShoppingBag className="w-3.5 h-3.5" /> 没有激活码？去商城
          </button>
          <button onClick={create} disabled={!selected || busy || !store.principal}
            className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-40 flex items-center gap-1.5">
            创建并上传数据 <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
