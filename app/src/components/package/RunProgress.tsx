import { useEffect, useRef, useState } from 'react';
import { Loader2, Check, Cpu } from 'lucide-react';
import { categoriesOf } from '@/data/mockData';

// 跑批进度：阶段按购买营销分类动态渲染（未购买阶段不出现）。Mock 客户端计时推进。
interface Props {
  subItemIds: string[];
  patientCount: number;
  onComplete: () => void;
}

function stagesFor(subItemIds: string[]): { key: string; label: string }[] {
  const cats = categoriesOf(subItemIds);
  const s = [{ key: 'parse', label: '数据解析' }];
  if (cats.has('coding')) s.push({ key: 'coding', label: '编码复核' });
  if (cats.has('compliance')) s.push({ key: 'compliance', label: '合规审查' });
  if (cats.has('rationality')) s.push({ key: 'rationality', label: '诊疗合理性' });
  if (cats.has('analysis')) s.push({ key: 'analysis', label: '费用分析' });
  s.push({ key: 'report', label: '生成报告' });
  return s;
}

export default function RunProgress({ subItemIds, patientCount, onComplete }: Props) {
  const stages = stagesFor(subItemIds);
  const [progress, setProgress] = useState(0);
  const doneRef = useRef(false);

  useEffect(() => {
    const timer = setInterval(() => {
      setProgress((p) => {
        const next = Math.min(100, p + 4);
        if (next >= 100 && !doneRef.current) { doneRef.current = true; clearInterval(timer); setTimeout(onComplete, 300); }
        return next;
      });
    }, 120);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const stageIdx = Math.min(stages.length - 1, Math.floor((progress / 100) * stages.length));

  return (
    <div className="rounded-xl border border-blue-200 bg-blue-50 p-6">
      <div className="flex items-center gap-2 text-blue-700 text-sm font-medium mb-1">
        <Cpu className="w-4 h-4" /> 批量审核进行中 · {patientCount} 个患者
      </div>
      <p className="text-xs text-blue-500 mb-4">套餐细项编排为 Javert 多规则审核 + reconfirm 编码复核 + 统计聚合</p>

      <div className="h-2 rounded-full bg-blue-100 overflow-hidden mb-1">
        <div className="h-full bg-blue-500 transition-all duration-200" style={{ width: `${progress}%` }} />
      </div>
      <div className="text-right text-xs text-blue-600 tabular-nums mb-5">{progress}%</div>

      <div className="space-y-2">
        {stages.map((s, i) => {
          const done = i < stageIdx || progress >= 100;
          const active = i === stageIdx && progress < 100;
          return (
            <div key={s.key} className="flex items-center gap-2.5 text-sm">
              <span className={`w-5 h-5 rounded-full flex items-center justify-center shrink-0 ${
                done ? 'bg-emerald-500 text-white' : active ? 'bg-blue-500 text-white' : 'bg-slate-200 text-slate-400'
              }`}>
                {done ? <Check className="w-3 h-3" /> : active ? <Loader2 className="w-3 h-3 animate-spin" /> : <span className="text-[10px]">{i + 1}</span>}
              </span>
              <span className={done ? 'text-slate-500' : active ? 'text-blue-700 font-medium' : 'text-slate-400'}>{s.label}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
