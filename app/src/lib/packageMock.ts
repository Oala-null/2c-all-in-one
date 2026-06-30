// package-audit-flow Mock 数据层：激活码份数钱包 + 跑批编排 + 自助接入（EDA/规则脱敏）。
// 全部 localStorage 持久化 + useSyncExternalStore 订阅；纯前端无模型。
// TODO(BFF): 真接口就绪后逐个替换为 lib/api 调用（命名见 bff/README.md：激活码签发/份数扣减/批量多引擎编排/批次聚合），调用方不变。
import { useSyncExternalStore } from 'react';
import type {
  ActivationCode, BatchStats, BatchTask, CaseResult, ColumnProfile,
  DesensitizeStrategy, ParsedDataset, PatientDetail, PiiKind, PresetPackage,
} from '@/types';
import {
  caseSeeds, findSubItem, hasEngine, javertResultPool, overviewTemplate,
  packageUnitPrice, reconfirmTemplate, sampleDataset, seedActivationCodes, sourceTemplate,
} from '@/data/mockData';
import type { JavertAuditResult, ReconfirmNativeResult } from '@/types/api';

const CODES_KEY = 'pkg_activation_codes';
const TASKS_KEY = 'pkg_batch_tasks';
const HASH_SALT = 'yibao-2c-demo-salt'; // 同盐确定性 → 跨表患者键可连接（D5）

// ===== 订阅 + 缓存快照（useSyncExternalStore 要求引用稳定）=====
const listeners = new Set<() => void>();
function emit() { listeners.forEach((l) => l()); }
function subscribe(l: () => void) { listeners.add(l); return () => { listeners.delete(l); }; }

let codesCache: ActivationCode[] | null = null;
let tasksCache: BatchTask[] | null = null;

function codes(): ActivationCode[] {
  if (codesCache == null) {
    const raw = localStorage.getItem(CODES_KEY);
    codesCache = raw != null ? (JSON.parse(raw) as ActivationCode[]) : [...seedActivationCodes];
    if (raw == null) localStorage.setItem(CODES_KEY, JSON.stringify(codesCache));
  }
  return codesCache;
}
function tasks(): BatchTask[] {
  if (tasksCache == null) {
    const raw = localStorage.getItem(TASKS_KEY);
    tasksCache = raw != null ? (JSON.parse(raw) as BatchTask[]) : [];
  }
  return tasksCache;
}
function persistCodes(next: ActivationCode[]) { codesCache = next; localStorage.setItem(CODES_KEY, JSON.stringify(next)); emit(); }
function persistTasks(next: BatchTask[]) { tasksCache = next; localStorage.setItem(TASKS_KEY, JSON.stringify(next)); emit(); }

// ===== React 订阅 hooks =====
export function useActivationCodes(): ActivationCode[] { return useSyncExternalStore(subscribe, codes, codes); }
export function useBatchTasks(): BatchTask[] { return useSyncExternalStore(subscribe, tasks, tasks); }
// 数值快照：useSyncExternalStore 用 Object.is 比较，原始数返回即可（无需缓存引用）。
function balanceSnapshot(): number {
  return codes().reduce((a, c) => a + Math.max(0, c.quotaTotal - c.quotaUsed), 0);
}
export function useSharesBalance(): number { return useSyncExternalStore(subscribe, balanceSnapshot, balanceSnapshot); }

// ===== 激活码：签发 / 校验 / 扣份 =====
function genCode(): string {
  const s = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  let out = '';
  for (let i = 0; i < 8; i++) out += s[Math.floor(Math.random() * s.length)];
  return `AUTH-${out}`;
}

// 签发：支付成功后调用。承载 {套餐细项集, 份数 N, 已用, 单价, 有效期}。
export function issueActivationCode(pkg: { name: string; subItemIds: string[]; unitPrice: number }, quota: number): ActivationCode {
  const now = new Date();
  const expiry = new Date(now.getFullYear() + 1, now.getMonth(), now.getDate());
  const code: ActivationCode = {
    code: genCode(),
    packageName: pkg.name,
    subItemIds: pkg.subItemIds,
    quotaTotal: quota,
    quotaUsed: 0,
    unitPrice: pkg.unitPrice,
    issuedAt: now.toISOString(),
    expiry: expiry.toISOString().slice(0, 10),
  };
  persistCodes([code, ...codes()]);
  return code;
}

