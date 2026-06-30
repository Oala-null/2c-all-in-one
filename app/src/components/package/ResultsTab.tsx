import { useMemo, useState } from 'react';
import { ArrowLeft, Search, FileSearch, Ticket, Download } from 'lucide-react';
import JavertResultPanel from '@/components/JavertResultPanel';
import PatientOverviewPanel from '@/components/PatientOverviewPanel';
import ReconfirmReportPanel from '@/components/ReconfirmReportPanel';
import SourceComparePanel from '@/components/SourceComparePanel';
import { getPatientDetail, javertRuleMeta } from '@/lib/packageMock';
import type { BatchTask, CaseStatus } from '@/types';
import type { JavertAnchor, JavertHit } from '@/types/api';

const STATUS_META: Record<CaseStatus, { label: string; cls: string }> = {
  pass: { label: '通过', cls: 'text-emerald-600 bg-emerald-50' },
  warning: { label: '关注', cls: 'text-amber-600 bg-amber-50' },
  risk: { label: '高风险', cls: 'text-rose-600 bg-rose-50' },
};
type SortKey = 'riskScore' | 'totalFee' | 'violationCount';
const yuan = (n: number) => '¥' + n.toLocaleString('zh-CN');

function download(filename: string, content: string) {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a'); a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}

export default function ResultsTab({ task }: { task: BatchTask }) {
  const [selected, setSelected] = useState<string | null>(null);
  const [q, setQ] = useState('');
  const [sort, setSort] = useState<SortKey>('riskScore');

  const filtered = useMemo(() => {
    const kw = q.trim();
    return task.cases
      .filter((c) => !kw || c.caseNo.includes(kw) || c.mainDiagnosis.includes(kw) || c.patientName.includes(kw))
      .sort((a, b) => b[sort] - a[sort]);
  }, [task.cases, q, sort]);

  if (selected) return <PatientDetailView task={task} caseId={selected} onBack={() => setSelected(null)} />;

  return (
    <div>
      <div className="flex flex-wrap items-center gap-3 mb-4">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="搜索病案号 / 诊断 / 患者"
            className="w-full input-blue pl-9 pr-3 py-2 text-sm" />
        </div>
        <select value={sort} onChange={(e) => setSort(e.target.value as SortKey)} className="input-blue px-3 py-2 text-sm">
          <option value="riskScore">按风险分</option>
          <option value="totalFee">按费用</option>
          <option value="violationCount">按违规数</option>
        </select>
        <button onClick={() => download(`${task.name}-病案结果.csv`, casesCsv(task))}
          className="flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50">
          <Download className="w-4 h-4" /> 导出
        </button>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
        <table className="w-full text-sm">
          <thead className="text-xs text-slate-500 bg-slate-50">
            <tr>
              <th className="text-left px-3 py-2">病案号</th>
              <th className="text-left px-3 py-2">患者</th>
              <th className="text-left px-3 py-2">主诊断</th>
              <th className="text-right px-3 py-2">违规</th>
              <th className="text-right px-3 py-2">风险分</th>
              <th className="text-right px-3 py-2">费用</th>
              <th className="text-left px-3 py-2">状态</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((c) => {
              const sm = STATUS_META[c.status];
              return (
                <tr key={c.id} onClick={() => setSelected(c.id)} className="border-t border-slate-100 hover:bg-blue-50/40 cursor-pointer">
                  <td className="px-3 py-2 font-medium text-slate-700">{c.caseNo}</td>
                  <td className="px-3 py-2 text-slate-500">{c.patientName} · {c.gender}{c.age}</td>
                  <td className="px-3 py-2 text-slate-600 max-w-[200px] truncate">{c.mainDiagnosis}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{c.violationCount > 0 ? <span className="text-rose-600 font-medium">{c.violationCount}</span> : <span className="text-slate-300">0</span>}</td>
                  <td className="px-3 py-2 text-right tabular-nums font-medium">{c.riskScore}</td>
                  <td className="px-3 py-2 text-right tabular-nums text-slate-500">{yuan(c.totalFee)}</td>
                  <td className="px-3 py-2"><span className={`px-2 py-0.5 rounded-full text-xs font-medium ${sm.cls}`}>{sm.label}</span></td>
                </tr>
              );
            })}
            {filtered.length === 0 && <tr><td colSpan={7} className="px-3 py-10 text-center text-slate-400 text-sm">无匹配病案</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function PatientDetailView({ task, caseId, onBack }: { task: BatchTask; caseId: string; onBack: () => void }) {
  const detail = useMemo(() => getPatientDetail(task, caseId), [task, caseId]);
  const [srcOpen, setSrcOpen] = useState(false);
  const [srcAnchor, setSrcAnchor] = useState<JavertAnchor | null>(null);
  const openSource = (a: JavertAnchor | null) => { setSrcAnchor(a ? { ...a } : null); setSrcOpen(true); };

  const [tab, setTab] = useState<'overview' | 'javert' | 'reconfirm'>('overview');
  if (!detail) return <div className="text-slate-400 text-sm">病案不存在</div>;
  const c = detail.case;

  const tabs: { key: typeof tab; label: string }[] = [{ key: 'overview', label: '病案概览' }];
  if (detail.javert) tabs.push({ key: 'javert', label: '审核明细' });
  if (detail.reconfirm) tabs.push({ key: 'reconfirm', label: '编码复核' });
  const activeTab = tabs.some((t) => t.key === tab) ? tab : 'overview';

  return (
    <div className={`transition-[padding] duration-300 ${srcOpen ? 'lg:pr-[576px]' : ''}`}>
      <button onClick={onBack} className="flex items-center gap-1.5 text-slate-500 text-sm mb-4 hover:text-slate-700">
        <ArrowLeft className="w-4 h-4" /> 返回病案结果
      </button>

      {/* 顶部条 */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 mb-4 grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3 text-sm">
        <TopCell label="患者" value={`${c.patientName} · ${c.gender}${c.age}`} />
        <TopCell label="病案号" value={c.caseNo} />
        <TopCell label="主诊断" value={c.mainDiagnosis} />
        <TopCell label="DRG 组" value={c.drgGroup} />
        <TopCell label="总费用" value={yuan(c.totalFee)} />
        <TopCell label="风险分" value={String(c.riskScore)} cls={c.riskScore >= 70 ? 'text-rose-600' : c.riskScore >= 40 ? 'text-amber-600' : 'text-emerald-600'} />
        <TopCell label="消耗份数" value={`${detail.consumedShares} 份`} icon />
      </div>

      {/* Tabs */}
      <div className="flex gap-1 mb-4 border-b border-slate-200">
        {tabs.map((t) => (
          <button key={t.key} onClick={() => setTab(t.key)}
            className={`px-4 py-2 text-sm font-medium -mb-px border-b-2 transition-all ${
              activeTab === t.key ? 'border-blue-500 text-blue-600' : 'border-transparent text-slate-500 hover:text-slate-700'
            }`}>{t.label}</button>
        ))}
        <button onClick={() => openSource(null)} className="ml-auto flex items-center gap-1.5 px-3 py-1.5 text-sm text-slate-500 hover:text-blue-600">
          <FileSearch className="w-4 h-4" /> 原始文书
        </button>
      </div>

      {activeTab === 'overview' && <PatientOverviewPanel overview={detail.overview} />}
      {activeTab === 'javert' && detail.javert && (
        <JavertResultPanel results={detail.javert} ruleMeta={javertRuleMeta(task.subItemIds)}
          onHit={(h: JavertHit) => openSource(h.anchor)} onOpenNotes={() => openSource({ tab: 'notes' } as JavertAnchor)} />
      )}
      {activeTab === 'reconfirm' && detail.reconfirm && <ReconfirmReportPanel result={detail.reconfirm} />}

      <SourceComparePanel open={srcOpen} onClose={() => setSrcOpen(false)} anchor={srcAnchor} data={detail.source} />
    </div>
  );
}

function TopCell({ label, value, cls, icon }: { label: string; value: string; cls?: string; icon?: boolean }) {
  return (
    <div className="min-w-0">
      <div className="text-xs text-slate-400">{label}</div>
      <div className={`font-medium truncate flex items-center gap-1 ${cls ?? 'text-slate-700'}`}>
        {icon && <Ticket className="w-3.5 h-3.5 text-blue-400" />}{value}
      </div>
    </div>
  );
}

function casesCsv(task: BatchTask): string {
  const headers = ['病案号', '患者', '性别', '年龄', '科室', '主诊断', 'DRG组', '违规数', '风险分', '总费用', '状态'];
  const rows = task.cases.map((c) => [c.caseNo, c.patientName, c.gender, c.age, c.dept, c.mainDiagnosis, c.drgGroup, c.violationCount, c.riskScore, c.totalFee, STATUS_META[c.status].label]);
  return [headers.join(','), ...rows.map((r) => r.join(','))].join('\n');
}
