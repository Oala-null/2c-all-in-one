import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Database, Plus, Loader2, X, FileSpreadsheet, Users, CheckCircle2, AlertTriangle, Upload } from 'lucide-react';
import { api, ApiError } from '@/lib/api';
import type { DatasetListItem } from '@/types/ingestion';

const STATUS_META: Record<string, { label: string; cls: string }> = {
  uploading: { label: '上传中', cls: 'text-slate-500 bg-slate-100' },
  mapping: { label: '映射中', cls: 'text-blue-600 bg-blue-50' },
  preflight: { label: '预检中', cls: 'text-amber-600 bg-amber-50' },
  ingesting: { label: '入库中', cls: 'text-violet-600 bg-violet-50' },
  ingested: { label: '已入库', cls: 'text-emerald-600 bg-emerald-50' },
  failed: { label: '失败', cls: 'text-rose-600 bg-rose-50' },
};

export default function IngestionPage() {
  const navigate = useNavigate();
  const [items, setItems] = useState<DatasetListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [showNew, setShowNew] = useState(false);

  const load = async () => setItems(await api.datasets());
  useEffect(() => { (async () => { try { await load(); } finally { setLoading(false); } })(); }, []);

  return (
    <div className="pt-20 pb-16 px-6 max-w-5xl mx-auto">
      <div className="flex items-center justify-between mb-6">
        <div>
          <div className="flex items-center gap-2">
            <Database className="w-5 h-5 text-blue-500" />
            <h1 className="text-xl font-bold text-slate-800">数据接入</h1>
          </div>
          <p className="text-slate-500 text-sm mt-0.5">上传客户病案数据 · 字段映射 · 入库即可审核</p>
        </div>
        <button onClick={() => setShowNew(true)}
          className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700">
          <Plus className="w-4 h-4" /> 新建接入
        </button>
      </div>

      {loading ? (
        <div className="pt-16 flex justify-center text-slate-400"><Loader2 className="w-6 h-6 animate-spin" /></div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 p-12 text-center text-slate-400 text-sm">
          <Upload className="w-8 h-8 mx-auto mb-3 text-slate-300" />
          还没有接入数据集，点「新建接入」开始上传
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((d) => {
            const sm = STATUS_META[d.status] ?? STATUS_META.uploading;
            return (
              <button key={d.id} onClick={() => navigate(`/ingestion/${d.id}`)}
                className="w-full text-left rounded-xl border border-slate-200 bg-white p-4 hover:border-blue-300 hover:shadow-sm transition-all flex items-center gap-4">
                <div className="w-9 h-9 rounded-lg bg-slate-50 flex items-center justify-center">
                  {d.status === 'ingested' ? <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                    : d.status === 'failed' ? <AlertTriangle className="w-4 h-4 text-rose-500" />
                    : <Database className="w-4 h-4 text-slate-400" />}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="font-medium text-slate-800 truncate">{d.name}</div>
                  <div className="text-xs text-slate-400 mt-0.5 flex items-center gap-3">
                    <span className="flex items-center gap-1"><FileSpreadsheet className="w-3 h-3" />{d.file_count} 文件</span>
                    <span className="flex items-center gap-1"><Users className="w-3 h-3" />{d.patient_count} 病案</span>
                    <span>{new Date(d.created_at).toLocaleString('zh-CN')}</span>
                  </div>
                </div>
                <span className={`px-2.5 py-1 rounded-full text-xs font-medium ${sm.cls}`}>{sm.label}</span>
              </button>
            );
          })}
        </div>
      )}

      {showNew && <NewDatasetModal onClose={() => setShowNew(false)} onCreated={(id) => navigate(`/ingestion/${id}`)} />}
    </div>
  );
}

function NewDatasetModal({ onClose, onCreated }: { onClose: () => void; onCreated: (id: string) => void }) {
  const [name, setName] = useState('');
  const [hospitalCode, setHospitalCode] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const submit = async () => {
    setError('');
    setSubmitting(true);
    try {
      const ds = await api.createDataset({ name: name || '未命名接入', hospital_code: hospitalCode || undefined });
      onCreated(ds.id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '创建失败');
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-2xl w-full max-w-md" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-100">
          <h3 className="font-bold text-slate-800">新建数据接入</h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-600"><X className="w-5 h-5" /></button>
        </div>
        <div className="p-6 space-y-4">
          <div>
            <label className="block text-sm font-medium text-slate-600 mb-2">接入名称</label>
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="如：上海十院 2026Q1"
              className="w-full border border-slate-200 rounded-lg px-3 py-2.5 text-sm focus:border-blue-400 focus:outline-none" />
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-600 mb-2">医院代码<span className="text-slate-400 font-normal">（合成费用复合键用，可留空）</span></label>
            <input value={hospitalCode} onChange={(e) => setHospitalCode(e.target.value)} placeholder="如：szx"
              className="w-full border border-slate-200 rounded-lg px-3 py-2.5 text-sm focus:border-blue-400 focus:outline-none" />
          </div>
          {error && <p className="text-rose-500 text-sm">{error}</p>}
        </div>
        <div className="px-6 py-4 border-t border-slate-100 flex justify-end gap-3">
          <button onClick={onClose} className="px-4 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50">取消</button>
          <button onClick={submit} disabled={submitting}
            className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-60 flex items-center gap-2">
            {submitting ? <><Loader2 className="w-4 h-4 animate-spin" />创建中…</> : '创建并上传'}
          </button>
        </div>
      </div>
    </div>
  );
}