export function getCode(code: string): ActivationCode | null {
  return codes().find((c) => c.code === code.trim().toUpperCase()) ?? null;
}

// 校验：存在 + 未过期 + 有剩余份数。
export function validateCode(code: string): { ok: true; code: ActivationCode } | { ok: false; reason: string } {
  const c = getCode(code);
  if (!c) return { ok: false, reason: '激活码不存在，请检查输入' };
  if (new Date(c.expiry) < new Date(new Date().toDateString())) return { ok: false, reason: `激活码已于 ${c.expiry} 过期` };
  if (c.quotaTotal - c.quotaUsed <= 0) return { ok: false, reason: '该激活码份数已用尽，请购买' };
  return { ok: true, code: c };
}

export function remaining(code: ActivationCode): number { return Math.max(0, code.quotaTotal - code.quotaUsed); }

// 扣份：跑完按成功患者数扣（每患者 1 份）。
function deductShares(code: string, k: number) {
  persistCodes(codes().map((c) => (c.code === code ? { ...c, quotaUsed: Math.min(c.quotaTotal, c.quotaUsed + k) } : c)));
}

// ===== 跑批任务 =====
export function createBatchTask(code: ActivationCode, name: string): BatchTask {
  const t: BatchTask = {
    id: `batch-${Date.now().toString(36)}-${Math.floor(Math.random() * 1e4).toString(36)}`,
    name: name || `${code.packageName} 审核任务`,
    code: code.code,
    subItemIds: code.subItemIds,
    status: 'pending',
    createdAt: new Date().toISOString(),
    patientCount: 0,
    cases: [],
  };
  persistTasks([t, ...tasks()]);
  return t;
}

export function getTask(id: string): BatchTask | null { return tasks().find((t) => t.id === id) ?? null; }

export function updateTask(id: string, patch: Partial<BatchTask>) {
  persistTasks(tasks().map((t) => (t.id === id ? { ...t, ...patch } : t)));
}

// 入库：写入患者数 P（超剩余份数由调用方先拦截）。
export function setIngested(id: string, patientCount: number) {
  updateTask(id, { patientCount, status: 'ingesting' });
}

// 完成跑批：生成 K 病案 + 批次统计，扣份。幂等——已完成则直接返回（防 StrictMode/重入双扣份）。
export function completeBatch(id: string): BatchTask | null {
  const t = getTask(id);
  if (!t) return null;
  if (t.status === 'completed') return t;
  const cases = genCases(t.patientCount);
  const stats = genStats(cases, t.subItemIds);
  deductShares(t.code, cases.length); // 每患者 1 份
  updateTask(id, { status: 'completed', cases, stats });
  return getTask(id);
}

function genCases(p: number): CaseResult[] {
  const out: CaseResult[] = [];
  for (let i = 0; i < p; i++) {
    const seed = caseSeeds[i % caseSeeds.length];
    const n = i + 1;
    out.push({ ...seed, id: `P${String(n).padStart(4, '0')}`, caseNo: `BA-2026-${String(n).padStart(4, '0')}` });
  }
  return out;
}

const round = (n: number, d = 2) => Math.round(n * 10 ** d) / 10 ** d;

