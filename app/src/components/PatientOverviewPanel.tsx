import type { OverviewFeeCategory, PatientOverview } from '@/types/api';

// 病案概览面板（US-018 基本信息/手术/诊断/病理 + US-019 费用结构）。端口自 Javert _patient_overview.html。
const yuan = (n: number) => '¥' + (n ?? 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = (n: number) => `${(n ?? 0).toFixed(1)}%`;
const dash = (s?: string) => (s && s.trim() ? s : '—');
const topJoin = (arr: [string, number][]) => (arr.length ? arr.map(([d, n]) => `${d}(${n})`).join(' · ') : '—');

export default function PatientOverviewPanel({ overview: o }: { overview: PatientOverview }) {
  return (
    <details open className="rounded-xl border border-slate-200 bg-white overflow-hidden">
      <summary className="px-4 py-3 cursor-pointer select-none flex items-center gap-2">
        <span className="font-semibold text-slate-800 text-sm">① 病案基本信息 + 费用结构</span>
        <span className="text-xs text-slate-400">点此折叠 / 展开</span>
      </summary>

      <div className="px-4 pb-4 space-y-4">
        {/* 基本信息表 */}
        <table className="w-full text-sm border-collapse">
          <tbody>
            <Row th="住院号" td={<strong>{o.patient_id}</strong>} th2="性别 · 年龄" td2={`${dash(o.gender)} · ${dash(o.age)}`} />
            <Row th="入院日期" td={o.admit_date} th2="出院日期" td2={o.discharge_date} />
            <Row th="住院天数" td={`${o.los_days} 天`} th2="文书 / 费用" td2={`${o.notes_total} 条文书 · ${o.fees_count} 条费用`} />
            <Row th="费用合计" td={<strong className="text-rose-600">{yuan(o.fees_sum)}</strong>} th2="麻醉 / ASA" td2={`${dash(o.anesthesia)} / ASA ${dash(o.asa)}`} />
            <RowWide th="收治科室" td={topJoin(o.top_depts)} />
            <RowWide th="经治医师" td={topJoin(o.top_drs)} />
            <RowWide th="主诊断" td={<><strong>{o.primary_dx}</strong> <span className="text-xs text-slate-400">· 来源: {o.primary_source}</span></>} />
          </tbody>
        </table>

        {o.other_dx.length > 0 && (
          <SubBlock title={`其他诊断（Top ${o.other_dx.length}）`}>
            <ul className="list-disc pl-5 text-sm text-slate-600 space-y-0.5">{o.other_dx.map((d, i) => <li key={i}>{d}</li>)}</ul>
          </SubBlock>
        )}
        {o.post_dx.length > 0 && (
          <SubBlock title="术后诊断">
            <ul className="list-disc pl-5 text-sm text-slate-600 space-y-0.5">{o.post_dx.map((d, i) => <li key={i}>{d}</li>)}</ul>
          </SubBlock>
        )}

        {/* 手术列表 */}
        {o.surgeries.length > 0 ? (
          <SubBlock title={<>手术列表 <span className="text-xs font-normal text-slate-400">· 病案首页 shi_ss (ICD-9-CM3)</span></>}>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-xs text-slate-500 bg-slate-50">
                  <tr><th className="text-left px-2 py-1">主/次</th><th className="text-left px-2 py-1">手术名称</th><th className="text-left px-2 py-1">ICD-9 临床</th><th className="text-left px-2 py-1">ICD-9 医保</th><th className="text-left px-2 py-1">日期</th><th className="text-left px-2 py-1">等级/麻醉/术者</th></tr>
                </thead>
                <tbody>
                  {o.surgeries.map((s, i) => {
                    const bits = [s.level, s.anesthesia && `麻醉:${s.anesthesia}`, s.oper_dr && `主刀:${s.oper_dr}`, s.anst_dr && `麻醉师:${s.anst_dr}`].filter(Boolean);
                    return (
                      <tr key={i} className="border-t border-slate-100">
                        <td className="px-2 py-1">{s.main === 1 ? <strong className="text-rose-600">主</strong> : <span className="text-slate-400">次</span>}</td>
                        <td className="px-2 py-1 text-slate-700">{s.name}</td>
                        <td className="px-2 py-1"><code className="text-xs">{dash(s.code)}</code></td>
                        <td className="px-2 py-1"><code className="text-xs">{dash(s.hi_code)}</code></td>
                        <td className="px-2 py-1 text-slate-400">{dash(s.date)}</td>
                        <td className="px-2 py-1 text-xs text-slate-400">{bits.length ? bits.join(' · ') : '—'}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </SubBlock>
        ) : o.actual_surgery ? (
          <SubBlock title={<>手术 <span className="text-xs font-normal text-slate-400">· 病历文书（无 shi_ss）</span></>}>
            <p className="text-sm text-slate-600 rounded bg-slate-50 p-2.5">{o.actual_surgery.slice(0, 300)}</p>
          </SubBlock>
        ) : null}

        {o.pathology && (
          <SubBlock title="病理诊断">
            <p className="text-sm text-slate-600 rounded bg-slate-50 p-2.5">{o.pathology.slice(0, 300)}</p>
          </SubBlock>
        )}

        {/* 费用类别拆分（点行展开明细）*/}
        {o.fee_categories.length > 0 && (
          <SubBlock title={<>按医保项目类别拆分 <span className="text-xs font-normal text-slate-400">· 点类别行就地展开明细</span></>}>
            <div className="space-y-1">
              {o.fee_categories.map((c, i) => <FeeCategoryRow key={i} c={c} />)}
            </div>
          </SubBlock>
        )}

        {/* 费用项目 Top15 */}
        {o.fee_items.length > 0 && (
          <CollapseBlock title="费用项目 Top15（按金额倒序）">
            <table className="w-full text-sm">
              <thead className="text-xs text-slate-500 bg-slate-50"><tr><th className="text-left px-2 py-1">#</th><th className="text-left px-2 py-1">项目名</th><th className="text-right px-2 py-1">次数</th><th className="text-right px-2 py-1">单价</th><th className="text-right px-2 py-1">小计</th><th className="text-right px-2 py-1">占比</th></tr></thead>
              <tbody>
                {o.fee_items.map((it, i) => (
                  <tr key={i} className="border-t border-slate-100">
                    <td className="px-2 py-1 text-slate-400">{i + 1}</td>
                    <td className="px-2 py-1 text-slate-700">{it.name.slice(0, 55)}{it.spec && it.spec !== '-' && <span className="text-xs text-slate-400"> · {it.spec.slice(0, 30)}</span>}</td>
                    <td className="px-2 py-1 text-right tabular-nums">{it.cnt.toFixed(1)}</td>
                    <td className="px-2 py-1 text-right tabular-nums text-slate-400">{it.price_range}</td>
                    <td className="px-2 py-1 text-right tabular-nums font-medium">{yuan(it.sum)}</td>
                    <td className="px-2 py-1 text-right tabular-nums text-slate-400">{pct(it.pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CollapseBlock>
        )}

        {/* 药品/耗材 Top8 */}
        {o.drugs.length > 0 && (
          <CollapseBlock title="药品 / 耗材 Top8">
            <table className="w-full text-sm">
              <thead className="text-xs text-slate-500 bg-slate-50"><tr><th className="text-left px-2 py-1">#</th><th className="text-left px-2 py-1">药品/耗材</th><th className="text-left px-2 py-1">规格</th><th className="text-right px-2 py-1">数量</th><th className="text-right px-2 py-1">金额</th></tr></thead>
              <tbody>
                {o.drugs.map((d, i) => (
                  <tr key={i} className="border-t border-slate-100">
                    <td className="px-2 py-1 text-slate-400">{i + 1}</td>
                    <td className="px-2 py-1 text-slate-700">{d.name.slice(0, 50)}</td>
                    <td className="px-2 py-1 text-xs text-slate-400">{d.spec.slice(0, 30)}</td>
                    <td className="px-2 py-1 text-right tabular-nums">{d.cnt.toFixed(1)}</td>
                    <td className="px-2 py-1 text-right tabular-nums">{yuan(d.sum)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CollapseBlock>
        )}

        {/* 文书阶段分布 Top8 */}
        {o.top_stages.length > 0 && (
          <CollapseBlock title="文书阶段分布 Top8">
            <table className="w-full text-sm">
              <thead className="text-xs text-slate-500 bg-slate-50"><tr><th className="text-left px-2 py-1">阶段</th><th className="text-right px-2 py-1">条数</th></tr></thead>
              <tbody>
                {o.top_stages.map(([s, n], i) => (
                  <tr key={i} className="border-t border-slate-100"><td className="px-2 py-1 text-slate-700">{s}</td><td className="px-2 py-1 text-right tabular-nums">{n}</td></tr>
                ))}
              </tbody>
            </table>
          </CollapseBlock>
        )}
      </div>
    </details>
  );
}

function FeeCategoryRow({ c }: { c: OverviewFeeCategory }) {
  return (
    <details className="rounded border border-slate-100">
      <summary className="flex items-center gap-2 px-2 py-1.5 cursor-pointer select-none text-sm">
        <span className="flex-1 text-slate-700">{c.label}</span>
        <span className="tabular-nums text-slate-400 text-xs w-10 text-right">{c.cnt}</span>
        <span className="tabular-nums text-slate-700 w-24 text-right">{yuan(c.sum)}</span>
        <span className="tabular-nums text-slate-400 text-xs w-12 text-right">{pct(c.pct)}</span>
        <span className="w-20 hidden sm:block"><span className="block h-1.5 rounded bg-slate-100"><span className="block h-full rounded bg-blue-400" style={{ width: `${c.bar_pct}%` }} /></span></span>
      </summary>
      <table className="w-full text-sm">
        <thead className="text-xs text-slate-500 bg-slate-50"><tr><th className="text-left px-2 py-1">编码</th><th className="text-left px-2 py-1">项目名称</th><th className="text-right px-2 py-1">次数</th><th className="text-right px-2 py-1">金额</th></tr></thead>
        <tbody>
          {c.items.map((it, i) => (
            <tr key={i} className="border-t border-slate-100">
              <td className="px-2 py-1"><code className="text-xs" title={it.code_local ? `院内码 ${it.code_local}` : '无院内码'}>{dash(it.code_nat)}</code></td>
              <td className="px-2 py-1 text-slate-700">{it.name.slice(0, 55)}{it.refund_count > 0 && <span className="text-xs text-slate-400"> (含 {it.refund_count} 次退费, 已抵消)</span>}</td>
              <td className="px-2 py-1 text-right tabular-nums">{it.cnt.toFixed(1)}</td>
              <td className="px-2 py-1 text-right tabular-nums">{yuan(it.sum)}</td>
            </tr>
          ))}
          {c.items_truncated && <tr><td colSpan={4} className="px-2 py-1 text-xs text-slate-400">… 共 {c.items_total} 项，已按金额显示 Top {c.items.length}</td></tr>}
        </tbody>
      </table>
    </details>
  );
}

function Row({ th, td, th2, td2 }: { th: string; td: React.ReactNode; th2: string; td2: React.ReactNode }) {
  return (
    <tr className="border-t border-slate-100">
      <th className="text-left px-2 py-1.5 text-slate-400 font-normal w-[13%] align-top">{th}</th>
      <td className="px-2 py-1.5 text-slate-700 w-[37%] align-top">{td}</td>
      <th className="text-left px-2 py-1.5 text-slate-400 font-normal w-[13%] align-top">{th2}</th>
      <td className="px-2 py-1.5 text-slate-700 w-[37%] align-top">{td2}</td>
    </tr>
  );
}

function RowWide({ th, td }: { th: string; td: React.ReactNode }) {
  return (
    <tr className="border-t border-slate-100">
      <th className="text-left px-2 py-1.5 text-slate-400 font-normal align-top">{th}</th>
      <td className="px-2 py-1.5 text-slate-700" colSpan={3}>{td}</td>
    </tr>
  );
}

function SubBlock({ title, children }: { title: React.ReactNode; children: React.ReactNode }) {
  return (
    <div>
      <div className="text-sm font-medium text-slate-700 mb-1.5">{title}</div>
      {children}
    </div>
  );
}

function CollapseBlock({ title, children }: { title: React.ReactNode; children: React.ReactNode }) {
  return (
    <details className="rounded-lg border border-slate-100">
      <summary className="px-3 py-2 cursor-pointer select-none text-sm font-medium text-slate-700">{title}</summary>
      <div className="px-1 pb-1 overflow-x-auto">{children}</div>
    </details>
  );
}
