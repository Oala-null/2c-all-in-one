import { useRef, useState } from 'react';
import { Upload, FileSpreadsheet, Loader2, AlertCircle, ArrowRight } from 'lucide-react';
import { api, ApiError } from '@/lib/api';
import type { StepProps } from '@/pages/IngestionWizardPage';

export default function UploadStep({ dataset, spokes, reload, reloadMappings, goStep }: StepProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragOver, setDragOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');

  const spokeName = (k: string | null) => spokes.find((s) => s.key === k)?.name ?? k ?? '';

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setError('');
    setUploading(true);
    try {
      for (const f of Array.from(files)) {
        await api.uploadDatasetFile(dataset.id, f);
      }
      await reload();
      await reloadMappings();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '上传失败');
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = '';
    }
  };

  const reclassify = async (fileId: string, spoke: string) => {
    await api.classifyFile(dataset.id, { file_id: fileId, spoke: spoke || undefined });
    await reload();
    await reloadMappings();
  };

  return (
    <div className="space-y-5">
      {/* 拖拽上传区 */}
      <div
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => { e.preventDefault(); setDragOver(false); handleFiles(e.dataTransfer.files); }}
        onClick={() => inputRef.current?.click()}
        className={`rounded-xl border-2 border-dashed p-10 text-center cursor-pointer transition-all ${
          dragOver ? 'border-blue-400 bg-blue-50' : 'border-slate-300 hover:border-blue-300 hover:bg-slate-50'
        }`}
      >
        <input ref={inputRef} type="file" multiple accept=".csv,.xlsx,.xls,.txt" className="hidden"
          onChange={(e) => handleFiles(e.target.files)} />
        {uploading ? (
          <div className="flex flex-col items-center gap-2 text-blue-500">
            <Loader2 className="w-7 h-7 animate-spin" /><span className="text-sm">上传中…</span>
          </div>
        ) : (
          <div className="flex flex-col items-center gap-2 text-slate-400">
            <Upload className="w-7 h-7" />
            <span className="text-sm text-slate-600 font-medium">拖文件到此或点击上传</span>
            <span className="text-xs">支持 CSV / Excel（费用 / 文书 / 诊断 / 手术 / 化验 / 检查）</span>
          </div>
        )}
      </div>

      {error && (
        <div className="flex items-center gap-2 text-rose-500 text-sm"><AlertCircle className="w-4 h-4" />{error}</div>
      )}

      {/* 文件 + 归类结果 */}
      {dataset.files.length > 0 && (
        <div className="space-y-3">
          {dataset.files.map((f) => {
            const cm = f.classify_meta || {};
            return (
              <div key={f.id} className="rounded-xl border border-slate-200 bg-white p-4">
                <div className="flex items-center gap-3">
                  <FileSpreadsheet className="w-5 h-5 text-slate-400 shrink-0" />
                  <div className="flex-1 min-w-0">
                    <div className="font-medium text-slate-800 truncate">{f.filename}</div>
                    <div className="text-xs text-slate-400 mt-0.5">{f.n_rows} 行 · {f.columns.length} 列</div>
                  </div>
                  {/* 归类下拉（人工可改） */}
                  <select value={f.spoke ?? ''} onChange={(e) => reclassify(f.id, e.target.value)}
                    className={`text-sm border rounded-lg px-2.5 py-1.5 focus:outline-none ${
                      f.spoke ? 'border-emerald-200 text-emerald-700 bg-emerald-50' : 'border-amber-300 text-amber-700 bg-amber-50'
                    }`}>
                    <option value="">未归类</option>
                    {spokes.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}
                  </select>
                </div>

                {/* 歧义提示 + 候选 */}
                {cm.ambiguous && !f.spoke && (
                  <div className="mt-2 text-xs text-amber-600 bg-amber-50 rounded-lg px-3 py-2">
                    {cm.reason || '无法自动判定，请手动选择类别'}
                    {cm.candidates && cm.candidates.length > 0 && (
                      <span className="text-amber-500"> · 候选：{cm.candidates.slice(0, 3).map((c) => `${spokeName(c.spoke)}(${Math.round(c.coverage * 100)}%)`).join('、')}</span>
                    )}
                  </div>
                )}
                {/* 已归类：列预览 */}
                {f.spoke && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {f.columns.slice(0, 12).map((c) => (
                      <span key={c} className="text-xs text-slate-500 bg-slate-100 rounded px-1.5 py-0.5">{c}</span>
                    ))}
                    {f.columns.length > 12 && <span className="text-xs text-slate-400">+{f.columns.length - 12}</span>}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      <div className="flex justify-end pt-2">
        <button onClick={() => goStep('map')} disabled={dataset.files.length === 0}
          className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-50">
          下一步：字段映射 <ArrowRight className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
}