function genStats(cases: CaseResult[], subItemIds: string[]): BatchStats {
  const total = cases.length || 1;
  const violationCases = cases.filter((c) => c.violationCount > 0).length;
  const highRiskCases = cases.filter((c) => c.riskScore >= 70).length;
  const totalViolations = cases.reduce((a, c) => a + c.violationCount, 0);

  // 科室/DRG 分布：从病案真实聚合
  const byDept = new Map<string, number>();
  const byDrg = new Map<string, number>();
  for (const c of cases) {
    byDept.set(c.dept, (byDept.get(c.dept) ?? 0) + c.violationCount);
    byDrg.set(c.drgGroup, (byDrg.get(c.drgGroup) ?? 0) + 1);
  }
  const deptRanking = [...byDept].filter(([, n]) => n > 0).map(([dept, count]) => ({ dept, count })).sort((a, b) => b.count - a.count).slice(0, 6);
  const drgDist = [...byDrg].map(([group, count]) => ({ group, count })).sort((a, b) => b.count - a.count).slice(0, 6);

  // 违规类型分布：仅展示购买分类对应类型，按总违规数加权
  const cats = new Set(subItemIds.map((id) => findSubItem(id)?.categoryId));
  const typeBuckets: { type: string; w: number }[] = [];
  if (cats.has('compliance')) typeBuckets.push({ type: '重复收费', w: 3 }, { type: '项目串换', w: 2 }, { type: '虚构服务', w: 1 }, { type: '超限用药', w: 2 });
  if (cats.has('rationality')) typeBuckets.push({ type: '过度检查', w: 2 }, { type: '超量用药', w: 1 });
  if (cats.has('coding')) typeBuckets.push({ type: '编码高套', w: 2 });
  if (typeBuckets.length === 0) typeBuckets.push({ type: '其他', w: 1 });
  const wSum = typeBuckets.reduce((a, b) => a + b.w, 0);
  const violationTypeDist = typeBuckets.map((b) => ({ type: b.type, count: Math.round((totalViolations * b.w) / wSum) }));

  // 费用结构（Mock 占位）
  const feeStructure = [
    { category: '药品费', amount: 32 }, { category: '耗材费', amount: 26 },
    { category: '检查费', amount: 18 }, { category: '治疗费', amount: 16 }, { category: '其他', amount: 8 },
  ];

  // 可补充服务推荐：未购买分类的旗舰细项
  const recommendations: BatchStats['recommendations'] = [];
  for (const cat of ['coding', 'compliance', 'rationality', 'analysis']) {
    if (!cats.has(cat)) {
      const flag = { coding: 'cd-main', compliance: 'cm-dup', rationality: 'rt-exam', analysis: 'fa-struct' }[cat]!;
      const s = findSubItem(flag);
      if (s) recommendations.push({ subItemId: flag, name: s.name, reason: `本批次未覆盖「${s.categoryName}」，加购可发现更多疑点` });
    }
  }

  return {
    totalCases: cases.length,
    violationCases,
    violationRate: round(violationCases / total),
    highRiskCases,
    avgCmi: 1.28, // ponytail: 占位，真值需后端 DRG 分组 + 权重表（OQ）
    avgProfitLoss: Math.round(cases.reduce((a, c) => a + c.profitLoss, 0) / total),
    violationTypeDist,
    deptRanking,
    drgDist,
    feeStructure,
    recommendations,
  };
}

// ===== 单患者多引擎合并详情（按购买细项过滤展示）=====
export function getPatientDetail(task: BatchTask, caseId: string): PatientDetail | null {
  const c = task.cases.find((x) => x.id === caseId);
  if (!c) return null;

  let javert: JavertAuditResult[] | undefined;
  if (hasEngine(task.subItemIds, 'javert')) {
    const purchasedRuleIds = new Set(
      task.subItemIds.map((id) => findSubItem(id)?.binding).filter((b) => b?.engine === 'javert').map((b) => b!.ruleId),
    );
    javert = javertResultPool.filter((r) => purchasedRuleIds.has(r.rule_id)).map((r) => ({ ...r, patient_id: c.id }));
  }

  let reconfirm: ReconfirmNativeResult | undefined;
  if (hasEngine(task.subItemIds, 'reconfirm')) {
    const wantMain = task.subItemIds.includes('cd-main');
    const wantSurg = task.subItemIds.includes('cd-surg');
    reconfirm = {
      ...reconfirmTemplate,
      patient_id: c.id,
      review: {
        main_diagnosis: wantMain ? reconfirmTemplate.review.main_diagnosis : null,
        surgeries: wantSurg ? reconfirmTemplate.review.surgeries : [],
      },
    };
  }

  return {
    case: c,
    overview: overviewTemplate(c),
    javert,
    reconfirm,
    source: { ...sourceTemplate, patient_id: c.id, main_diagnosis: c.mainDiagnosis },
    consumedShares: 1,
  };
}

// JavertResultPanel 需要的 ruleMeta（rule_id → {name, category}），从购买细项派生。
export function javertRuleMeta(subItemIds: string[]): Record<string, { name?: string; category?: string }> {
  const meta: Record<string, { name?: string; category?: string }> = {};
  for (const id of subItemIds) {
    const s = findSubItem(id);
    if (s?.binding.engine === 'javert' && s.binding.ruleId) meta[s.binding.ruleId] = { name: s.name, category: s.categoryName };
  }
  return meta;
}

