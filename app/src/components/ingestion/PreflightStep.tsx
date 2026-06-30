import { useState } from 'react';
import { ArrowRight, ArrowLeft, Loader2, ShieldCheck, Calendar, X, AlertTriangle } from 'lucide-react';
import { api } from '@/lib/api';
import type { StepProps } from '@/pages/IngestionWizardPage';
import type { DateAmbiguity, PreflightReport } from '@/types/ingestion';

const OVERALL: Record<string, { label: string; cls: string }> = {
  green: { label: '🟢 可靠', cls: 'text-emerald-700 bg-emerald-50 border-emerald-200' },
  yellow: { label: '🟡 部分匹配可继续', cls: 'text-amber-700 bg-amber-50 border-amber-200' },
  red: { label: '🔴 键几乎不交，请检查映射', cls: 'text-rose-700 bg-rose-50 border-rose-200' },
};

export default function PreflightStep({ dataset, spokes, mappings, reloadMappings, goStep }: StepProps) {
  const [report, setReport] = useState<PreflightReport | null>(dataset.preflight);
  const [running, setRunning] = useState(false);
  const [ambiguities, setAmbiguities] = useState<DateAmbiguity[] | null>(null);
  const [showDates, setShowDates] = useState(false);

  const spokeName = (k: string) => spokes.find((s) => s.key === k)?.name ?? k;

  const runPreflight = async () => {
    setRunning(true);
    try { setReport(await api.datasetPreflight(dataset.id)); }
    finally { setRunning(false); }
  };

  const openDates = async () => {
    const amb = await api.datasetDateAmbiguities(dataset.id);
    setAmbiguities(amb);
    setShowDates(true);
  };

  const overall = report ? OVERALL[report.overall] ?? OVERALL.yellow : null;
  const blocked = report?.overall === 'red';

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-3">
        <button onClick={runPreflight} disabled={running}
          className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-60">
          {running ? <Loader2 className="w-4 h-4 animate-spin" /> : <ShieldCheck className="w-4 h-4" />}
          运行连接预检
        </button>
        <button onClick={openDates}
          className="flex items-center gap-1.5 px-4 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50">
          <Calendar className="w-4 h-4" /> 确认日期格式
        </button>
      </div>

      {!report ? (
        <div className="rounded-xl border border-dashed border-slate-300 p-10 text-center text-slate-400 text-sm">
          点「运行连接预检」检查各表患者键能否对上
        </div>
      ) : (
        <div className="space-y-4">
          <div className={`rounded-xl border p-4 ${overall?.cls}`}>
            <div className="font-semibold">{overall?.label}</div>
            {report.keys && (
              <div className="text-sm mt-1 opacity-90">
                以「{spokeName(report.keys.primary)}」{report.keys.total} 个患者为基准，
                全表命中 {report.keys.hit}（{Math.round(report.keys.coverage * 100)}%）
              </div>
            )}
          </div>

          {report.fatal_errors && report.fatal_errors.length > 0 && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
              <div className="flex items-center gap-1.5 font-medium mb-1"><AlertTriangle className="w-4 h-4" />必填/转换错误</div>
              <ul className="list-disc pl-5 space-y-0.5">{report.fatal_errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
            </div>
          )}

          {report.keys && Object.keys(report.keys.per_spoke).length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="text-sm font-medium text-slate-700 mb-2">各表患者键命中率</div>
              <div className="space-y-2">
                {Object.entries(report.keys.per_spoke).map(([k, v]) => (
                  <div key={k} className="flex items-center gap-3">
                    <span className="w-20 text-xs text-slate-500">{spokeName(k)}</span>
                    <div className="flex-1 h-2 rounded-full bg-slate-100 overflow-hidden">
                      <div className={`h-full ${v >= 0.9 ? 'bg-emerald-400' : v >= 0.1 ? 'bg-amber-400' : 'bg-rose-400'}`} style={{ width: `${v * 100}%` }} />
                    </div>
                    <span className="w-10 text-right text-xs tabular-nums text-slate-500">{Math.round(v * 100)}%</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {report.time_windows && report.time_windows.length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-white p-4 text-sm">
              <div className="font-medium text-slate-700 mb-2">时间窗口</div>
              {report.time_windows.map((w) => (
                <div key={w.spoke} className="text-slate-500 text-xs">{w.emoji} {w.name}：{w.note || '在住院期内'}</div>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="flex justify-between pt-2">
        <button onClick={() => goStep('map')} className="flex items-center gap-1.5 px-4 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50">
          <ArrowLeft className="w-4 h-4" /> 上一步
        </button>
        <button onClick={() => goStep('ingest')} disabled={!report || blocked}
          title={blocked ? '预检 🔴，请先修正映射' : ''}
          className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-50">
          下一步：一键入库 <ArrowRight className="w-4 h-4" />
        </button>
      </div>

      {showDates && ambiguities && (
        <DateModal ambiguities={ambiguities} spokeName={spokeName} mappings={mappings}
          datasetId={dataset.id} onClose={() => setShowDates(false)}
          onSaved={async () => { setShowDates(false); await reloadMappings(); await runPreflight(); }} />
      )}
    </div>
  );
}

function DateModal({ ambiguities, spokeName, mappings, datasetId, onClose, onSaved }: {
  ambiguities: DateAmbiguity[];
  spokeName: (k: string) => string;
  mappings: StepProps['mappings'];
  datasetId: string;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const [choices, setChoices] = useState<Record<string, boolean>>(() => {
    const init: Record<string, boolean> = {};
    ambiguities.forEach((a) => { init[a.decision_key] = a.current ?? true; });
    return init;
  });
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setSaving(true);
    try {
      // 按 spoke 归并 date_decisions 后逐 spoke PUT
      const bySpoke: Record<string, Record<string, boolean>> = {};
      ambiguities.forEach((a) => {
        bySpoke[a.spoke] = bySpoke[a.spoke] || {};
        bySpoke[a.spoke][a.decision_key] = choices[a.decision_key];
      });
      for (const [spoke, decisions] of Object.entries(bySpoke)) {
        const m = mappings.find((x) => x.spoke === spoke);
        if (!m) continue;
        await api.putDatasetMapping(datasetId, {
          ...m, date_decisions: { ...m.date_decisions, ...decisions },
        });
      }
      await onSaved();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-2xl w-full max-w-lg max-h-[85vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-100">
          <h3 className="font-bold text-slate-800">确认日期格式</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-600"><X className="w-5 h-5" /></button>
        </div>
        <div className="p-6 space-y-4">
          {ambiguities.length === 0 ? (
            <p className="text-sm text-slate-500">没有歧义日期列，无需确认 👍</p>
          ) : (
            ambiguities.map((a) => (
              <div key={a.decision_key} className="rounded-lg border border-slate-200 p-3">
                <div className="text-sm font-medium text-slate-700">{spokeName(a.spoke)} · {a.source_col}</div>
                <div className="text-xs text-slate-400 mb-2">样式 {a.dominant_shape} 无法判定日月顺序</div>
                <div className="flex gap-2">
                  {[{ v: true, l: '日/月（D/M）' }, { v: false, l: '月/日（M/D）' }].map((o) => (
                    <button key={String(o.v)} onClick={() => setChoices((c) => ({ ...c, [a.decision_key]: o.v }))}
                      className={`flex-1 px-3 py-1.5 rounded-lg text-xs border ${
                        choices[a.decision_key] === o.v ? 'border-blue-400 bg-blue-50 text-blue-600' : 'border-slate-200 text-slate-500'
                      }`}>{o.l}</button>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
        <div className="px-6 py-4 border-t border-slate-100 flex justify-end gap-3">
          <button onClick={onClose} className="px-4 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50">取消</button>
          <button onClick={save} disabled={saving || ambiguities.length === 0}
            className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-60 flex items-center gap-2">
            {saving ? <><Loader2 className="w-4 h-4 animate-spin" />保存中…</> : '保存并重新预检'}
          </button>
        </div>
      </div>
    </div>
  );
}
