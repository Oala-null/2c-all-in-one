import { useState } from 'react';
import { ChevronDown, FileText, Settings2, ShieldCheck, Wrench } from 'lucide-react';
import type { JavertAuditResult, JavertHit, PatientOverview } from '@/types/api';

// Javert 原生审核明细面板：细类分组 + chip 导航 + 显隐 toggle + 富卡片（规则/判定/门控/推理/证据）。
// 只渲染非 CLEAN（VIOLATION/INCONCLUSIVE）——"多展示多错"，CLEAN 落库但不展示、无「显示干净」。
type RuleMeta = Record<string, { name?: string; category?: string }>;

const MISSING_DOC_TAG = '缺文书'; // Javert verdict_gate「缺文书」标签（待线下核查）

const JAVERT_VERDICT_META: Record<string, { label: string; badge: string; dot: string }> = {
  VIOLATION: { label: '违规', badge: 'text-rose-700 bg-rose-50 border-rose-200', dot: 'bg-rose-500' },
  INCONCLUSIVE: { label: '待核', badge: 'text-amber-700 bg-amber-50 border-amber-200', dot: 'bg-amber-500' },
};

const vU = (r: JavertAuditResult) => (r.verdict || '').toUpperCase();

interface Props {
  results: JavertAuditResult[];
  overview?: PatientOverview | null;
  taskId?: string;
  ruleMeta?: RuleMeta;
  onHit?: (hit: JavertHit) => void;       // US-016：点命中项目 → 打开原文面板定位
  onOpenNotes?: () => void;               // US-016：查阅文书原文 → 打开文书 tab
}

interface Group {
  alias: string;
  anchor: string;
  items: JavertAuditResult[];
  visible: JavertAuditResult[];
  nV: number;
  nI: number;
}

