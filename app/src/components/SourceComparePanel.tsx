import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { ChevronDown, ChevronUp, Loader2, X } from 'lucide-react';
import { api } from '@/lib/api';
import type { JavertAnchor, RawExam, RawLab, RawNote, RawPatientData } from '@/types/api';

// 原文对照滑出面板：3 tab + 搜索（核心/前缀分级兜底高亮）+ 命中跳转联动（US-014/015/016）。
type SrcTab = 'notes' | 'fees' | 'labs';

interface Props {
  taskId?: string;
  open: boolean;
  onClose: () => void;
  anchor?: JavertAnchor | null;
  data?: RawPatientData | null; // 外部直接喂数据（Mock 跑批）时跳过 api.source 拉取
}

// ===== 分级兜底高亮：①整名 → ②核心(第一个半/全角括号前) → ③核心去尾找最长可命中前缀(≥4) =====
const BRACKET = /[(（【「]/;
function coreTerm(q: string): string {
  const i = q.search(BRACKET);
  return (i > 0 ? q.slice(0, i) : q).trim();
}
function resolveTerm(query: string, hay: string): string {
  const q = (query || '').trim();
  if (!q) return '';
  if (hay.includes(q)) return q;
  const core = coreTerm(q);
  for (let len = core.length; len >= 4; len--) {
    const sub = core.slice(0, len);
    if (sub !== q && hay.includes(sub)) return sub;
  }
  return '';
}

// 高亮：把 text 中的 term 包成 <mark>，按全局 counter 赋递增 id（document order），current 命中高亮加深。
function HL({ text, term, counter, current }: { text: string; term: string; counter: { n: number }; current: number }) {
  if (!term || !text || !text.includes(term)) return <>{text}</>;
  const segs = text.split(term);
  const out: ReactNode[] = [];
  segs.forEach((seg, s) => {
    out.push(seg);
    if (s < segs.length - 1) {
      const mi = counter.n++;
      out.push(
        <mark
          key={mi}
          id={`src-m-${mi}`}
          className={`src-hl rounded px-0.5 ${mi === current ? 'bg-orange-400 text-white' : 'bg-yellow-200 text-slate-800'}`}
        >
          {term}
        </mark>,
      );
    }
  });
  return <>{out}</>;
}
type HLProps = { term: string; counter: { n: number }; current: number };

function groupNotes(notes: RawNote[]): { bucket: string; rows: RawNote[] }[] {
  const out: { bucket: string; rows: RawNote[] }[] = [];
  for (const n of notes) {
    const last = out[out.length - 1];
    if (last && last.bucket === n.bucket) last.rows.push(n);
    else out.push({ bucket: n.bucket || '其他', rows: [n] });
  }
  return out;
}

// 每个 tab 的可搜索/可高亮文本序列（与渲染 HL 的字段、顺序严格一致，保证命中计数/导航对齐）
function tabStrings(tab: SrcTab, data: RawPatientData): string[] {
  if (tab === 'notes') return data.notes.map((n) => n.content);
  if (tab === 'fees') return data.fees.map((f) => f.medins_list_name || '');
  const out: string[] = [];
  data.labs.forEach((l) => { out.push(l.item); out.push(l.result); });
  data.exams.forEach((e) => { out.push(e.item); out.push(e.conclusion); out.push(e.describe); });
  return out;
}

export default function SourceComparePanel({ taskId, open, onClose, anchor, data: dataProp }: Props) {
  const [fetched, setFetched] = useState<RawPatientData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<SrcTab>('notes');
  const [query, setQuery] = useState('');
  const [current, setCurrent] = useState(-1);
  const [total, setTotal] = useState(0);
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const data = dataProp ?? fetched; // 外部喂数据优先，否则按需拉取

  // 首次打开拉取，面板生命周期内复用（外部已喂 data 则跳过）
  useEffect(() => {
    if (dataProp || !taskId) return;
    if (!open || fetched || loading) return;
    let alive = true;
    setLoading(true);
    setError(null);
    api.source(taskId)
      .then((d) => { if (alive) setFetched(d); })
      .catch((e) => { if (alive) setError(e?.message || '加载原文失败'); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [open, taskId, fetched, loading, dataProp]);

  // Esc 关闭
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  // 命中跳转：anchor → 切 tab + 设 query（unresolved 不设 query）+ 滚到 subsection
  useEffect(() => {
    if (!open) return;
    if (!anchor) { setTab('notes'); setQuery(''); return; }
    const t: SrcTab = anchor.tab === 'fees' ? 'fees'
      : anchor.tab === 'labs' || anchor.tab === 'exams' ? 'labs' : 'notes';
    setTab(t);
    setQuery(anchor.unresolved ? '' : (anchor.query || ''));
    if (data && t === 'notes' && anchor.subsection) {
      requestAnimationFrame(() => {
        const root = bodyRef.current;
        if (!root) return;
        const el = root.querySelector(`[data-subsection="${CSS.escape(anchor.subsection!)}"]`);
        if (el) {
          const det = el.closest('details');
          if (det) (det as HTMLDetailsElement).open = true;
          el.scrollIntoView({ block: 'center', behavior: 'smooth' });
        }
      });
    }
  }, [open, anchor, data]);

  const tabCombined = useMemo(() => (data ? tabStrings(tab, data).join('\n') : ''), [tab, data]);
  const matchTerm = query.trim() ? resolveTerm(query, tabCombined) : '';

  // 高亮项重算 → 重置命中计数/当前项（DOM 为准）
  useEffect(() => {
    const marks = bodyRef.current?.querySelectorAll('mark.src-hl');
    const n = marks?.length ?? 0;
    setTotal(n);
    setCurrent(n > 0 ? 0 : -1);
  }, [matchTerm, tab, data]);

  // 当前命中居中滚动
  useEffect(() => {
    if (current < 0) return;
    document.getElementById(`src-m-${current}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }, [current]);

  const jump = (dir: number) => setCurrent((c) => (total ? (c + dir + total) % total : -1));

  if (!open) return null;

  const counter = { n: 0 }; // 每次渲染重置，HL 按 document order 赋 id
  const hl: HLProps = { term: matchTerm, counter, current };
  const TABS: { key: SrcTab; label: string; n: number }[] = [
    { key: 'notes', label: '文书', n: data?.n_notes ?? 0 },
    { key: 'fees', label: '费用', n: data?.n_fees ?? 0 },
    { key: 'labs', label: '检验记录', n: (data?.n_labs ?? 0) + (data?.n_exams ?? 0) },
  ];
  const notFound = !!query.trim() && !matchTerm;

  return (
    <>
      <div className="fixed inset-0 z-30 bg-black/20 lg:hidden" onClick={onClose} />
      <aside className="fixed top-0 right-0 z-40 h-screen w-full sm:w-[480px] lg:w-[560px] bg-white border-l border-slate-200 shadow-xl flex flex-col">
        <div className="flex items-center justify-between px-4 py-3 border-b border-slate-100">
          <div className="text-sm font-semibold text-slate-800 truncate">
            {data?.patient_id ?? ''} · 原文对照
            {data?.main_diagnosis && <span className="ml-2 text-xs font-normal text-slate-400">{data.main_diagnosis}</span>}
          </div>
          <button onClick={onClose} title="关闭 (Esc)" className="p-1 rounded hover:bg-slate-100 text-slate-500 shrink-0">
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* tabs */}
        <div className="flex gap-1 px-3 pt-2">
          {TABS.map((t) => (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={`px-3 py-1.5 rounded-t-lg text-sm ${tab === t.key ? 'bg-slate-100 text-slate-800 font-medium' : 'text-slate-500 hover:text-slate-700'}`}
            >
              {t.label}（{t.n}）
            </button>
          ))}
        </div>

        {/* 搜索 + 上/下一个 */}
        <div className="flex items-center gap-1.5 px-3 py-2 border-b border-slate-100">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); jump(e.shiftKey ? -1 : 1); } }}
            placeholder="搜索当前页签"
            className="flex-1 px-2 py-1 rounded border border-slate-200 text-sm focus:outline-none focus:ring-2 focus:ring-blue-200"
          />
          <span className="text-xs text-slate-400 tabular-nums w-12 text-center">{total ? current + 1 : 0} / {total}</span>
          <button onClick={() => jump(-1)} disabled={!total} title="上一个" className="p-1 rounded hover:bg-slate-100 text-slate-500 disabled:opacity-30">
            <ChevronUp className="w-4 h-4" />
          </button>
          <button onClick={() => jump(1)} disabled={!total} title="下一个" className="p-1 rounded hover:bg-slate-100 text-slate-500 disabled:opacity-30">
            <ChevronDown className="w-4 h-4" />
          </button>
        </div>

        {/* 提示条 */}
        {anchor?.unresolved && (
          <div className="px-4 py-1.5 text-xs text-amber-700 bg-amber-50 border-b border-amber-100">
            未能精确定位到原文片段，已切到对应页签，请人工核对。
          </div>
        )}
        {notFound && !anchor?.unresolved && (
          <div className="px-4 py-1.5 text-xs text-slate-500 bg-slate-50 border-b border-slate-100">
            原文未找到「{query}」（ETL 摘录与原文可能有差异），已切到对应页签。
          </div>
        )}

        <div ref={bodyRef} className="flex-1 overflow-y-auto px-4 py-3 bg-slate-50/40">
          {loading && (
            <div className="flex items-center gap-2 text-slate-400 text-sm py-8 justify-center">
              <Loader2 className="w-4 h-4 animate-spin" /> 加载原文…
            </div>
          )}
          {error && <div className="text-rose-600 text-sm py-8 text-center">{error}</div>}
          {data && !loading && (
            <>
              {tab === 'notes' && <NotesTab groups={groupNotes(data.notes)} hl={hl} />}
              {tab === 'fees' && <FeesTab data={data} hl={hl} />}
              {tab === 'labs' && <LabsTab data={data} hl={hl} />}
            </>
          )}
        </div>
      </aside>
    </>
  );
}

function NotesTab({ groups, hl }: { groups: { bucket: string; rows: RawNote[] }[]; hl: HLProps }) {
  if (groups.length === 0) return <Empty text="无文书记录" />;
  return (
    <div className="space-y-2">
      {groups.map((g, gi) => (
        <details key={gi} open className="rounded-lg border border-slate-200 bg-white">
          <summary className="px-3 py-2 cursor-pointer select-none text-sm font-medium text-slate-700">
            {g.bucket} <span className="text-xs text-slate-400">（{g.rows.length}）</span>
          </summary>
          <div className="px-3 pb-2 space-y-2">
            {g.rows.map((n, i) => (
              <div key={i} data-subsection={n.subsection} className="rounded bg-slate-50 p-2.5">
                <div className="flex items-center gap-2 mb-0.5 text-xs text-slate-400">
                  <span className="text-slate-600">{n.section}{n.subsection ? ` · ${n.subsection}` : ''}</span>
                  {n.ts && <span>{n.ts}</span>}
                </div>
                <p className="text-sm text-slate-600 leading-relaxed whitespace-pre-wrap">
                  <HL text={n.content} {...hl} />
                </p>
              </div>
            ))}
          </div>
        </details>
      ))}
    </div>
  );
}

function FeesTab({ data, hl }: { data: RawPatientData; hl: HLProps }) {
  if (data.fees.length === 0) return <Empty text="无费用记录" />;
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-sm">
        <thead className="bg-slate-50 text-slate-500 text-xs">
          <tr>
            <th className="text-left px-2 py-1.5">日期</th>
            <th className="text-left px-2 py-1.5">项目</th>
            <th className="text-right px-2 py-1.5">次数</th>
            <th className="text-right px-2 py-1.5">单价</th>
            <th className="text-right px-2 py-1.5">金额</th>
          </tr>
        </thead>
        <tbody>
          {data.fees.map((f, i) => (
            <tr key={i} className="border-t border-slate-100">
              <td className="px-2 py-1.5 text-slate-400 whitespace-nowrap">{f.fee_date || ''}</td>
              <td className="px-2 py-1.5 text-slate-700">
                <HL text={f.medins_list_name || ''} {...hl} />
                {f.spec && f.spec !== '-' && <span className="text-xs text-slate-400"> · {f.spec}</span>}
              </td>
              <td className="px-2 py-1.5 text-right tabular-nums">{f.cnt}</td>
              <td className="px-2 py-1.5 text-right tabular-nums text-slate-400">{f.pric}</td>
              <td className="px-2 py-1.5 text-right tabular-nums">{f.det_item_fee_sumamt}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LabsTab({ data, hl }: { data: RawPatientData; hl: HLProps }) {
  if (data.labs.length === 0 && data.exams.length === 0) return <Empty text="无检验/检查记录" />;
  return (
    <div className="space-y-3">
      {data.labs.length > 0 && (
        <div>
          <div className="text-xs font-medium text-slate-400 mb-1">检验（{data.labs.length}）</div>
          <div className="space-y-1">
            {data.labs.map((l: RawLab, i) => (
              <div key={i} className="rounded bg-white border border-slate-200 px-2.5 py-1.5 text-sm">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-slate-700"><HL text={l.item} {...hl} /></span>
                  <span className="tabular-nums text-slate-600"><HL text={l.result} {...hl} />{l.unit}</span>
                  {l.ref && <span className="text-xs text-slate-400">参考 {l.ref}</span>}
                  {l.flag && l.flag !== '正常' && <span className="text-xs text-rose-500">{l.flag}</span>}
                  <span className="ml-auto text-xs text-slate-300">{l.date}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
      {data.exams.length > 0 && (
        <div>
          <div className="text-xs font-medium text-slate-400 mb-1">检查（{data.exams.length}）</div>
          <div className="space-y-1">
            {data.exams.map((e: RawExam, i) => (
              <div key={i} className="rounded bg-white border border-slate-200 px-2.5 py-1.5 text-sm">
                <div className="flex items-center gap-2 mb-0.5">
                  <span className="px-1 py-0.5 rounded bg-slate-100 text-slate-500 text-[11px]">{e.check_type}</span>
                  <span className="text-slate-700"><HL text={e.item} {...hl} /></span>
                  <span className="ml-auto text-xs text-slate-300">{e.date}</span>
                </div>
                {e.conclusion && <p className="text-sm text-slate-600 leading-relaxed"><HL text={e.conclusion} {...hl} /></p>}
                {e.describe && <p className="text-xs text-slate-400 leading-relaxed mt-0.5"><HL text={e.describe} {...hl} /></p>}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function Empty({ text }: { text: string }) {
  return <div className="text-center text-sm text-slate-400 py-8">{text}</div>;
}
