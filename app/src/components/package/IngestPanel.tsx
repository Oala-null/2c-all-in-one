import { useMemo, useState } from 'react';
import {
  Upload, FileSpreadsheet, ShieldCheck, Download, FileCode2, ArrowRight,
  AlertTriangle, Check, Sparkles, Database, CornerDownRight,
} from 'lucide-react';
import {
  parseCsv, sampleParsed, profileColumns, applyDesensitize, alignHeaders, STANDARD_FIELDS,
} from '@/lib/packageMock';
import type { ColumnProfile, DesensitizeStrategy, ParsedDataset } from '@/types';

// 自助数据接入：上传 → EDA + 规则脱敏（必经隐私闸）→ 三路字段对齐 → 入库（P≤M 校验）。纯前端无模型。
interface Props {
  remaining: number;
  onIngested: (patientCount: number) => void;
  onGotoStore: () => void;
}

type Step = 'upload' | 'desensitize' | 'align';
const STRATEGY_LABEL: Record<DesensitizeStrategy, string> = { keep: '保留', hash: '哈希', redact: '打码' };
const PII_LABEL: Record<string, string> = { idcard: '身份证', phone: '手机', email: '邮箱', zipcode: '邮编' };

function download(filename: string, content: string) {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}
const toCsv = (headers: string[], rows: string[][]) => [headers.join(','), ...rows.map((r) => r.join(','))].join('\n');