export default function JavertResultPanel({ results, ruleMeta = {}, onHit, onOpenNotes }: Props) {
  const [showInconclusive, setShowInconclusive] = useState(false);
  const [hideMissingDoc, setHideMissingDoc] = useState(true);

  const shownAll = (results ?? []).filter((r) => vU(r) !== 'CLEAN');

  if (shownAll.length === 0) {
    return (
      <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-8 text-center">
        <ShieldCheck className="w-10 h-10 text-emerald-500 mx-auto mb-2" />
        <p className="text-slate-700 font-medium">未发现违规/待核项</p>
        <p className="text-slate-500 text-sm">所选规则下审核通过（通过项不展示）</p>
      </div>
    );
  }

  // 按细类分组（细类来自 ruleMeta.category，缺省「其他」）
  const order: string[] = [];
  const byAlias = new Map<string, JavertAuditResult[]>();
  for (const r of shownAll) {
    const alias = ruleMeta[r.rule_id]?.category || '其他';
    if (!byAlias.has(alias)) {
      byAlias.set(alias, []);
      order.push(alias);
    }
    byAlias.get(alias)!.push(r);
  }
  const visibleOf = (r: JavertAuditResult) => {
    if (vU(r) === 'INCONCLUSIVE' && !showInconclusive) return false;
    if (hideMissingDoc && r.gate_tag === MISSING_DOC_TAG) return false;
    return true;
  };
  const groups: Group[] = order.map((alias, idx) => {
    const items = byAlias.get(alias)!;
    return {
      alias,
      anchor: `vt-${idx}`,
      items,
      visible: items.filter(visibleOf),
      nV: items.filter((r) => vU(r) === 'VIOLATION').length,
      nI: items.filter((r) => vU(r) === 'INCONCLUSIVE').length,
    };
  }).sort((a, b) => b.nV - a.nV || a.alias.localeCompare(b.alias));

  const anyVisible = groups.some((g) => g.visible.length > 0);

  const scrollToGroup = (anchor: string) => {
    const el = document.getElementById(anchor);
    if (el) {
      if (el instanceof HTMLDetailsElement) el.open = true;
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  return (
    <div className="space-y-3">
      {/* sticky 细类导航 chip 行 + 显隐 toggle */}
      <div className="sticky top-16 z-10 -mx-1 px-1 py-2 bg-slate-50/90 backdrop-blur rounded-lg flex items-center flex-wrap gap-2">
        <span className="inline-flex items-center gap-1.5 text-slate-700 font-medium text-sm mr-1">
          <ShieldCheck className="w-4 h-4" /> 审核明细
        </span>
        {groups.map((g) => (
          <button
            key={g.anchor}
            type="button"
            onClick={() => scrollToGroup(g.anchor)}
            title={`${g.alias} — 点击跳到该组`}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-slate-200 bg-white text-xs hover:border-slate-300"
          >
            <span className="text-slate-600">{g.alias}</span>
            <span className="tabular-nums">
              <span className="text-rose-600">{g.nV}</span>
              <span className="text-slate-300">·</span>
              <span className="text-amber-600">{g.nI}</span>
            </span>
          </button>
        ))}
        <label className="ml-auto inline-flex items-center gap-1 text-xs text-slate-500 cursor-pointer" title="默认只看违规；勾选显示 AI 判为「不明」的卡片">
          <input type="checkbox" checked={showInconclusive} onChange={(e) => setShowInconclusive(e.target.checked)} /> 显示不明
        </label>
        <label className="inline-flex items-center gap-1 text-xs text-slate-500 cursor-pointer" title="默认隐藏被 gate 判为「缺文书」的待线下核查项">
          <input type="checkbox" checked={hideMissingDoc} onChange={(e) => setHideMissingDoc(e.target.checked)} /> 隐藏缺文书
        </label>
      </div>

      {groups.map((g) => (
        g.visible.length === 0 ? null : (
          <details key={g.anchor} id={g.anchor} open className="rounded-xl border border-slate-200 bg-slate-50/50">
            <summary className="flex items-center gap-2 px-4 py-2.5 cursor-pointer select-none">
              <span className="font-medium text-slate-700 text-sm">{g.alias}</span>
              <span className="text-xs text-slate-400">{g.nV} 违 · {g.nI} 不明 · 共 {g.items.length} 条</span>
            </summary>
            <div className="px-2 pb-2 space-y-2">
              {g.visible.map((r, i) => (
                <JavertCard
                  key={r.run_id || `${r.rule_id}-${i}`}
                  r={r}
                  meta={ruleMeta[r.rule_id]}
                  onHit={onHit}
                  onOpenNotes={onOpenNotes}
                />
              ))}
            </div>
          </details>
        )
      ))}

      {!anyVisible && (
        <p className="text-center text-sm text-slate-400 py-6">
          当前仅显示「违规」卡片 —— 该病案在此视图下无违规项。勾选上方「显示不明」查看其余裁决。
        </p>
      )}
    </div>
  );
}

function HitRow({ h, onHit, kind }: { h: JavertHit; onHit?: (hit: JavertHit) => void; kind?: 'le' }) {
  const unresolved = !!h.anchor?.unresolved;
  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => onHit?.(h)}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onHit?.(h); } }}
      title={unresolved ? '点击在右侧原文面板定位（未能精确定位，仅切到对应页签）' : '点击在右侧原文面板定位'}
      className="group flex flex-wrap items-center gap-x-2 gap-y-0.5 rounded-lg border border-slate-200 bg-slate-50/60 px-2.5 py-1.5 text-sm cursor-pointer hover:border-blue-300 hover:bg-blue-50/40 focus:outline-none focus:ring-2 focus:ring-blue-200"
    >
      {kind === 'le' && (
        <span className="px-1 py-0.5 rounded bg-slate-200 text-slate-600 text-[11px]">
          {h.source === 'lab' ? '检验' : '检查'}
        </span>
      )}
      {h.code_nat && (
        <code className="text-xs text-slate-500" title={h.code_local ? `院内码 ${h.code_local}` : '无院内码'}>{h.code_nat}</code>
      )}
      <span className="text-slate-700">{h.name}</span>
      {h.matched_fee_name && h.matched_fee_name !== h.name && (
        <span className="text-xs text-slate-400">· {h.matched_fee_name}</span>
      )}
      {h.restriction && <span className="w-full text-xs text-slate-500">限定：{h.restriction}</span>}
      {h.review_note && <span className="w-full text-xs text-amber-600">⚠ {h.review_note}</span>}
      {unresolved && <span className="text-[11px] text-slate-400">（仅切页签）</span>}
    </div>
  );
}

