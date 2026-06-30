import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ShieldCheck, ArrowRight, Ticket, UserPlus, LogIn, Eye, EyeOff } from 'lucide-react';
import type { Store } from '@/hooks/useStore';
import { ApiError } from '@/lib/api';

interface LoginPageProps {
  store: Store;
}

type Tab = 'account' | 'code' | 'register';

export default function LoginPage({ store }: LoginPageProps) {
  const navigate = useNavigate();
  const [tab, setTab] = useState<Tab>('account');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  // 账号登录
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPw, setShowPw] = useState(false);
  // 体验码
  const [code, setCode] = useState('');
  const [phone, setPhone] = useState('');
  const [org, setOrg] = useState('');
  // 注册
  const [name, setName] = useState('');
  const [role, setRole] = useState('yljg');

  const run = async (fn: () => Promise<void>) => {
    setError('');
    setLoading(true);
    try {
      await fn();
      navigate('/');
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '操作失败，请重试');
    } finally {
      setLoading(false);
    }
  };

  const submitLogin = (e: React.FormEvent) => {
    e.preventDefault();
    if (!username.trim() || !password) { setError('请输入账号和密码'); return; }
    run(() => store.login({ username: username.trim(), password }));
  };

  const submitCode = (e: React.FormEvent) => {
    e.preventDefault();
    if (!code.trim()) { setError('请输入体验码'); return; }
    run(() => store.enterCode({ code: code.trim(), phone: phone || undefined, organization: org || undefined }));
  };

  const submitRegister = (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) { setError('请输入名称'); return; }
    run(() => store.registerSaas({ name: name.trim(), phone: phone || undefined, org: org || undefined, role }));
  };

  return (
    <div className="min-h-screen bg-white flex">
      {/* 左侧品牌 */}
      <div className="hidden lg:flex lg:w-1/2 bg-blue-600 items-center justify-center relative overflow-hidden">
        <div className="absolute inset-0 bg-gradient-to-br from-blue-600 to-blue-800" />
        <div className="absolute inset-0 opacity-10">
          <div className="absolute top-20 left-20 w-64 h-64 border border-white/30 rounded-full" />
          <div className="absolute bottom-20 right-20 w-48 h-48 border border-white/20 rounded-full" />
          <div className="absolute top-1/2 left-1/3 w-32 h-32 border border-white/20 rounded-full" />
        </div>
        <div className="relative z-10 text-center px-12">
          <div className="w-16 h-16 rounded-2xl bg-white/15 border border-white/20 flex items-center justify-center mx-auto mb-6">
            <ShieldCheck className="w-8 h-8 text-white" />
          </div>
          <h2 className="text-3xl font-bold text-white mb-3">医保智能审核平台</h2>
          <p className="text-blue-100 text-base leading-relaxed max-w-sm mx-auto">
            Javert 规则审核 + zadig_agent 编码反查双引擎，让病案审核回归精准
          </p>
        </div>
      </div>

      {/* 右侧表单 */}
      <div className="w-full lg:w-1/2 flex items-center justify-center px-6">
        <div className="w-full max-w-sm">
          <div className="lg:hidden text-center mb-8">
            <div className="w-12 h-12 rounded-xl bg-blue-50 border border-blue-100 flex items-center justify-center mx-auto mb-3">
              <ShieldCheck className="w-6 h-6 text-blue-600" />
            </div>
            <h1 className="text-xl font-bold text-slate-800">医保智能审核平台</h1>
          </div>

          {/* Tab 切换 */}
          <div className="flex gap-1 p-1 bg-slate-100 rounded-lg mb-6">
            <button
              onClick={() => { setTab('account'); setError(''); }}
              className={`flex-1 flex items-center justify-center gap-1.5 py-2 rounded-md text-sm font-medium transition-all ${
                tab === 'account' ? 'bg-white text-blue-600 shadow-sm' : 'text-slate-500'
              }`}
            >
              <LogIn className="w-4 h-4" /> 账号登录
            </button>
            <button
              onClick={() => { setTab('code'); setError(''); }}
              className={`flex-1 flex items-center justify-center gap-1.5 py-2 rounded-md text-sm font-medium transition-all ${
                tab === 'code' ? 'bg-white text-blue-600 shadow-sm' : 'text-slate-500'
              }`}
            >
              <Ticket className="w-4 h-4" /> 体验码
            </button>
            <button
              onClick={() => { setTab('register'); setError(''); }}
              className={`flex-1 flex items-center justify-center gap-1.5 py-2 rounded-md text-sm font-medium transition-all ${
                tab === 'register' ? 'bg-white text-blue-600 shadow-sm' : 'text-slate-500'
              }`}
            >
              <UserPlus className="w-4 h-4" /> 注册
            </button>
          </div>

          {tab === 'account' ? (
            <form onSubmit={submitLogin} className="space-y-4">
              <div>
                <label className="block text-slate-600 text-sm font-medium mb-1.5">账号</label>
                <input value={username} onChange={(e) => setUsername(e.target.value)}
                  placeholder="您的 Javert 账号" className="w-full input-blue px-4 py-2.5 text-sm" autoComplete="username" />
              </div>
              <div>
                <label className="block text-slate-600 text-sm font-medium mb-1.5">密码</label>
                <div className="relative">
                  <input type={showPw ? 'text' : 'password'} value={password} onChange={(e) => setPassword(e.target.value)}
                    placeholder="您的 Javert 密码" className="w-full input-blue px-4 py-2.5 pr-10 text-sm" autoComplete="current-password" />
                  <button type="button" onClick={() => setShowPw(!showPw)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600">
                    {showPw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
              {error && <p className="text-red-500 text-sm">{error}</p>}
              <button type="submit" disabled={loading}
                className="w-full py-2.5 rounded-lg bg-blue-600 text-white font-medium text-sm hover:bg-blue-700 transition-colors flex items-center justify-center gap-2 disabled:opacity-60">
                {loading ? '登录中…' : <>登录 <ArrowRight className="w-4 h-4" /></>}
              </button>
              <p className="text-xs text-slate-400 text-center">使用您在 Javert 工作台的账号密码登录</p>
            </form>
          ) : tab === 'code' ? (
            <form onSubmit={submitCode} className="space-y-4">
              <div>
                <label className="block text-slate-600 text-sm font-medium mb-1.5">体验码</label>
                <input value={code} onChange={(e) => setCode(e.target.value)}
                  placeholder="TRIAL-XXXX-XXXX-XXXX" className="w-full input-blue px-4 py-2.5 text-sm font-mono" />
              </div>
              <div>
                <label className="block text-slate-600 text-sm font-medium mb-1.5">手机号 <span className="text-slate-400">(选填)</span></label>
                <input value={phone} onChange={(e) => setPhone(e.target.value)}
                  placeholder="便于我们联系您" className="w-full input-blue px-4 py-2.5 text-sm" />
              </div>
              <div>
                <label className="block text-slate-600 text-sm font-medium mb-1.5">机构 <span className="text-slate-400">(选填)</span></label>
                <input value={org} onChange={(e) => setOrg(e.target.value)}
                  placeholder="您所在的医疗机构" className="w-full input-blue px-4 py-2.5 text-sm" />
              </div>
              {error && <p className="text-red-500 text-sm">{error}</p>}
              <button type="submit" disabled={loading}
                className="w-full py-2.5 rounded-lg bg-blue-600 text-white font-medium text-sm hover:bg-blue-700 transition-colors flex items-center justify-center gap-2 disabled:opacity-60">
                {loading ? '进入中…' : <>进入体验 <ArrowRight className="w-4 h-4" /></>}
              </button>
            </form>
          ) : (
            <form onSubmit={submitRegister} className="space-y-4">
              <div>
                <label className="block text-slate-600 text-sm font-medium mb-1.5">名称</label>
                <input value={name} onChange={(e) => setName(e.target.value)}
                  placeholder="姓名 / 机构名" className="w-full input-blue px-4 py-2.5 text-sm" />
              </div>
              <div>
                <label className="block text-slate-600 text-sm font-medium mb-1.5">机构 <span className="text-slate-400">(选填)</span></label>
                <input value={org} onChange={(e) => setOrg(e.target.value)}
                  placeholder="您所在的医疗机构" className="w-full input-blue px-4 py-2.5 text-sm" />
              </div>
              <div>
                <label className="block text-slate-600 text-sm font-medium mb-1.5">角色</label>
                <select value={role} onChange={(e) => setRole(e.target.value)} className="w-full input-blue px-4 py-2.5 text-sm">
                  <option value="yljg">医疗机构</option>
                  <option value="ybj">医保局</option>
                </select>
              </div>
              {error && <p className="text-red-500 text-sm">{error}</p>}
              <button type="submit" disabled={loading}
                className="w-full py-2.5 rounded-lg bg-blue-600 text-white font-medium text-sm hover:bg-blue-700 transition-colors flex items-center justify-center gap-2 disabled:opacity-60">
                {loading ? '注册中…' : <>注册并进入 <ArrowRight className="w-4 h-4" /></>}
              </button>
            </form>
          )}

          <p className="text-center text-slate-400 text-xs mt-6">
            演示体验码：<span className="font-mono text-slate-500">TRIAL-PKDP-F3VC-VTQB</span>
          </p>
        </div>
      </div>
    </div>
  );
}