// ===== 自助数据接入：CSV 解析 + EDA + 规则脱敏（纯前端无模型）=====

// 朴素 CSV 解析（演示足够；复杂转义场景后端解析）。ponytail: 不引 papaparse，几行够用。
export function parseCsv(text: string): ParsedDataset {
  const lines = text.split(/\r?\n/).filter((l) => l.trim() !== '');
  if (lines.length === 0) return { headers: [], rows: [], patientCount: 0 };
  const split = (l: string) => l.split(',').map((x) => x.trim());
  const headers = split(lines[0]);
  const rows = lines.slice(1).map(split);
  return { headers, rows, patientCount: distinctPatientCount(headers, rows) };
}

// 上传非 CSV（xlsx/xml/pdf）时回退内置样例（演示用，无前端 xlsx 解析依赖）。
export function sampleParsed(): ParsedDataset {
  return { headers: sampleDataset.headers, rows: sampleDataset.rows.map((r) => [...r]), patientCount: distinctPatientCount(sampleDataset.headers, sampleDataset.rows) };
}

// 患者键去重 = 可跑份数 P。患者键列：含「住院号/病案号/患者」者，缺省取第一列。
function patientKeyIndex(headers: string[]): number {
  const i = headers.findIndex((h) => /住院号|病案号|患者|patient/i.test(h));
  return i >= 0 ? i : 0;
}
function distinctPatientCount(headers: string[], rows: string[][]): number {
  if (rows.length === 0) return 0;
  const k = patientKeyIndex(headers);
  return new Set(rows.map((r) => r[k])).size;
}

const RE = {
  int: /^-?\d+$/, float: /^-?\d+\.\d+$/, date: /^\d{4}[-/]\d{1,2}[-/]\d{1,2}/,
};
const PII: { kind: PiiKind; re: RegExp }[] = [
  { kind: 'idcard', re: /^(\d{17}[\dXx]|\d{15})$/ },
  { kind: 'phone', re: /^1[3-9]\d{9}$/ },
  { kind: 'email', re: /^[^@\s]+@[^@\s]+\.[^@\s]+$/ },
  { kind: 'zipcode', re: /^\d{6}$/ },
];

function detectDtype(vals: string[]): ColumnProfile['dtype'] {
  const nz = vals.filter((v) => v !== '');
  if (nz.length === 0) return 'string';
  const all = (re: RegExp) => nz.every((v) => re.test(v));
  if (all(RE.int)) return 'integer';
  if (all(RE.float) || nz.every((v) => RE.int.test(v) || RE.float.test(v))) return 'float';
  if (all(RE.date)) return 'date';
  return 'string';
}

function detectPii(vals: string[]): PiiKind | null {
  const nz = vals.filter((v) => v !== '');
  if (nz.length === 0) return null;
  for (const { kind, re } of PII) {
    const hit = nz.filter((v) => re.test(v)).length / nz.length;
    if (hit >= 0.6) return kind;
  }
  return null;
}

function topSamples(vals: string[], k = 3): string[] {
  const freq = new Map<string, number>();
  for (const v of vals) if (v !== '') freq.set(v, (freq.get(v) ?? 0) + 1);
  return [...freq].sort((a, b) => b[1] - a[1]).slice(0, k).map(([v]) => v);
}

function suggestStrategy(col: string, pii: PiiKind | null, nUnique: number, n: number): DesensitizeStrategy {
  if (pii) return 'redact'; // 模式化 PII（身份证/手机/邮箱/邮编）打码
  if (/号|编号|id|key|卡/i.test(col) && nUnique >= n * 0.9) return 'hash'; // 住院号等标识 → 哈希保连接
  return 'keep';
}