function JavertCard({ r, meta, onHit, onOpenNotes }: {
  r: JavertAuditResult;
  meta?: { name?: string; category?: string };
  onHit?: (hit: JavertHit) => void;
  onOpenNotes?: () => void;
}) {
  const [showTools, setShowTools] = useState(false);
  const vm = JAVERT_VERDICT_META[vU(r)] ?? JAVERT_VERDICT_META.INCONCLUSIVE;
  const toolCalls = r.tool_calls ?? [];
  const hits = r.hits ?? [];
  const fdHits = hits.filter((h) => h.source === 'fee' || h.source === 'drug');
  const leHits = hits.filter((h) => h.source === 'lab' || h.source === 'exam');
  return (
    <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
      {/* 卡片头：规则 + 细类 + 判定/置信/门控/批次徽章 */}
      <div className="flex items-center flex-wrap gap-x-2 gap-y-1 p-4">
        <span className={`w-2 h-2 rounded-full ${vm.dot} shrink-0`} />
        <code className="text-sm font-semibold text-slate-800">{r.rule_id}</code>
        {meta?.name && <span className="text-sm text-slate-500 truncate max-w-[16rem]">{meta.name}</span>}
        <span className="ml-auto text-xs text-slate-400 tabular-nums">置信 {Math.round((r.confidence ?? 0) * 100)}%</span>
        {r.gate_tag && (
          <span
            className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-xs font-medium text-amber-700 bg-amber-50 border border-amber-200"
            title={`确定性 gate 降级：${r.gate_tag}（详见下方推理）`}
          >
            <Settings2 className="w-3 h-3" /> {r.gate_tag}
          </span>
        )}
        {r.batch_tag && (
          <span className="px-1.5 py-0.5 rounded text-xs text-slate-500 bg-slate-100 border border-slate-200">{r.batch_tag}</span>
        )}
        <span className={`px-2 py-0.5 rounded-full text-xs font-medium border ${vm.badge}`}>{vm.label}</span>
      </div>

      {/* 命中项目（费用/药品）+ 指征来源（检验/检查）+ 查阅文书原文 */}
      {(fdHits.length > 0 || leHits.length > 0) && (
        <div className="px-4 pb-2 space-y-2 border-t border-slate-100 pt-3">
          {fdHits.length > 0 && (
            <div>
              <div className="text-xs font-medium text-slate-400 mb-1">命中项目（{fdHits.length}）</div>
              <div className="space-y-1">
                {fdHits.map((h, i) => <HitRow key={i} h={h} onHit={onHit} />)}
              </div>
            </div>
          )}
          {leHits.length > 0 && (
            <div>
              <div className="text-xs font-medium text-slate-400 mb-1">指征来源 · 检验/检查（{leHits.length}）</div>
              <div className="space-y-1">
                {leHits.map((h, i) => <HitRow key={i} h={h} onHit={onHit} kind="le" />)}
              </div>
            </div>
          )}
        </div>
      )}
      <div className="px-4 pb-2">
        <button
          type="button"
          onClick={onOpenNotes}
          className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-200 text-slate-600 text-xs hover:bg-slate-50"
        >
          <FileText className="w-3.5 h-3.5" /> 查阅文书原文
        </button>
      </div>

      {/* 体：AI 推理 + 证据（默认展开）*/}
      <div className="px-4 pb-4 space-y-3 border-t border-slate-100 pt-3">
        {r.reasoning && (
          <div>
            <div className="text-xs font-medium text-slate-400 mb-1">🔎 AI 推理依据</div>
            <p className="text-sm text-slate-600 leading-relaxed whitespace-pre-wrap">{r.reasoning}</p>
          </div>
        )}
        {(r.evidence?.length ?? 0) > 0 && (
          <div>
            <div className="text-xs font-medium text-slate-400 mb-1">证据（{r.evidence!.length}）</div>
            <div className="space-y-2">
              {r.evidence!.map((ev, i) => (
                <div key={i} className="rounded-lg bg-slate-50 p-2.5 text-sm">
                  <span className="inline-block px-1.5 py-0.5 rounded bg-white text-xs text-slate-500 border border-slate-200 mr-2">
                    {ev.source}{ev.locator ? ` · ${ev.locator}` : ''}
                  </span>
                  <span className="text-slate-600">{ev.text}</span>
                </div>
              ))}
            </div>
          </div>
        )}
        {toolCalls.length > 0 && (
          <div>
            <button
              onClick={() => setShowTools((v) => !v)}
              className="inline-flex items-center gap-1 text-xs font-medium text-slate-400 hover:text-slate-600"
            >
              <Wrench className="w-3 h-3" /> 工具调用（{toolCalls.length}）
              <ChevronDown className={`w-3 h-3 transition-transform ${showTools ? 'rotate-180' : ''}`} />
            </button>
            {showTools && (
              <pre className="mt-1 rounded-lg bg-slate-900 text-slate-100 text-xs p-3 overflow-x-auto leading-relaxed">
                {JSON.stringify(toolCalls, null, 2)}
              </pre>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
