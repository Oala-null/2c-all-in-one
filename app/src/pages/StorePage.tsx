import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  FileCode, ShieldCheck, Stethoscope, BarChart3, ChevronDown,
  ShoppingCart, ArrowRight, Sparkles, Tag, type LucideIcon,
} from 'lucide-react';
import type { Store } from '@/hooks/useStore';
import {
  serviceCategories, presetPackages, findSubItem, sumUnitPrice, packageUnitPrice,
} from '@/data/mockData';

interface StorePageProps { store: Store; }

const ICONS: Record<string, LucideIcon> = { FileCode, ShieldCheck, Stethoscope, BarChart3 };
const yuan = (n: number) => '¥' + n.toFixed(1);
const discountLabel = (d: number) => `${Number((d * 10).toFixed(1))} 折`;

export default function StorePage({ store }: StorePageProps) {
  const navigate = useNavigate();
  const [tab, setTab] = useState<'custom' | 'preset'>('custom');
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [expanded, setExpanded] = useState<Set<string>>(new Set(serviceCategories.map((c) => c.id)));

  const toggleSub = (id: string) =>
    setSelected((prev) => { const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const toggleCat = (id: string) =>
    setExpanded((prev) => { const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n; });

  const selectedIds = useMemo(() => [...selected], [selected]);
  const unitPrice = sumUnitPrice(selectedIds);

  const checkoutCustom = () => {
    if (selectedIds.length === 0) return;
    navigate(`/payment?items=${selectedIds.join(',')}`);
  };
  const checkoutPreset = (pkgId: string) => navigate(`/payment?pkg=${pkgId}`);

  return (
    <div className="pt-20 pb-16 px-6 max-w-6xl mx-auto">
      <div className="flex items-center gap-2 mb-1">
        <ShoppingCart className="w-5 h-5 text-blue-500" />
        <h1 className="text-xl font-bold text-slate-800">服务商城</h1>
      </div>
      <p className="text-slate-500 text-sm mb-6">按份购买分析服务 · 自由勾选细项或选预设套餐 · 支付后获激活码（预付份数）</p>

      {/* Tab 切换 */}
      <div className="inline-flex rounded-lg bg-slate-100 p-1 mb-6">
        {([['custom', '自定义组合'], ['preset', '预设套餐']] as const).map(([k, label]) => (
          <button key={k} onClick={() => setTab(k)}
            className={`px-5 py-2 rounded-md text-sm font-medium transition-all ${
              tab === k ? 'bg-white text-blue-600 shadow-sm' : 'text-slate-500 hover:text-slate-700'
            }`}>
            {label}
          </button>
        ))}
      </div>

      {tab === 'custom' ? (
        <div className="grid lg:grid-cols-[1fr_320px] gap-6 items-start">
          {/* 两层目录 */}
          <div className="space-y-3">
            {serviceCategories.map((cat) => {
              const Icon = ICONS[cat.icon] ?? FileCode;
              const open = expanded.has(cat.id);
              const pickedInCat = cat.subItems.filter((s) => selected.has(s.id)).length;
              return (
                <div key={cat.id} className="rounded-xl border border-slate-200 bg-white overflow-hidden">
                  <button onClick={() => toggleCat(cat.id)} className="w-full flex items-center gap-3 p-4 text-left hover:bg-slate-50">
                    <div className="w-10 h-10 rounded-lg bg-blue-50 flex items-center justify-center shrink-0">
                      <Icon className="w-5 h-5 text-blue-600" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="font-semibold text-slate-800">{cat.emoji} {cat.name}</div>
                      <div className="text-xs text-slate-400 mt-0.5 truncate">{cat.description}</div>
                    </div>
                    {pickedInCat > 0 && <span className="text-xs px-2 py-0.5 rounded-full bg-blue-50 text-blue-600">已选 {pickedInCat}</span>}
                    <ChevronDown className={`w-4 h-4 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`} />
                  </button>
                  {open && (
                    <div className="px-4 pb-3 border-t border-slate-100 divide-y divide-slate-50">
                      {cat.subItems.map((s) => {
                        const soon = s.binding.comingSoon;
                        return (
                          <label key={s.id}
                            className={`flex items-center gap-3 py-2.5 ${soon ? 'opacity-60' : 'cursor-pointer'}`}>
                            <input type="checkbox" checked={selected.has(s.id)} disabled={soon}
                              onChange={() => toggleSub(s.id)} className="w-4 h-4 accent-blue-600" />
                            <div className="flex-1 min-w-0">
                              <div className="text-sm text-slate-700 flex items-center gap-2">
                                {s.name}
                                {soon && <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-50 text-amber-600 border border-amber-100">即将上线</span>}
                              </div>
                              {s.desc && <div className="text-xs text-slate-400 mt-0.5">{s.desc}</div>}
                            </div>
                            <span className="text-sm font-medium text-slate-600 tabular-nums shrink-0">
                              {soon ? '—' : `${yuan(s.pricePerCase)}/份`}
                            </span>
                          </label>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* 购物车 */}
          <aside className="sticky top-20 rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex items-center gap-2 mb-4">
              <ShoppingCart className="w-4 h-4 text-blue-500" />
              <span className="font-semibold text-slate-800">已选服务</span>
            </div>
            {selectedIds.length === 0 ? (
              <div className="py-8 text-center text-slate-400 text-sm">请选择分析子项</div>
            ) : (
              <>
                <div className="space-y-2 mb-4 max-h-64 overflow-y-auto">
                  {selectedIds.map((id) => {
                    const s = findSubItem(id);
                    if (!s) return null;
                    return (
                      <div key={id} className="flex items-center gap-2 text-sm">
                        <span className="flex-1 text-slate-600 truncate">{s.name}</span>
                        <span className="text-slate-400 tabular-nums">{yuan(s.pricePerCase)}</span>
                        <button onClick={() => toggleSub(id)} className="text-slate-300 hover:text-rose-400 text-xs">✕</button>
                      </div>
                    );
                  })}
                </div>
                <div className="border-t border-slate-100 pt-3 flex items-baseline justify-between mb-4">
                  <span className="text-sm text-slate-500">每份单价</span>
                  <span className="text-2xl font-bold text-slate-900 tabular-nums">{yuan(unitPrice)}</span>
                </div>
              </>
            )}
            <button onClick={checkoutCustom} disabled={selectedIds.length === 0}
              className="w-full py-2.5 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-40 disabled:cursor-not-allowed flex items-center justify-center gap-1.5">
              去结算 <ArrowRight className="w-3.5 h-3.5" />
            </button>
            {!store.principal && <p className="text-xs text-slate-400 text-center mt-2">结算需先登录</p>}
          </aside>
        </div>
      ) : (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {presetPackages.map((pkg) => {
            const { original, discounted } = packageUnitPrice(pkg);
            return (
              <div key={pkg.id} className={`rounded-xl border bg-white p-5 flex flex-col ${pkg.recommended ? 'border-blue-300 ring-1 ring-blue-100' : 'border-slate-200'}`}>
                <div className="flex items-center justify-between mb-1">
                  <span className="font-semibold text-slate-800">{pkg.name}</span>
                  <span className="flex items-center gap-1 text-xs px-2 py-0.5 rounded-full bg-rose-50 text-rose-600">
                    <Tag className="w-3 h-3" />{discountLabel(pkg.discount)}
                  </span>
                </div>
                <p className="text-xs text-slate-400 mb-3 leading-relaxed">{pkg.description}</p>
                <div className="flex flex-wrap gap-1.5 mb-4">
                  {pkg.subItemIds.map((id) => {
                    const s = findSubItem(id);
                    return s ? <span key={id} className="text-[11px] px-1.5 py-0.5 rounded bg-slate-50 text-slate-500 border border-slate-100">{s.name}</span> : null;
                  })}
                </div>
                <div className="mt-auto">
                  <div className="flex items-baseline gap-2 mb-3">
                    <span className="text-2xl font-bold text-slate-900 tabular-nums">{yuan(discounted)}</span>
                    <span className="text-xs text-slate-400">/份</span>
                    <span className="text-sm text-slate-300 line-through tabular-nums ml-1">{yuan(original)}</span>
                  </div>
                  <button onClick={() => checkoutPreset(pkg.id)}
                    className="w-full py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 flex items-center justify-center gap-1.5">
                    {pkg.recommended && <Sparkles className="w-3.5 h-3.5" />}选择套餐 <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
