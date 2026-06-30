import { useNavigate } from 'react-router-dom';
import { User, Ticket, Shield, ArrowRight, CalendarClock, Package } from 'lucide-react';
import type { Store } from '@/hooks/useStore';
import { useActivationCodes, useSharesBalance, remaining } from '@/lib/packageMock';
import { findSubItem } from '@/data/mockData';

interface Props { store: Store; }

const ROLE_LABEL: Record<string, string> = { ybj: '医保局', yljg: '医疗机构', internal: '内部员工' };
const KIND_LABEL: Record<string, string> = { saas: '正式账户', trial: '体验账户', internal: '内部' };

export default function AccountPage({ store }: Props) {
  const navigate = useNavigate();
  const codes = useActivationCodes();
  const shares = useSharesBalance();
  const p = store.principal;
  if (!p) return null;

  return (
    <div className="pt-20 pb-16 px-6 max-w-3xl mx-auto">
      <h1 className="text-xl font-bold text-slate-800 mb-6">账户</h1>

      <div className="grid sm:grid-cols-2 gap-4 mb-6">
        {/* 主体信息 */}
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex items-center gap-3 mb-4">
            <div className="w-11 h-11 rounded-full bg-blue-100 flex items-center justify-center"><User className="w-5 h-5 text-blue-600" /></div>
            <div>
              <div className="font-semibold text-slate-800">{p.name}</div>
              <div className="text-xs text-slate-400">{KIND_LABEL[p.kind] ?? p.kind}</div>
            </div>
          </div>
          <div className="space-y-2 text-sm">
            <div className="flex items-center gap-2 text-slate-500"><Shield className="w-4 h-4" />角色：{ROLE_LABEL[p.role] ?? p.role}</div>
          </div>
        </div>

        {/* 份数余额 */}
        <div className="rounded-xl border border-blue-200 bg-gradient-to-br from-blue-50 to-white p-5">
          <div className="text-sm text-slate-500 mb-1">份数余额（全部激活码剩余）</div>
          <div className="flex items-center gap-2 text-3xl font-bold text-blue-600 tabular-nums mb-1">
            <Ticket className="w-7 h-7" />{shares}<span className="text-base font-normal text-slate-400">份</span>
          </div>
          <div className="text-xs text-slate-400">1 份 = 1 个患者跑完套餐全部细项</div>
          <button onClick={() => navigate('/store')}
            className="mt-4 w-full py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 flex items-center justify-center gap-1.5">
            去商城购买 <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* 激活码列表 */}
      <div className="rounded-xl border border-slate-200 bg-white">
        <div className="px-5 py-3 border-b border-slate-100 font-medium text-slate-700 text-sm flex items-center gap-2">
          <Package className="w-4 h-4 text-slate-400" /> 我的激活码（{codes.length}）
        </div>
        {codes.length === 0 ? (
          <div className="py-10 text-center text-slate-400 text-sm">暂无激活码，去商城购买套餐</div>
        ) : (
          <div className="divide-y divide-slate-50">
            {codes.map((c) => {
              const rem = remaining(c);
              const used = rem === 0;
              const pct = c.quotaTotal ? Math.round((rem / c.quotaTotal) * 100) : 0;
              return (
                <div key={c.code} className="px-5 py-4">
                  <div className="flex items-center gap-3 mb-2">
                    <code className="text-sm font-bold tracking-wider text-slate-800">{c.code}</code>
                    <span className="text-xs px-2 py-0.5 rounded-full bg-slate-50 text-slate-500 border border-slate-100">{c.packageName}</span>
                    {used && <span className="text-xs px-2 py-0.5 rounded-full bg-rose-50 text-rose-500">已用尽</span>}
                  </div>
                  <div className="flex items-center gap-4 text-xs text-slate-500 mb-2">
                    <span className="flex items-center gap-1"><Ticket className="w-3.5 h-3.5" />剩余 <span className="font-medium text-slate-700 tabular-nums">{rem}</span> / {c.quotaTotal} 份</span>
                    <span className="flex items-center gap-1"><CalendarClock className="w-3.5 h-3.5" />有效期至 {c.expiry}</span>
                  </div>
                  <div className="h-1.5 rounded-full bg-slate-100 overflow-hidden">
                    <div className={`h-full ${used ? 'bg-rose-300' : 'bg-blue-500'}`} style={{ width: `${pct}%` }} />
                  </div>
                  <div className="flex flex-wrap gap-1.5 mt-2">
                    {c.subItemIds.map((id) => {
                      const s = findSubItem(id);
                      return s ? <span key={id} className="text-[10px] px-1.5 py-0.5 rounded bg-slate-50 text-slate-400 border border-slate-100">{s.name}</span> : null;
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