export default function IngestPanel({ remaining, onIngested, onGotoStore }: Props) {
  const [step, setStep] = useState<Step>('upload');
  const [filename, setFilename] = useState('');
  const [ds, setDs] = useState<ParsedDataset | null>(null);
  const [profiles, setProfiles] = useState<ColumnProfile[]>([]);
  const [strategies, setStrategies] = useState<Record<string, DesensitizeStrategy>>({});
  const [aiDeep, setAiDeep] = useState(false);

  const loadDataset = (parsed: ParsedDataset, fname: string) => {
    setFilename(fname);
    setDs(parsed);
    const prof = profileColumns(parsed);
    setProfiles(prof);
    setStrategies(Object.fromEntries(prof.map((p) => [p.col, p.suggested])));
    setStep('desensitize');
  };

  const onFile = async (file: File) => {
    const isCsv = /\.csv$/i.test(file.name);
    if (isCsv) {
      const text = await file.text();
      loadDataset(parseCsv(text), file.name);
    } else {
      // xlsx/xml/pdf 演示回退内置样例（前端不引二进制解析依赖；真解析走后端）
      loadDataset(sampleParsed(), file.name);
    }
  };

  const desensitized = useMemo(() => (ds ? applyDesensitize(ds, strategies) : null), [ds, strategies]);

  if (step === 'upload') {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8">
        <div className="max-w-md mx-auto text-center">
          <div className="w-14 h-14 rounded-2xl bg-blue-50 flex items-center justify-center mx-auto mb-4">
            <Upload className="w-7 h-7 text-blue-500" />
          </div>
          <h3 className="font-semibold text-slate-800 mb-1">上传病案数据</h3>
          <p className="text-slate-500 text-sm mb-5">支持 Excel(.xlsx) / CSV / XML / PDF；上传后将做列画像与规则脱敏</p>
          <label className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 cursor-pointer">
            <FileSpreadsheet className="w-4 h-4" /> 选择文件
            <input type="file" accept=".xlsx,.csv,.xml,.pdf" className="hidden"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); }} />
          </label>
          <button onClick={() => loadDataset(sampleParsed(), '示例数据.csv')} className="block mx-auto mt-3 text-xs text-slate-400 hover:text-blue-500">
            或使用内置示例数据
          </button>
        </div>
      </div>
    );
  }

  if (step === 'desensitize' && ds) {
    return (
      <div className="space-y-4">
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex items-center gap-2 mb-1">
            <ShieldCheck className="w-5 h-5 text-emerald-500" />
            <h3 className="font-semibold text-slate-800">列画像 + 规则脱敏</h3>
            <span className="text-xs text-slate-400 ml-auto">{filename} · {ds.rows.length} 行 · {ds.headers.length} 列</span>
          </div>
          <p className="text-xs text-slate-400 mb-4">纯确定性代码（无模型）：dtype / 唯一值 / 样本 / 正则命中身份证·手机·邮箱·邮编</p>

          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-xs text-slate-500 bg-slate-50">
                <tr>
                  <th className="text-left px-2 py-1.5">列名</th>
                  <th className="text-left px-2 py-1.5">类型</th>
                  <th className="text-right px-2 py-1.5">唯一值</th>
                  <th className="text-left px-2 py-1.5">样本</th>
                  <th className="text-left px-2 py-1.5">敏感</th>
                  <th className="text-left px-2 py-1.5">脱敏策略</th>
                </tr>
              </thead>
              <tbody>
                {profiles.map((p) => (
                  <tr key={p.col} className="border-t border-slate-100">
                    <td className="px-2 py-1.5 font-medium text-slate-700">{p.col}</td>
                    <td className="px-2 py-1.5 text-slate-400">{p.dtype}</td>
                    <td className="px-2 py-1.5 text-right tabular-nums text-slate-500">{p.nUnique}</td>
                    <td className="px-2 py-1.5 text-slate-400 text-xs max-w-[180px] truncate">{p.topSamples.join(' · ') || '—'}</td>
                    <td className="px-2 py-1.5">
                      {p.piiHit ? <span className="text-[11px] px-1.5 py-0.5 rounded bg-rose-50 text-rose-600 border border-rose-100">{PII_LABEL[p.piiHit]}</span> : <span className="text-slate-300">—</span>}
                    </td>
                    <td className="px-2 py-1.5">
                      <select value={strategies[p.col]} onChange={(e) => setStrategies((s) => ({ ...s, [p.col]: e.target.value as DesensitizeStrategy }))}
                        className="input-blue px-2 py-1 text-xs">
                        {(['keep', 'hash', 'redact'] as const).map((k) => <option key={k} value={k}>{STRATEGY_LABEL[k]}</option>)}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* AI 深度脱敏开关（默认关 + 边界文案）*/}
          <div className="mt-4 flex items-start gap-3 rounded-lg bg-slate-50 p-3">
            <button onClick={() => setAiDeep((v) => !v)}
              className={`mt-0.5 w-9 h-5 rounded-full transition-colors shrink-0 ${aiDeep ? 'bg-blue-500' : 'bg-slate-300'}`}>
              <span className={`block w-4 h-4 bg-white rounded-full transition-transform ${aiDeep ? 'translate-x-4' : 'translate-x-0.5'}`} />
            </button>
            <div className="text-xs">
              <div className="font-medium text-slate-700 flex items-center gap-1"><Sparkles className="w-3.5 h-3.5 text-blue-400" />AI 深度脱敏（默认关闭）</div>
              <p className="text-slate-400 mt-0.5">规则脱敏仅覆盖模式化 PII（身份证/手机/邮箱/邮编）。自由文书中的姓名/地址等<strong>非模式化 PII</strong> 需模型识别，规则无法覆盖。{aiDeep && <span className="text-blue-500">（已开启，演示占位）</span>}</p>
            </div>
          </div>
        </div>

        {/* 脱敏预览 + 下载 */}
        {desensitized && (
          <div className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex items-center justify-between mb-3">
              <span className="text-sm font-medium text-slate-700">脱敏后预览（前 3 行）</span>
              <div className="flex gap-2">
                <button onClick={() => { download('脱敏数据.csv', toCsv(desensitized.headers, desensitized.rows)); download('标准模板.csv', STANDARD_FIELDS.join(',')); }}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 text-slate-600 text-xs hover:bg-slate-50">
                  <Download className="w-3.5 h-3.5" /> 下载脱敏数据+标准模板
                </button>
                <button onClick={() => download('平台接入字段规格.md', apiDoc())}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 text-slate-600 text-xs hover:bg-slate-50">
                  <FileCode2 className="w-3.5 h-3.5" /> 下载 API 接口文档
                </button>
              </div>
            </div>
            <div className="overflow-x-auto text-xs">
              <table className="w-full">
                <thead className="text-slate-400 bg-slate-50"><tr>{desensitized.headers.map((h) => <th key={h} className="text-left px-2 py-1">{h}</th>)}</tr></thead>
                <tbody>
                  {desensitized.rows.slice(0, 3).map((r, i) => (
                    <tr key={i} className="border-t border-slate-100">{r.map((v, j) => <td key={j} className="px-2 py-1 text-slate-500 max-w-[140px] truncate">{v}</td>)}</tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        <div className="flex justify-end">
          <button onClick={() => setStep('align')}
            className="flex items-center gap-1.5 px-5 py-2.5 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700">
            确认脱敏，进入字段对齐 <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    );
  }

  // step align
  if (step === 'align' && desensitized) {
    return <AlignStep ds={desensitized} remaining={remaining} onIngested={onIngested} onGotoStore={onGotoStore} />;
  }
  return null;
}

function AlignStep({ ds, remaining, onIngested, onGotoStore }: { ds: ParsedDataset; remaining: number; onIngested: (p: number) => void; onGotoStore: () => void }) {
  const align = useMemo(() => alignHeaders(ds.headers), [ds.headers]);
  const [route, setRoute] = useState<'auto' | 'mapping' | 'api'>(align.mode === 'auto' ? 'auto' : 'mapping');
  const [map, setMap] = useState<Record<string, string>>(() => ({ ...align.matched }));

  const p = ds.patientCount;
  const over = p > remaining;

  const ingest = () => { if (!over) onIngested(p); };

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-slate-200 bg-white p-5">
        <div className="flex items-center gap-2 mb-3">
          <Database className="w-5 h-5 text-blue-500" />
          <h3 className="font-semibold text-slate-800">字段对齐</h3>
          {align.mode === 'auto'
            ? <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-600 ml-2">已自动对齐，可跳过</span>
            : <span className="text-xs px-2 py-0.5 rounded-full bg-amber-50 text-amber-600 ml-2">部分命中，需确认映射</span>}
        </div>

        <div className="flex gap-2 mb-4">
          {([['auto', '模板对齐'], ['mapping', '字段映射'], ['api', 'API 直推']] as const).map(([k, label]) => (
            <button key={k} onClick={() => setRoute(k)} disabled={k === 'auto' && align.mode !== 'auto'}
              className={`px-3 py-1.5 rounded-lg text-sm border transition-all disabled:opacity-40 ${
                route === k ? 'border-blue-400 bg-blue-50 text-blue-700' : 'border-slate-200 text-slate-600 hover:bg-slate-50'
              }`}>{label}</button>
          ))}
        </div>

        {route === 'auto' && (
          <div className="text-sm text-slate-600">
            <div className="flex items-center gap-1.5 text-emerald-600 mb-2"><Check className="w-4 h-4" /> 表头与标准字段全部命中，已自动解映射</div>
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(align.matched).map(([std, col]) => (
                <span key={std} className="text-xs px-1.5 py-0.5 rounded bg-slate-50 text-slate-500 border border-slate-100">{std} ← {col}</span>
              ))}
            </div>
          </div>
        )}

        {route === 'mapping' && (
          <div className="space-y-2">
            <p className="text-xs text-slate-400 mb-1">为每个标准字段选择来源列（已预填可信猜测，缺失项需补全）</p>
            {STANDARD_FIELDS.map((std) => (
              <div key={std} className="flex items-center gap-3 text-sm">
                <span className="w-24 text-slate-600 shrink-0 flex items-center gap-1"><CornerDownRight className="w-3 h-3 text-slate-300" />{std}</span>
                <select value={map[std] ?? ''} onChange={(e) => setMap((m) => ({ ...m, [std]: e.target.value }))}
                  className={`flex-1 input-blue px-2 py-1.5 text-sm ${!map[std] ? 'border-amber-300' : ''}`}>
                  <option value="">未映射</option>
                  {ds.headers.map((h) => <option key={h} value={h}>{h}</option>)}
                </select>
              </div>
            ))}
          </div>
        )}

        {route === 'api' && (
          <div className="text-sm text-slate-600 space-y-2">
            <p>机构系统按平台标准字段规格直接推送数据，<strong>不走此 UI</strong>（离线/异步对接）。</p>
            <p className="text-xs text-slate-400">请下载「API 接口文档」交由机构信息科对接。本任务可改用模板对齐 / 字段映射入库。</p>
          </div>
        )}
      </div>

      {/* 入库 + 超份数校验 */}
      <div className={`rounded-xl border p-5 ${over ? 'border-rose-200 bg-rose-50' : 'border-slate-200 bg-white'}`}>
        {over ? (
          <div className="flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-rose-500 mt-0.5 shrink-0" />
            <div className="flex-1">
              <div className="font-medium text-slate-800">份数不足</div>
              <p className="text-sm text-rose-600 mt-0.5">本次导入 {p} 个患者，剩 {remaining} 份，超出 {p - remaining} 份，请购买后再跑。</p>
              <button onClick={onGotoStore} className="mt-3 px-4 py-2 rounded-lg bg-rose-500 text-white text-sm font-medium hover:bg-rose-600">去商城购买</button>
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-between">
            <div className="text-sm text-slate-600">
              解析出 <span className="font-bold text-slate-800 tabular-nums">{p}</span> 个患者 · 剩余 <span className="font-bold text-slate-800 tabular-nums">{remaining}</span> 份，份数充足
            </div>
            <button onClick={ingest} disabled={route === 'api'}
              className="flex items-center gap-1.5 px-5 py-2.5 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-40">
              <Database className="w-4 h-4" /> 一键入库
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function apiDoc(): string {
  return [
    '# 医保审核平台 · 数据接入字段规格',
    '',
    '机构系统按以下标准字段推送病案数据（JSON / CSV）。',
    '',
    '| 字段 | 说明 | 必填 |',
    '|---|---|---|',
    ...STANDARD_FIELDS.map((f) => `| ${f} | ${f} | 是 |`),
    '',
    '推送前请完成本地规则脱敏（身份证/手机/邮箱/邮编打码，住院号哈希）。',
  ].join('\n');
}
