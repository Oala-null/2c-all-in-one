import { useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, XCircle, Wallet, Loader2, Copy, Check, Ticket, ShieldAlert } from 'lucide-react';
import type { Store } from '@/hooks/useStore';
import { pkgApi } from '@/lib/api';
import { presetPackages, findSubItem, sumUnitPrice, packageUnitPrice } from '@/data/mockData';
import type { ActivationCode } from '@/types';

interface PaymentPageProps { store: Store; }
type Phase = 'review' | 'paying' | 'success' | 'failed';
const yuan = (n: number) => '¥' + n.toFixed(1);

export default function PaymentPage({ store }: PaymentPageProps) {
  const navigate = useNavigate();
  const [params] = useSearchParams();

  // 解析购买：预设套餐 ?pkg= 或 自定义组合 ?items=a,b,c
  const purchase = useMemo(() => {
    const pkgId = params.get('pkg');
    if (pkgId) {
      const p = presetPackages.find((x) => x.id === pkgId);
      if (p) return { name: p.name, subItemIds: p.subItemIds, unitPrice: packageUnitPrice(p).discounted };
    }
    const items = params.get('items');
    if (items) {
      const ids = items.split(',').filter(Boolean);
      if (ids.length) return { name: '自定义组合', subItemIds: ids, unitPrice: sumUnitPrice(ids) };
    }
    return null;
  }, [params]);

  const [qty, setQty] = useState(50);
  const [phase, setPhase] = useState<Phase>('review');
  const [method, setMethod] = useState<'wechat' | 'alipay'>('wechat');
  const [simulateFail, setSimulateFail] = useState(false);
  const [error, setError] = useState('');
  const [issued, setIssued] = useState<ActivationCode | null>(null);
  const [copied, setCopied] = useState(false);

  const total = purchase ? Math.round(purchase.unitPrice * qty * 100) / 100 : 0;

  const pay = async () => {
    if (!purchase) return;
    setPhase('paying');
    setError('');
    // 演示 Mock 支付（真网关 Provider 已预留，见 pkgApi TODO）
    await new Promise((r) => setTimeout(r, 700));
    if (simulateFail) {
      setPhase('failed');
      setError('支付未成功（已模拟失败），订单已取消，未扣款');
      return;
    }
    const code = await pkgApi.issueActivationCode(purchase, qty);
    setIssued(code);
    setPhase('success');
  };

  const copy = () => {
    if (!issued) return;
    navigator.clipboard?.writeText(issued.code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  if (!purchase) {
    return (
      <div className="pt-24 text-center text-slate-400">
        未选择套餐。<button onClick={() => navigate('/store')} className="text-blue-600">去商城</button>
      </div>
    );
  }

  return (
    <div className="pt-20 pb-16 px-6 max-w-xl mx-auto">
      <button onClick={() => navigate('/store')} className="flex items-center gap-1.5 text-slate-500 text-sm mb-6 hover:text-slate-700">
        <ArrowLeft className="w-4 h-4" /> 返回商城
      </button>

      {phase === 'success' && issued ? (
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-8">
          <CheckCircle2 className="w-14 h-14 text-emerald-500 mx-auto mb-3" />
          <h2 className="text-xl font-bold text-slate-800 mb-1 text-center">购买成功</h2>
          <p className="text-slate-500 text-sm mb-5 text-center">已签发激活码，请妥善保管</p>

          <div className="rounded-xl bg-white border border-emerald-200 p-4 mb-4">
            <div className="text-xs text-slate-400 mb-1">激活码</div>
            <div className="flex items-center gap-2">
              <code className="flex-1 text-lg font-bold tracking-wider text-slate-800">{issued.code}</code>
              <button onClick={copy} className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 text-slate-500 text-xs hover:bg-slate-50">
                {copied ? <><Check className="w-3.5 h-3.5 text-emerald-500" />已复制</> : <><Copy className="w-3.5 h-3.5" />复制</>}
              </button>
            </div>
            <div className="grid grid-cols-3 gap-2 mt-3 text-xs text-slate-500">
              <div><div className="text-slate-400">套餐</div>{issued.packageName}</div>
              <div><div className="text-slate-400">份数</div><span className="tabular-nums">{issued.quotaTotal}</span> 份</div>
              <div><div className="text-slate-400">有效期至</div>{issued.expiry}</div>
            </div>
          </div>
          <div className="flex items-center gap-1.5 text-xs text-amber-600 mb-5">
            <ShieldAlert className="w-3.5 h-3.5" /> 激活码仅供本人使用，不可转让
          </div>

          <div className="flex gap-3 justify-center">
            <button onClick={() => navigate('/')} className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700">前往任务中心</button>
            <button onClick={() => navigate('/store')} className="px-4 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50">返回商城</button>
          </div>
        </div>
      ) : phase === 'failed' ? (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-8 text-center">
          <XCircle className="w-14 h-14 text-rose-500 mx-auto mb-4" />
          <h2 className="text-xl font-bold text-slate-800 mb-1">支付未完成</h2>
          <p className="text-slate-600 text-sm mb-6">{error}</p>
          <div className="flex gap-3 justify-center">
            <button onClick={() => setPhase('review')} className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700">重新支付</button>
            <button onClick={() => navigate('/store')} className="px-4 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50">返回商城</button>
          </div>
        </div>
      ) : (
        <div className="rounded-2xl border border-slate-200 bg-white p-6">
          <h2 className="text-lg font-bold text-slate-800 mb-4">确认订单</h2>

          <div className="rounded-xl bg-slate-50 p-4 mb-5">
            <div className="flex items-center gap-2 mb-2">
              <Ticket className="w-4 h-4 text-blue-500" />
              <span className="text-slate-700 font-medium">{purchase.name}</span>
              <span className="ml-auto text-sm text-slate-500 tabular-nums">{yuan(purchase.unitPrice)}/份</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {purchase.subItemIds.map((id) => {
                const s = findSubItem(id);
                return s ? <span key={id} className="text-[11px] px-1.5 py-0.5 rounded bg-white text-slate-500 border border-slate-200">{s.name}</span> : null;
              })}
            </div>
          </div>

          {/* 份数 */}
          <div className="mb-5">
            <label className="block text-sm font-medium text-slate-600 mb-2">购买份数（1 份 = 1 个患者全套细项）</label>
            <div className="flex items-center gap-2">
              <button onClick={() => setQty((q) => Math.max(1, q - 10))} className="w-9 h-9 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-50">−</button>
              <input type="number" min={1} value={qty}
                onChange={(e) => setQty(Math.max(1, Math.floor(Number(e.target.value) || 1)))}
                className="flex-1 text-center input-blue px-3 py-2 text-sm tabular-nums" />
              <button onClick={() => setQty((q) => q + 10)} className="w-9 h-9 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-50">+</button>
            </div>
          </div>

          {/* 总价 */}
          <div className="rounded-xl bg-blue-50 border border-blue-100 p-4 mb-5 flex items-baseline justify-between">
            <span className="text-sm text-slate-600">总价 = {yuan(purchase.unitPrice)} × {qty} 份</span>
            <span className="text-2xl font-bold text-blue-700 tabular-nums">¥{total.toFixed(1)}</span>
          </div>

          <div className="mb-5">
            <p className="text-slate-600 text-sm font-medium mb-2">支付方式</p>
            <div className="grid grid-cols-2 gap-3">
              {(['wechat', 'alipay'] as const).map((m) => (
                <button key={m} onClick={() => setMethod(m)}
                  className={`flex items-center gap-2 px-4 py-3 rounded-lg border text-sm transition-all ${
                    method === m ? 'border-blue-400 bg-blue-50 text-blue-700' : 'border-slate-200 text-slate-600 hover:bg-slate-50'
                  }`}>
                  <Wallet className="w-4 h-4" /> {m === 'wechat' ? '微信支付' : '支付宝'}
                </button>
              ))}
            </div>
            <p className="text-xs text-slate-400 mt-2">演示环境走 Mock 支付（真网关 Provider 已预留）</p>
          </div>

          <label className="flex items-center gap-2 text-xs text-slate-400 mb-4 cursor-pointer">
            <input type="checkbox" checked={simulateFail} onChange={(e) => setSimulateFail(e.target.checked)} />
            模拟支付失败（验证失败兜底）
          </label>

          <button onClick={pay} disabled={phase === 'paying' || !store.principal}
            className="w-full py-3 rounded-lg bg-blue-600 text-white font-medium hover:bg-blue-700 transition-colors flex items-center justify-center gap-2 disabled:opacity-60">
            {phase === 'paying' ? <><Loader2 className="w-4 h-4 animate-spin" />支付中…</> : `立即支付 ¥${total.toFixed(1)}`}
          </button>
          {!store.principal && <p className="text-xs text-slate-400 text-center mt-2">购买前请先登录</p>}
        </div>
      )}
    </div>
  );
}
