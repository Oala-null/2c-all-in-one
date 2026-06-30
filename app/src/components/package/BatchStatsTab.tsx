import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, PieChart, Pie, Cell, Legend,
} from 'recharts';
import { Download, TrendingUp, AlertTriangle, ShieldAlert, Activity, Wallet, PlusCircle } from 'lucide-react';
import type { BatchTask } from '@/types';

const COLORS = ['#3b82f6', '#f59e0b', '#ef4444', '#10b981', '#8b5cf6', '#64748b'];

function download(filename: string, content: string) {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a'); a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}

export default function BatchStatsTab({ task, onGotoStore }: { task: BatchTask; onGotoStore: () => void }) {
  const s = task.stats;
  if (!s) return <div className="text-slate-400 text-sm">暂无统计</div>;

  const cards = [
    { label: '总病案', value: s.totalCases, icon: Activity, cls: 'text-slate-700' },
    { label: '违规病案', value: `${s.violationCases}（${Math.round(s.violationRate * 100)}%）`, icon: AlertTriangle, cls: 'text-rose-600' },
    { label: '高风险', value: s.highRiskCases, icon: ShieldAlert, cls: 'text-amber-600' },
    { label: '平均 CMI', value: s.avgCmi.toFixed(2), icon: TrendingUp, cls: 'text-blue-600' },
    { label: '例均盈亏', value: `¥${s.avgProfitLoss.toLocaleString('zh-CN')}`, icon: Wallet, cls: s.avgProfitLoss < 0 ? 'text-rose-600' : 'text-emerald-600' },
  ];

  return (
    <div className="space-y-5">
      <div className="flex justify-end">
        <button onClick={() => download(`${task.name}-批次统计.md`, statsReport(task))}
          className="flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50">
          <Download className="w-4 h-4" /> 导出统计报告
        </button>
      </div>

      {/* 核心指标卡 */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        {cards.map((c) => (
          <div key={c.label} className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center gap-1.5 text-xs text-slate-400 mb-1"><c.icon className="w-3.5 h-3.5" />{c.label}</div>
            <div className={`text-lg font-bold tabular-nums ${c.cls}`}>{c.value}</div>
          </div>
        ))}
      </div>

      {/* 分布图 */}
      <div className="grid lg:grid-cols-2 gap-4">
        <ChartCard title="违规类型分布">
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={s.violationTypeDist} layout="vertical" margin={{ left: 20 }}>
              <XAxis type="number" tick={{ fontSize: 11 }} />
              <YAxis type="category" dataKey="type" tick={{ fontSize: 11 }} width={70} />
              <Tooltip />
              <Bar dataKey="count" fill="#3b82f6" radius={[0, 4, 4, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="违规科室排行">
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={s.deptRanking} margin={{ top: 10 }}>
              <XAxis dataKey="dept" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Bar dataKey="count" fill="#f59e0b" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="DRG 入组分布">
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={s.drgDist} margin={{ top: 10 }}>
              <XAxis dataKey="group" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} />
              <Tooltip />
              <Bar dataKey="count" fill="#10b981" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard title="费用结构（%）">
          <ResponsiveContainer width="100%" height={220}>
            <PieChart>
              <Pie data={s.feeStructure} dataKey="amount" nameKey="category" cx="50%" cy="50%" outerRadius={75} label={{ fontSize: 11 }}>
                {s.feeStructure.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
              </Pie>
              <Legend wrapperStyle={{ fontSize: 11 }} />
              <Tooltip />
            </PieChart>
          </ResponsiveContainer>
        </ChartCard>
      </div>

      {/* 可补充服务推荐 */}
      {s.recommendations.length > 0 && (
        <div className="rounded-xl border border-blue-100 bg-blue-50/50 p-5">
          <div className="flex items-center gap-2 mb-3 text-slate-700 font-medium text-sm">
            <PlusCircle className="w-4 h-4 text-blue-500" /> 可补充服务项目推荐
          </div>
          <div className="space-y-2">
            {s.recommendations.map((r) => (
              <div key={r.subItemId} className="flex items-center gap-3 rounded-lg bg-white border border-slate-100 p-3">
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-medium text-slate-700">{r.name}</div>
                  <div className="text-xs text-slate-400">{r.reason}</div>
                </div>
                <button onClick={onGotoStore} className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium hover:bg-blue-700 shrink-0">去加购</button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function ChartCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="text-sm font-medium text-slate-700 mb-3">{title}</div>
      {children}
    </div>
  );
}

function statsReport(task: BatchTask): string {
  const s = task.stats!;
  return [
    `# ${task.name} · 批次统计报告`, '',
    `- 总病案：${s.totalCases}`,
    `- 违规病案：${s.violationCases}（${Math.round(s.violationRate * 100)}%）`,
    `- 高风险：${s.highRiskCases}`,
    `- 平均 CMI：${s.avgCmi.toFixed(2)}`,
    `- 例均盈亏：¥${s.avgProfitLoss}`, '',
    '## 违规类型分布', ...s.violationTypeDist.map((v) => `- ${v.type}：${v.count}`), '',
    '## 违规科室排行', ...s.deptRanking.map((d) => `- ${d.dept}：${d.count}`),
  ].join('\n');
}