// EDA：每列 dtype / n_unique / top-k 样本 / PII 命中 / 建议策略（纯确定性，无模型）。
export function profileColumns(ds: ParsedDataset): ColumnProfile[] {
  return ds.headers.map((col, i) => {
    const vals = ds.rows.map((r) => r[i] ?? '');
    const nUnique = new Set(vals.filter((v) => v !== '')).size;
    const pii = detectPii(vals);
    return {
      col,
      dtype: detectDtype(vals),
      nUnique,
      topSamples: topSamples(vals),
      piiHit: pii,
      suggested: suggestStrategy(col, pii, nUnique, ds.rows.length || 1),
    };
  });
}

// djb2 + 盐 → 8 位 hex；同盐确定性，跨表同值同哈希。
function djb2(s: string): string {
  let h = 5381;
  for (let i = 0; i < s.length; i++) h = (((h << 5) + h) + s.charCodeAt(i)) >>> 0;
  return h.toString(16).padStart(8, '0');
}
function redact(v: string): string {
  if (v.length <= 2) return '*'.repeat(v.length || 1);
  return v.slice(0, 1) + '*'.repeat(Math.max(1, v.length - 2)) + v.slice(-1);
}
export function desensitizeValue(v: string, strat: DesensitizeStrategy): string {
  if (strat === 'keep' || v === '') return v;
  if (strat === 'hash') return 'H:' + djb2(HASH_SALT + v);
  return redact(v);
}

// 按列策略生成脱敏后数据。
export function applyDesensitize(ds: ParsedDataset, strategies: Record<string, DesensitizeStrategy>): ParsedDataset {
  const rows = ds.rows.map((r) => r.map((v, i) => desensitizeValue(v, strategies[ds.headers[i]] ?? 'keep')));
  return { headers: ds.headers, rows, patientCount: ds.patientCount };
}

// 平台标准字段（模板/对齐用）。
export const STANDARD_FIELDS = ['患者键', '姓名', '性别', '年龄', '主诊断', '入院日期', '出院日期', '总费用', '科室'];

// 三路对齐：表头与标准字段全命中 → 自动解映射可跳过；部分命中 → 需字段映射。
export function alignHeaders(headers: string[]): { mode: 'auto' | 'partial'; matched: Record<string, string>; missing: string[] } {
  const norm = (s: string) => s.replace(/[\s_]/g, '').toLowerCase();
  const matched: Record<string, string> = {};
  for (const std of STANDARD_FIELDS) {
    const hit = headers.find((h) => norm(h) === norm(std) || norm(h).includes(norm(std)) || norm(std).includes(norm(h)));
    if (hit) matched[std] = hit;
  }
  const missing = STANDARD_FIELDS.filter((s) => !(s in matched));
  return { mode: missing.length === 0 ? 'auto' : 'partial', matched, missing };
}

export { packageUnitPrice };
export type { PresetPackage };

// ===== 自检（纯函数逻辑：哈希确定性 / EDA PII / 脱敏）——运行：npx vite-node src/lib/packageMock.selfcheck.ts =====
export function selfCheck(): void {
  const assert = (c: boolean, m: string) => { if (!c) throw new Error('selfCheck 失败: ' + m); };
  // 哈希同盐确定性 + 跨「表」可连接
  assert(desensitizeValue('ZY001', 'hash') === desensitizeValue('ZY001', 'hash'), '哈希不确定');
  assert(desensitizeValue('ZY001', 'hash') !== desensitizeValue('ZY002', 'hash'), '不同值哈希应不同');
  // EDA 识别身份证/手机/邮箱列
  const prof = profileColumns(sampleParsed());
  assert(prof.find((p) => p.col === '身份证号')?.piiHit === 'idcard', '未识别身份证');
  assert(prof.find((p) => p.col === '手机号')?.piiHit === 'phone', '未识别手机');
  assert(prof.find((p) => p.col === '邮箱')?.piiHit === 'email', '未识别邮箱');
  assert(prof.find((p) => p.col === '住院号')?.suggested === 'hash', '住院号应建议 hash');
  // 脱敏 redact 不泄露原值
  assert(desensitizeValue('110105199003078215', 'redact').includes('*'), 'redact 未打码');
  // 份数计价
  const up = packageUnitPrice({ id: 'x', name: '', description: '', subItemIds: ['cm-dup', 'cm-swap'], discount: 0.9 });
  assert(up.discounted === round(up.original * 0.9), '套餐折后价错误');
  // eslint-disable-next-line no-console
  console.log('✅ packageMock.selfCheck 通过');
}
