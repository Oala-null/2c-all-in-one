import { useCallback, useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { ArrowLeft, Loader2, Upload, Network, ShieldCheck, Database, Check } from 'lucide-react';
import { api } from '@/lib/api';
import type { DatasetView, MappingView, SpokeMeta } from '@/types/ingestion';
import UploadStep from '@/components/ingestion/UploadStep';
import MappingStep from '@/components/ingestion/MappingStep';
import PreflightStep from '@/components/ingestion/PreflightStep';
import IngestStep from '@/components/ingestion/IngestStep';

type StepKey = 'upload' | 'map' | 'preflight' | 'ingest';
const STEPS: { key: StepKey; label: string; icon: typeof Upload }[] = [
  { key: 'upload', label: '上传归类', icon: Upload },
  { key: 'map', label: '字段映射', icon: Network },
  { key: 'preflight', label: '连接预检', icon: ShieldCheck },
  { key: 'ingest', label: '一键入库', icon: Database },
];

export interface StepProps {
  dataset: DatasetView;
  spokes: SpokeMeta[];
  mappings: MappingView[];
  reload: () => Promise<void>;
  reloadMappings: () => Promise<void>;
  goStep: (s: StepKey) => void;
}

export default function IngestionWizardPage() {
  const { id = '' } = useParams();
  const navigate = useNavigate();
  const [dataset, setDataset] = useState<DatasetView | null>(null);
  const [spokes, setSpokes] = useState<SpokeMeta[]>([]);
  const [mappings, setMappings] = useState<MappingView[]>([]);
  const [step, setStep] = useState<StepKey>('upload');
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => { setDataset(await api.dataset(id)); }, [id]);
  const reloadMappings = useCallback(async () => { setMappings(await api.datasetMapping(id)); }, [id]);

  useEffect(() => {
    (async () => {
      try {
        const [ds, mf, mp] = await Promise.all([
          api.dataset(id), api.ingestionManifest(), api.datasetMapping(id),
        ]);
        setDataset(ds);
        setSpokes(mf.spokes);
        setMappings(mp);
        // 续接：按状态落到合适步骤
        if (ds.status === 'ingested') setStep('ingest');
        else if (ds.status === 'preflight') setStep('preflight');
        else if (ds.files.length > 0) setStep('map');
      } finally {
        setLoading(false);
      }
    })();
  }, [id]);

  if (loading) {
    return <div className="pt-32 flex justify-center text-slate-400"><Loader2 className="w-6 h-6 animate-spin" /></div>;
  }
  if (!dataset) {
    return <div className="pt-32 text-center text-slate-400 text-sm">数据集不存在</div>;
  }

  const stepProps: StepProps = { dataset, spokes, mappings, reload, reloadMappings, goStep: setStep };
  const activeIdx = STEPS.findIndex((s) => s.key === step);

  return (
    <div className="pt-20 pb-16 px-6 max-w-6xl mx-auto">
      <button onClick={() => navigate('/ingestion')} className="flex items-center gap-1.5 text-sm text-slate-400 hover:text-slate-600 mb-4">
        <ArrowLeft className="w-4 h-4" /> 返回数据集列表
      </button>

      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-xl font-bold text-slate-800">{dataset.name}</h1>
          <p className="text-slate-500 text-sm mt-0.5">
            {dataset.files.length} 个文件 · {dataset.hospital_code ? `医院代码 ${dataset.hospital_code}` : '未设医院代码'}
          </p>
        </div>
      </div>

      {/* 步骤条 */}
      <div className="flex items-center gap-2 mb-8">
        {STEPS.map((s, i) => {
          const done = i < activeIdx || dataset.status === 'ingested';
          const active = s.key === step;
          return (
            <div key={s.key} className="flex items-center gap-2 flex-1">
              <button onClick={() => setStep(s.key)}
                className={`flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-medium w-full justify-center transition-all ${
                  active ? 'bg-blue-600 text-white'
                    : done ? 'bg-emerald-50 text-emerald-600'
                    : 'bg-slate-100 text-slate-400 hover:bg-slate-200'
                }`}>
                {done && !active ? <Check className="w-4 h-4" /> : <s.icon className="w-4 h-4" />}
                <span className="hidden sm:inline">{i + 1}. {s.label}</span>
              </button>
              {i < STEPS.length - 1 && <div className="h-px w-4 bg-slate-200 shrink-0" />}
            </div>
          );
        })}
      </div>

      {step === 'upload' && <UploadStep {...stepProps} />}
      {step === 'map' && <MappingStep {...stepProps} />}
      {step === 'preflight' && <PreflightStep {...stepProps} />}
      {step === 'ingest' && <IngestStep {...stepProps} />}
    </div>
  );
}
