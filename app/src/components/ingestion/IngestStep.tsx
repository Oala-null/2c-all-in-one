import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, Database, Loader2, CheckCircle2, AlertTriangle, Users, ShieldCheck, Info } from 'lucide-react';
import { api, ApiError } from '@/lib/api';
import type { StepProps } from '@/pages/IngestionWizardPage';
import type { IngestSummary } from '@/types/ingestion';

export default function IngestStep({ dataset, spokes, reload, goStep }: StepProps) {
  const navigate = useNavigate();
  const [summary, setSummary] = useState<IngestSummary | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');

  const spokeName = (k: string) => spokes.find((s) => s.key === k)?.name ?? k;
  const done = summary !== null || dataset.status === 'ingested';
  const rowCounts = summary?.row_counts ?? dataset.row_counts;

  const ingest = async () => {
    setError('');
    setRunning(true);
    try {
      const res = await api.datasetIngest(dataset.id);
      setSummary(res);
      await reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '入库失败');
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-5">
      {!done ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center">
          {running ? (
            <div className="flex flex-col items-center gap-3 text-blue-500">
              <Loader2 className="w-8 h-8 animate-spin" />
              <div className="text-sm text-slate-600">正在转换、归一并写入数据库…</div>
            </div>
          ) : (
            <>
              <Database className="w-8 h-8 mx-auto mb-3 text-slate-300" />
              <p className="text-sm text-slate-500 mb-4">两道闸校验（必填齐 + 预检非🔴）通过后，转换数据并写入平台</p>
              <button onClick={ingest}
                className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700">
                <Database className="w-4 h-4" /> 载入数据
              </button>
            </>
          )}
          {error && (
            <div className="mt-4 flex items-center justify-center gap-2 text-rose-500 text-sm">
              <AlertTriangle className="w-4 h-4" />{error}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-5">
            <div className="flex items-center gap-2 text-emerald-700 font-semibold">
              <CheckCircle2 className="w-5 h-5" /> 入库完成
            </div>
            <div className="flex items-center gap-4 mt-3 text-sm text-emerald-700">
              {summary && (
                <span className="flex items-center gap-1.5"><Users className="w-4 h-4" />{summary.patient_count} 个病案</span>
              )}
            </div>
            <div className="flex flex-wrap gap-2 mt-3">
              {Object.entries(rowCounts).map(([k, v]) => (
                <span key={k} className="text-xs bg-white/70 text-emerald-700 rounded-full px-2.5 py-1">
                  {spokeName(k)} {v} 行
                </span>
              ))}
            </div>
          </div>

          {summary?.materialize?.note && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-700 flex items-start gap-2">
              <Info className="w-4 h-4 shrink-0 mt-0.5" /> {summary.materialize.note}
            </div>
          )}

          <div className="rounded-xl border border-slate-200 bg-white p-5 flex items-center justify-between">
            <div>
              <div className="text-sm font-medium text-slate-700 flex items-center gap-1.5">
                <ShieldCheck className="w-4 h-4 text-blue-500" /> 病案已就绪，可用于审核
              </div>
              <div className="text-xs text-slate-400 mt-0.5">在任务中心新建任务即可在病案列表选到这些病案</div>
            </div>
            <button onClick={() => navigate('/')}
              className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700">
              去审核
            </button>
          </div>
        </div>
      )}

      {!done && (
        <div className="flex justify-start">
          <button onClick={() => goStep('preflight')} className="flex items-center gap-1.5 px-4 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50">
            <ArrowLeft className="w-4 h-4" /> 上一步
          </button>
        </div>
      )}
    </div>
  );
}
