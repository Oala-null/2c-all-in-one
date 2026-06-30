import { useState } from 'react';
import { ArrowRight, ArrowLeft, Sparkles, AlertCircle, Calendar } from 'lucide-react';
import { api } from '@/lib/api';
import type { StepProps } from '@/pages/IngestionWizardPage';
import type { MappingView, SpokeMeta } from '@/types/ingestion';
import ErCanvas from './ErCanvas';

const KEY_MODES: { value: string; label: string; hint: string }[] = [
  { value: 'synth', label: '合成/直存', hint: '源键是裸号：费用等合成复合键，文书等直存裸号' },
  { value: 'asis', label: '原样', hint: '源键已是落盘形态，原样存' },
  { value: 'bridge', label: '桥表归一', hint: '经桥表把源键映射到统一裸号' },
];

export default function MappingStep({ dataset, spokes, mappings, reloadMappings, goStep }: StepProps) {
  return (
    <div className="space-y-6">
      <div>
        <h3 className="text-sm font-semibold text-slate-700 mb-2">数据流向图</h3>
        <ErCanvas dataset={dataset} spokes={spokes} />
      </div>

      <div className="space-y-4">
        {mappings.length === 0 ? (
          <div className="text-sm text-slate-400 text-center py-6">先在「上传归类」步骤把文件归到对应类别</div>
        ) : (
          mappings.map((m) => {
            const meta = spokes.find((s) => s.key === m.spoke);
            const file = dataset.files.find((f) => f.spoke === m.spoke);
            if (!meta) return null;
            return (
              <MappingPanel key={m.spoke} dataset={dataset} mapping={m} meta={meta}
                columns={file?.columns ?? []} onSaved={reloadMappings} />
            );
          })
        )}
      </div>

      <div className="flex justify-between pt-2">
        <button onClick={() => goStep('upload')} className="flex items-center gap-1.5 px-4 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50">
          <ArrowLeft className="w-4 h-4" /> 上一步
        </button>
        <button onClick={() => goStep('preflight')} disabled={mappings.length === 0}
          className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-50">
          下一步：连接预检 <ArrowRight className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
}

function MappingPanel({ dataset, mapping, meta, columns, onSaved }: {
  dataset: { id: string; files: { filename: string }[] };
  mapping: MappingView;
  meta: SpokeMeta;
  columns: string[];
  onSaved: () => Promise<void>;
}) {
  const [saving, setSaving] = useState(false);

  const save = async (next: MappingView) => {
    setSaving(true);
    try {
      await api.putDatasetMapping(dataset.id, next);
      await onSaved();
    } finally {
      setSaving(false);
    }
  };

  const setField = (fieldKey: string, col: string) => {
    const field_map = { ...mapping.field_map };
    if (col) field_map[fieldKey] = { col, auto: false };
    else delete field_map[fieldKey];
    save({ ...mapping, field_map });
  };

  const setKeyMode = (key_mode: string) => save({ ...mapping, key_mode });
  const setBridge = (patch: Partial<NonNullable<MappingView['bridge_config']>>) =>
    save({ ...mapping, bridge_config: { ...(mapping.bridge_config ?? {}), ...patch } });

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <h4 className="font-semibold text-slate-800">{meta.name}</h4>
          <span className="text-xs text-slate-400">{meta.id_form === 'compound' ? '复合键' : '裸号'}</span>
          {saving && <span className="text-xs text-blue-400">保存中…</span>}
        </div>
        <select value={mapping.key_mode} onChange={(e) => setKeyMode(e.target.value)}
          className="text-xs border border-slate-200 rounded-lg px-2 py-1 focus:outline-none"
          title={KEY_MODES.find((k) => k.value === mapping.key_mode)?.hint}>
          {KEY_MODES.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
        </select>
      </div>

      {/* 字段映射 */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        {meta.fields.map((f) => {
          const entry = mapping.field_map[f.key];
          const unmappedRequired = f.required && !entry?.col;
          return (
            <div key={f.key} className={`flex items-center gap-2 rounded-lg border px-2.5 py-1.5 ${
              unmappedRequired ? 'border-rose-200 bg-rose-50' : 'border-slate-100'
            }`}>
              <div className="w-24 shrink-0 text-xs text-slate-600 flex items-center gap-1">
                {f.required && <span className="text-rose-400">*</span>}
                {f.name}
                {f.is_date && <Calendar className="w-3 h-3 text-slate-300" />}
              </div>
              <select value={entry?.col ?? ''} onChange={(e) => setField(f.key, e.target.value)}
                className="flex-1 min-w-0 text-xs border border-slate-200 rounded px-1.5 py-1 focus:outline-none">
                <option value="">未映射</option>
                {columns.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
              {entry?.auto && <span title="自动预填" className="text-amber-400 shrink-0"><Sparkles className="w-3.5 h-3.5" /></span>}
              {unmappedRequired && <AlertCircle className="w-3.5 h-3.5 text-rose-400 shrink-0" />}
            </div>
          );
        })}
      </div>

      {/* 桥表配置 */}
      {mapping.key_mode === 'bridge' && (
        <div className="mt-3 rounded-lg bg-slate-50 p-3 grid grid-cols-1 sm:grid-cols-3 gap-2">
          <div>
            <label className="block text-[11px] text-slate-500 mb-1">桥表文件</label>
            <select value={mapping.bridge_config?.file ?? ''} onChange={(e) => setBridge({ file: e.target.value })}
              className="w-full text-xs border border-slate-200 rounded px-1.5 py-1 focus:outline-none">
              <option value="">选择</option>
              {dataset.files.map((f) => <option key={f.filename} value={f.filename}>{f.filename}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-slate-500 mb-1">源键列</label>
            <input value={mapping.bridge_config?.source_col ?? ''} onChange={(e) => setBridge({ source_col: e.target.value })}
              className="w-full text-xs border border-slate-200 rounded px-1.5 py-1 focus:outline-none" placeholder="medcasno" />
          </div>
          <div>
            <label className="block text-[11px] text-slate-500 mb-1">归一列</label>
            <input value={mapping.bridge_config?.canonical_col ?? ''} onChange={(e) => setBridge({ canonical_col: e.target.value })}
              className="w-full text-xs border border-slate-200 rounded px-1.5 py-1 focus:outline-none" placeholder="psn_no" />
          </div>
        </div>
      )}
    </div>
  );
}
