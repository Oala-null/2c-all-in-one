import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Users, Search, Loader2, ShieldCheck, GitCompare, Zap, AlertTriangle, Stethoscope, CircleDot,
} from 'lucide-react';
import type { Store } from '@/hooks/useStore';
import { api, ApiError } from '@/lib/api';
import type { EngineHealth, FormSchema, PatientView } from '@/types/api';

interface Props { store: Store; }

// 一键运行的引擎按钮定义（仅 javert / drg_reconfirm，与后端 runnable_engines 对齐）
const ENGINE_BTN: Record<string, { label: string; icon: typeof ShieldCheck; cls: string }> = {
  javert: { label: 'Javert 审核', icon: ShieldCheck, cls: 'bg-violet-600 hover:bg-violet-700' },
  drg_reconfirm: { label: '编码复核', icon: GitCompare, cls: 'bg-cyan-600 hover:bg-cyan-700' },
};

const PAGE = 60;

export default function PatientsPage({ store }: Props) {
  const navigate = useNavigate();
  const [patients, setPatients] = useState<PatientView[]>([]);
  const [health, setHealth] = useState<Record<string, EngineHealth>>({});
  const [javertRules, setJavertRules] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState('');
  const [shown, setShown] = useState(PAGE);
  const [busy, setBusy] = useState('');         // `${patient_id}:${engine_id}` 运行中
  const [error, setError] = useState('');

  useEffect(() => {
    (async () => {
      try {
        const [ps, hp, jschema] = await Promise.all([
          api.patients(),
          api.enginesHealth().catch(() => ({}) as Record<string, EngineHealth>),
          api.menuSchema('javert').catch(() => null as FormSchema | null),
        ]);
        setPatients(ps);
        setHealth(hp);
        // Javert 一键运行的默认规则集 = 菜单里全部 in_menu 规则
        const rules = (jschema?.fields ?? [])
          .filter((f) => f.type === 'rule_multiselect_tree')
          .flatMap((f) => (f.groups ?? []).flatMap((g) => g.options.map((o) => o.value)));
        setJavertRules(rules);
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return patients;
    return patients.filter(
      (p) => p.patient_id.toLowerCase().includes(q) || (p.dept ?? '').toLowerCase().includes(q),
    );
  }, [patients, query]);

  const isOnline = (eid: string) => !health[eid] || health[eid].online;

  const run = async (p: PatientView, engineId: string) => {
    setError('');
    setBusy(`${p.patient_id}:${engineId}`);
    try {
      const config: Record<string, unknown> =
        engineId === 'javert' ? { patient_id: p.patient_id, rules: javertRules } : { patient_id: p.patient_id };
      const task = await api.createTask({ engine_id: engineId, config });
      await store.refreshPrincipal();
      navigate(`/task/${task.id}`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : '创建任务失败');
      setBusy('');
    }
  };

  const visible = filtered.slice(0, shown);

  return (
    <div className="pt-20 pb-16 px-6 max-w-5xl mx-auto">
      <div className="flex items-center justify-between mb-1">
        <div className="flex items-center gap-2">
          <Users className="w-5 h-5 text-blue-500" />
          <h1 className="text-xl font-bold text-slate-800">病案库</h1>
        </div>
        {/* 引擎在线状态：决定按钮是否可点 */}
        <div className="flex items-center gap-3 text-xs">
          {Object.entries(ENGINE_BTN).map(([eid, b]) => {
            const on = isOnline(eid);
            return (
              <span key={eid} className="flex items-center gap-1.5 text-slate-500">
                <CircleDot className={`w-3.5 h-3.5 ${on ? 'text-emerald-500' : 'text-rose-400'}`} />
                {b.label.replace(' 审核', '')} {on ? '在线' : '离线'}
              </span>
            );
          })}
        </div>
      </div>
      <p className="text-slate-500 text-sm mb-5">
        全部导入患者（{patients.length}）· 点任一患者的按钮即可实时跑 · 引擎离线时按钮置灰
      </p>

      {/* 基础搜索（病案号 / 科室） */}
      <div className="relative mb-4">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
        <input
          value={query}
          onChange={(e) => { setQuery(e.target.value); setShown(PAGE); }}
          placeholder="搜索病案号 / 科室…"
          className="w-full pl-9 pr-3 py-2.5 text-sm rounded-lg border border-slate-200 focus:border-blue-400 focus:outline-none"
        />
      </div>

      {error && (
        <div className="mb-4 flex items-center gap-2 text-sm text-rose-600 bg-rose-50 border border-rose-100 rounded-lg px-3 py-2">
          <AlertTriangle className="w-4 h-4" /> {error}
        </div>
      )}

      {loading ? (
        <div className="pt-16 flex justify-center text-slate-400"><Loader2 className="w-6 h-6 animate-spin" /></div>
      ) : (
        <>
          <div className="text-xs text-slate-400 mb-2">匹配 {filtered.length} 人，显示前 {Math.min(shown, filtered.length)} 人</div>
          <div className="space-y-2">
            {visible.map((p) => {
              const canSecond = Object.values(p.has_precompute).some(Boolean);
              return (
                <div key={p.patient_id}
                  className="rounded-xl border border-slate-200 bg-white p-3.5 flex items-center gap-4 hover:border-blue-200 transition-colors">
                  <div className="w-9 h-9 rounded-lg bg-slate-50 flex items-center justify-center">
                    <Stethoscope className="w-4 h-4 text-slate-400" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="font-medium text-slate-800 truncate">
                      {p.patient_id}{p.name ? ` · ${p.name}` : ''}
                    </div>
                    <div className="flex items-center gap-1.5 mt-1 flex-wrap">
                      {p.dept && <span className="text-xs text-slate-400">{p.dept}</span>}
                      {p.is_demo && <Badge cls="bg-blue-50 text-blue-600">Demo</Badge>}
                      {canSecond && <Badge cls="bg-emerald-50 text-emerald-600"><Zap className="w-3 h-3" />可秒出</Badge>}
                      {p.has_main_surgery
                        ? <Badge cls="bg-slate-100 text-slate-500">含主手术</Badge>
                        : <Badge cls="bg-amber-50 text-amber-600">内科·无手术</Badge>}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    {p.runnable_engines.map((eid) => {
                      const b = ENGINE_BTN[eid];
                      if (!b) return null;
                      const online = isOnline(eid);
                      const noRules = eid === 'javert' && javertRules.length === 0;
                      const running = busy === `${p.patient_id}:${eid}`;
                      const disabled = !online || noRules || busy !== '';
                      const title = !online ? `${b.label} 引擎离线`
                        : noRules ? 'Javert 菜单未就绪（无可用规则）'
                        : `实时运行 ${b.label}`;
                      return (
                        <button key={eid} onClick={() => run(p, eid)} disabled={disabled}
                          title={title}
                          className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-white text-xs font-medium transition-colors disabled:opacity-40 disabled:cursor-not-allowed ${b.cls}`}>
                          {running ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <b.icon className="w-3.5 h-3.5" />}
                          {b.label}
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>

          {shown < filtered.length && (
            <div className="mt-5 flex justify-center">
              <button onClick={() => setShown((s) => s + PAGE)}
                className="px-5 py-2 rounded-lg border border-slate-200 text-slate-600 text-sm hover:bg-slate-50">
                显示更多（还有 {filtered.length - shown} 人）
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Badge({ cls, children }: { cls: string; children: React.ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium ${cls}`}>
      {children}
    </span>
  );
}
