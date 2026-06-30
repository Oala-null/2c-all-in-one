// package-audit-flow 前端数据模型（两层目录 + 激活码份数 + 跑批 + 多引擎结果）。
// 与 types/api.ts（BFF 契约）互补：此处是套餐/计价/跑批的前端态，引擎原生结果类型复用 api.ts。
import type {
  JavertAuditResult,
  PatientOverview,
  RawPatientData,
  ReconfirmNativeResult,
} from './api';

// ===== 两层商城目录 =====

// 细项诚实绑定的引擎能力（D4）：javert 单规则 / reconfirm 编码复核 / 统计 / dip 占位。
export type EngineKind = 'javert' | 'reconfirm' | 'stat' | 'dip';

export interface EngineBinding {
  engine: EngineKind;
  ruleCode?: string; // Javert 分组 M1–M8
  ruleId?: string; // Javert 规则号 R101 等
  slot?: 'main_diagnosis' | 'surgery' | 'grouping'; // reconfirm 展示区块（诊断/手术共用一次 review）
  comingSoon?: boolean; // DRG/DIP「即将上线」
}

// Layer2 真细项：可独立跑、显示 ¥/份。
export interface SubItem {
  id: string;
  name: string;
  desc?: string;
  pricePerCase: number; // 每份单价（¥/份）
  binding: EngineBinding;
}

// Layer1 营销分类。
export interface ServiceCategory {
  id: string;
  name: string;
  emoji: string;
  icon: string; // lucide 图标名
  description: string;
  subItems: SubItem[];
}

// 预设套餐：跨分类细项集合 + 折扣。
export interface PresetPackage {
  id: string;
  name: string;
  description: string;
  subItemIds: string[];
  discount: number; // 0.9 = 9 折
  recommended?: boolean;
}

// ===== 激活码份数钱包（D3）=====

export interface ActivationCode {
  code: string; // AUTH-XXXXXXXX
  packageName: string;
  subItemIds: string[]; // 套餐细项集
  quotaTotal: number; // 总份数 N
  quotaUsed: number; // 已用份数
  unitPrice: number; // 每份单价
  issuedAt: string; // ISO
  expiry: string; // YYYY-MM-DD
}

// ===== 跑批与结果 =====

export type CaseStatus = 'pass' | 'warning' | 'risk';

export interface CaseResult {
  id: string; // 患者键（脱敏后）
  caseNo: string; // 病案号
  patientName: string; // 脱敏姓名
  gender: string;
  age: number;
  dept: string;
  mainDiagnosis: string;
  drgGroup: string;
  violationCount: number;
  riskScore: number; // 0–100
  totalFee: number;
  profitLoss: number; // 例均盈亏
  status: CaseStatus;
}

export interface BatchStats {
  totalCases: number;
  violationCases: number;
  violationRate: number;
  highRiskCases: number;
  avgCmi: number;
  avgProfitLoss: number;
  violationTypeDist: { type: string; count: number }[];
  deptRanking: { dept: string; count: number }[];
  drgDist: { group: string; count: number }[];
  feeStructure: { category: string; amount: number }[];
  recommendations: { subItemId: string; name: string; reason: string }[];
}

export type BatchStatus = 'pending' | 'ingesting' | 'running' | 'completed' | 'failed';

// 跑批任务（绑激活码 + 继承套餐细项）。details 不持久化——按需由 packageMock 派生。
export interface BatchTask {
  id: string;
  name: string;
  code: string; // 关联激活码
  subItemIds: string[]; // 继承自激活码
  status: BatchStatus;
  createdAt: string;
  patientCount: number; // 入库后 P（未入库为 0）
  cases: CaseResult[];
  stats?: BatchStats;
}

// 单患者多引擎合并详情（D7）——派生，含 Javert/reconfirm/概览/原文。
export interface PatientDetail {
  case: CaseResult;
  overview: PatientOverview;
  javert?: JavertAuditResult[]; // 含 javert 细项才有
  reconfirm?: ReconfirmNativeResult; // 含 reconfirm 细项才有
  source: RawPatientData; // 原文抽屉
  consumedShares: number; // 消耗份数（恒 1）
}

// ===== 自助数据接入（EDA + 规则脱敏）=====

export type DesensitizeStrategy = 'keep' | 'hash' | 'redact';
export type PiiKind = 'idcard' | 'phone' | 'email' | 'zipcode';

export interface ColumnProfile {
  col: string;
  dtype: 'string' | 'integer' | 'float' | 'date' | 'mixed';
  nUnique: number;
  topSamples: string[];
  piiHit: PiiKind | null;
  suggested: DesensitizeStrategy;
}

export interface ParsedDataset {
  headers: string[];
  rows: string[][];
  patientCount: number; // 去重患者键数 = 可跑份数 P
}
