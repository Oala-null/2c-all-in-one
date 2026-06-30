import { useMemo, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  ArrowLeft, Upload, Cpu, ListChecks, BarChart3, Ticket, CheckCircle2, Play,
} from 'lucide-react';
import type { Store } from '@/hooks/useStore';
import { pkgApi } from '@/lib/api';
import { useBatchTasks, useActivationCodes, getCode, remaining, updateTask } from '@/lib/packageMock';
import { findSubItem } from '@/data/mockData';
import type { BatchTask } from '@/types';
import IngestPanel from '@/components/package/IngestPanel';
import RunProgress from '@/components/package/RunProgress';
import ResultsTab from '@/components/package/ResultsTab';
import BatchStatsTab from '@/components/package/BatchStatsTab';
import type { BatchStatus } from '@/types';

interface Props { store: Store; }
type TabKey = 'ingest' | 'run' | 'results' | 'stats';

const TABS: { key: TabKey; label: string; icon: typeof Upload }[] = [
  { key: 'ingest', label: '数据上传', icon: Upload },
  { key: 'run', label: '跑批进度', icon: Cpu },
  { key: 'results', label: '病案结果', icon: ListChecks },
  { key: 'stats', label: '批次统计', icon: BarChart3 },
];

function defaultTab(status: BatchStatus): TabKey {
  if (status === 'pending') return 'ingest';
  if (status === 'ingesting') return 'run';
  if (status === 'running') return 'run';
  return 'results';
}

export default function TaskDetailPage(_props: Props) {
  const { id = '' } = useParams();
  const navigate = useNavigate();
  const tasks = useBatchTasks();
  useActivationCodes(); // 订阅：扣份后份数即时刷新
  const task = tasks.find((t) => t.id === id) ?? null;
  const [tabOverride, setTabOverride] = useState<TabKey | null>(null);

  const code = task ? getCode(task.code) : null;
  const rem = code ? remaining(code) : 0;

  const availableTabs = useMemo(() => {
    if (!task) return [];
    return TABS.filter((t) => {
      if (t.key === 'ingest' || t.key === 'run') return true;
      return task.status === 'completed'; // results/stats 仅完成后
    });
  }, [task]);

  if (!task) return <div className="pt-24 text-center text-slate-400">任务不存在</div>;
  const tab: TabKey = tabOverride && availableTabs.some((t) => t.key === tabOverride) ? tabOverride : defaultTab(task.status);

  const onIngested = async (p: number) => { await pkgApi.markIngested(task.id, p); setTabOverride('run'); };
  const startRun = () => updateTask(task.id, { status: 'running' });
  const onRunComplete = async () => { await pkgApi.runBatch(task.id); setTabOverride('results'); };

  return (
    <div className="pt-20 pb-16 px-6 max-w-5xl mx-auto">
      <button onClick={() => navigate('/')} className="flex items-center gap-1.5 text-slate-500 text-sm mb-5 hover:text-slate-700">
        <ArrowLeft className="w-4 h-4" /> 返回任务中心
      </button>

      <div className="flex items-start justify-between mb-5">
        <div>
          <h1 className="text-xl font-bold text-slate-800">{task.name}</h1>
          <p className="text-sm text-slate-400 mt-0.5 flex items-center gap-1.5">
            <Ticket className="w-3.5 h-3.5" />{task.code} · {task.subItemIds.length} 个细项 · 剩余 {rem} 份
          </p>
        </div>
      </div>

      {/* 阶段 Tab */}
      <div className="flex gap-1 mb-6 border-b border-slate-200">
        {availableTabs.map((t) => (
          <button key={t.key} onClick={() => setTabOverride(t.key)}
            className={`flex items-center gap-1.5 px-4 py-2 text-sm font-medium -mb-px border-b-2 transition-all ${
              tab === t.key ? 'border-blue-500 text-blue-600' : 'border-transparent text-slate-500 hover:text-slate-700'
            }`}>
            <t.icon className="w-4 h-4" /> {t.label}
          </button>
        ))}
      </div>

      {/* 数据上传 */}
      {tab === 'ingest' && (
        task.status === 'pending'
          ? <IngestPanel remaining={rem} onIngested={onIngested} onGotoStore={() => navigate('/store')} />
          : <IngestedSummary task={task} />
      )}

      {/* 跑批 */}
      {tab === 'run' && (
        task.status === 'ingesting' ? (
          <div className="rounded-xl border border-slate-200 bg-white p-8 text-center">
            <CheckCircle2 className="w-12 h-12 text-emerald-500 mx-auto mb-3" />
            <h3 className="font-semibold text-slate-800 mb-1">数据已入库</h3>
            <p className="text-slate-500 text-sm mb-5">{task.patientCount} 个患者就绪 · 剩余 {rem} 份 · 跑完按成功患者数扣份</p>
            <button onClick={startRun} className="inline-flex items-center gap-1.5 px-6 py-2.5 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700">
              <Play className="w-4 h-4" /> 开始跑批
            </button>
          </div>
        ) : task.status === 'running' ? (
          <RunProgress subItemIds={task.subItemIds} patientCount={task.patientCount} onComplete={onRunComplete} />
        ) : (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-6 text-center">
            <CheckCircle2 className="w-10 h-10 text-emerald-500 mx-auto mb-2" />
            <p className="text-slate-700 font-medium">跑批完成</p>
            <p className="text-slate-500 text-sm">{task.cases.length} 个患者审核完成 · 已扣 {task.cases.length} 份</p>
          </div>
        )
      )}

      {tab === 'results' && <ResultsTab task={task} />}
      {tab === 'stats' && <BatchStatsTab task={task} onGotoStore={() => navigate('/store')} />}
    </div>
  );
}

function IngestedSummary({ task }: { task: BatchTask }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5">
      <div className="flex items-center gap-2 mb-3">
        <CheckCircle2 className="w-5 h-5 text-emerald-500" />
        <h3 className="font-semibold text-slate-800">数据已入库</h3>
        <span className="text-xs text-slate-400 ml-auto">{task.patientCount} 个患者</span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {task.subItemIds.map((id) => {
          const s = findSubItem(id);
          return s ? <span key={id} className="text-[11px] px-1.5 py-0.5 rounded bg-slate-50 text-slate-500 border border-slate-100">{s.name}</span> : null;
        })}
      </div>
    </div>
  );
}
