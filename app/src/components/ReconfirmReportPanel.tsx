import { useState } from 'react';
import { ChevronDown, ClipboardCheck, CheckCircle2, AlertTriangle } from 'lucide-react';
import type { ReconfirmNativeResult, ReconfirmSlot } from '@/types/api';

// reconfirm 编码复核报告面板：主诊断 + N 手术逐条 ACCEPT/REJECT。
// REJECT 高亮为需关注项，展开 note_based_reasoning + 证据链。
export default function ReconfirmReportPanel({ result }: { result: ReconfirmNativeResult }) {
  const review = result?.review;
  const slots: { label: string; slot: ReconfirmSlot }[] = [];
  if (review?.main_diagnosis) slots.push({ label: '主诊断', slot: review.main_diagnosis });
  (review?.surgeries ?? []).forEach((s, i) =>
    slots.push({ label: `手术 ${i + 1}`, slot: s }),
  );

  const rejects = slots.filter((s) => s.slot.decision === 'REJECT').length;
  const degraded = result?.status === 'partial_degraded';

  if (slots.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 bg-slate-50 p-8 text-center text-slate-500 text-sm">
        本次复核无可核条目（未传入待复核编码）
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-slate-700 font-medium text-sm">
          <ClipboardCheck className="w-4 h-4" /> AI 编码复核报告（{slots.length} 条）
        </div>
        <div className="text-xs">
          {rejects > 0 ? (
            <span className="text-rose-600 font-medium">{rejects} 条需关注</span>
          ) : (
            <span className="text-emerald-600 font-medium">均有文书支持</span>
          )}
        </div>
      </div>
      {degraded && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-700">
          复核器部分降级（partial_degraded），以下裁决可能偏保守，仅供参考。
        </div>
      )}
      {slots.map(({ label, slot }, i) => (
        <ReconfirmSlotRow key={`${label}-${slot.code}-${i}`} label={label} slot={slot} />
      ))}
    </div>
  );
}

function ReconfirmSlotRow({ label, slot }: { label: string; slot: ReconfirmSlot }) {
  const isReject = slot.decision === 'REJECT';
  const [open, setOpen] = useState(isReject); // REJECT 默认展开
  const ext = slot.external_input;
  const changed = isReject && ext && (ext.code !== slot.code);

  return (
    <div
      className={`rounded-xl border overflow-hidden ${
        isReject ? 'border-rose-300 bg-rose-50/40' : 'border-slate-200 bg-white'
      }`}
    >
      <button onClick={() => setOpen(!open)} className="w-full flex items-center gap-3 p-4 text-left hover:bg-slate-50/60">
        {isReject ? (
          <AlertTriangle className="w-4 h-4 text-rose-500 shrink-0" />
        ) : (
          <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
        )}
        <div className="flex-1 min-w-0">
          <div className="font-medium text-slate-800 text-sm">
            <span className="text-slate-400 mr-1.5">{label}</span>
            {ext?.code} {ext?.name}
          </div>
          {changed && (
            <div className="text-xs text-rose-600 mt-0.5">建议复核编码 → {slot.code} {slot.name}</div>
          )}
        </div>
        <span
          className={`px-2 py-0.5 rounded-full text-xs font-medium border ${
            isReject
              ? 'text-rose-700 bg-rose-100 border-rose-300'
              : 'text-emerald-700 bg-emerald-50 border-emerald-200'
          }`}
        >
          {isReject ? 'REJECT 需关注' : 'ACCEPT 通过'}
        </span>
        <ChevronDown className={`w-4 h-4 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="px-4 pb-4 pt-1 space-y-3 border-t border-slate-100">
          {slot.note_based_reasoning && (
            <div>
              <div className="text-xs font-medium text-slate-400 mb-1">文书依据</div>
              <p className="text-sm text-slate-600 leading-relaxed whitespace-pre-wrap">{slot.note_based_reasoning}</p>
            </div>
          )}
          {(slot.evidence_chain?.length ?? 0) > 0 && (
            <div>
              <div className="text-xs font-medium text-slate-400 mb-1">证据链（{slot.evidence_chain.length}）</div>
              <div className="space-y-2">
                {slot.evidence_chain.map((ev, i) => (
                  <div key={i} className="rounded-lg bg-slate-50 p-2.5 text-sm">
                    <span className="inline-block px-1.5 py-0.5 rounded bg-white text-xs text-slate-500 border border-slate-200 mr-2">
                      {ev.source}
                    </span>
                    <span className="text-slate-600">{ev.text}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
          {slot.decision_reason && (
            <div className="text-xs text-slate-400">决策路径：{slot.decision_reason}</div>
          )}
        </div>
      )}
    </div>
  );
}
