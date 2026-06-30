// BFF 契约类型（对齐 2c平台原型/bff/app/schemas）。前端统一用这些，取代逆向 Mock 类型。

export type Role = 'ybj' | 'yljg' | 'internal';
export type AccountKind = 'saas' | 'trial' | 'internal';
export type Verdict = 'confirmed_issue' | 'needs_review' | 'info';
export type TaskStatus = 'pending' | 'running' | 'completed' | 'failed';
export type OrderStatus =
  | 'created' | 'pending_payment' | 'paid' | 'refunded' | 'cancelled' | 'expired';
export type PaymentStatus =
  | 'created' | 'pending' | 'succeeded' | 'failed' | 'cancelled' | 'refunded';

export interface AuthResponse {
  token: string;
  account_id: string;
  name: string;
  role: Role;
  kind: AccountKind;
  tenant_id: string;
}

export interface PrincipalView {
  account_id: string;
  name: string;
  role: Role;
  kind: AccountKind;
  tenant_id: string;
  can_generate_demo_code: boolean;
  balance_tokens: number;
  credits: number;
  scope_engines?: string[];
  patient_whitelist?: string[];
  preset_menu?: { engine: string; patient_id: string; rules: string[] } | null;
}

export interface WalletView {
  wallet_id: string;
  balance_tokens: number;
  credits: number;
  credit_ratio: number;
  source: string;
}

export interface WalletTxnView {
  id: string;
  delta_tokens: number;
  delta_credits: number;
  reason: string;
  task_id?: string | null;
  order_id?: string | null;
  created_at: string;
}

export interface PricingCatalogItem {
  id: string;
  engine_id: string;
  module_id?: string | null;
  module_name?: string | null;
  base_credit_per_case: number;
  token_markup: number;
  value_credit_confirmed: number;
  value_credit_review: number;
  value_credit_info: number;
}

export interface PricingCatalogView {
  credit_ratio: number;
  rmb_per_credit: number;
  items: PricingCatalogItem[];
}

export interface CreditPackView {
  id: string;
  name: string;
  rmb_price: number;
  credits: number;
  bonus_credits: number;
  total_credits: number;
}

export interface EngineMeta {
  id: string;
  name: string;
  description: string;
  icon: string;
  color: string;
  features: string[];
}

export interface FormOption { value: string; label: string; hint?: string; cost_tokens?: number; }
export interface FormGroup { id: string; name: string; options: FormOption[]; }
export interface FormField {
  key: string;
  type: 'patient_select' | 'rule_multiselect_tree' | string;
  label: string;
  required?: boolean;
  options?: FormOption[];
  groups?: FormGroup[];
}
export interface FormSchema { engine_id: string; title: string; fields: FormField[]; }

export interface OrderItemView {
  item_type: string;
  ref_id?: string | null;
  name: string;
  quantity: number;
  unit_price_rmb: number;
  credits: number;
}
export interface OrderView {
  id: string;
  order_no: string;
  kind: string;
  status: OrderStatus;
  amount_rmb: number;
  credits_total: number;
  currency: string;
  created_at: string;
  paid_at?: string | null;
  expires_at?: string | null;
  items: OrderItemView[];
}

export interface PaymentView {
  id: string;
  order_id: string;
  provider: string;
  intent_id: string;
  status: PaymentStatus;
  amount_rmb: number;
  currency: string;
  created_at: string;
  paid_at?: string | null;
}

export interface Evidence {
  source: string;
  locator?: string;
  text: string;
  anchor?: Record<string, unknown> | null;
}
export interface RuleRef { id: string; name?: string; category?: string; }
export interface UnifiedFinding {
  engine: string;
  finding_id: string;
  patient_id: string;
  verdict: Verdict;
  confidence: number;
  rule?: RuleRef | null;
  summary: string;
  reasoning: string;
  evidence: Evidence[];
  gate_tag?: string | null;
  cost_tokens: number;
  raw_ref?: string;
  trace?: Record<string, unknown> | null;
}

// ===== 引擎原生结果（native_result，按引擎分流的原生面板数据源） =====

// Javert 原生审核结果（对标 Javert /api/audit/run-batch 的 result 事件）。
export interface JavertToolCall {
  name?: string;
  tool?: string;
  arguments?: unknown;
  result?: unknown;
  [k: string]: unknown;
}
// 命中项目锚点（对标 BFF app/clinical/hits.py Anchor）—— 点命中跳原文用。
export interface JavertAnchor {
  tab: 'notes' | 'fees' | 'labs' | string;
  subsection?: string;
  query?: string;
  char_start?: number | null;
  char_end?: number | null;
  unresolved?: boolean;
  match_level?: string;
}
// 命中项目（对标 BFF HitItem）—— 违规卡命中区 + trace 跳转共用。
export interface JavertHit {
  source: 'drug' | 'fee' | 'lab' | 'exam' | 'note' | string;
  name: string;
  code_nat?: string;
  code_local?: string;
  restriction?: string;
  matched_fee_name?: string;
  review_note?: string;
  anchor: JavertAnchor;
}
export interface JavertAuditResult {
  run_id?: string;
  rule_id: string;
  patient_id: string;
  verdict: string; // VIOLATION / INCONCLUSIVE / CLEAN
  confidence?: number;
  reasoning?: string;
  evidence?: Evidence[];
  tool_calls?: JavertToolCall[];
  hits?: JavertHit[]; // US-009 富集：该结果命中项目（旧任务无）
  gate_tag?: string | null;
  batch_tag?: string | null;
  model?: string;
  duration_ms?: number;
  cost_tokens?: number;
}

// ===== 病案概览（对标 BFF app/clinical/overview.build_overview）=====
export interface OverviewSurgery {
  name: string; code: string; hi_name: string; hi_code: string;
  date: string; main: number; level: string; anesthesia: string;
  oper_dr: string; anst_dr: string; part: string;
}
export interface OverviewFeeItem {
  name: string; spec: string; cnt: number; price_range: string; sum: number; pct: number;
}
export interface OverviewDrug { name: string; spec: string; cnt: number; sum: number; }
export interface OverviewFeeCategoryItem {
  name: string; code_nat: string; code_local: string; cnt: number; sum: number; refund_count: number;
}
export interface OverviewFeeCategory {
  label: string; cnt: number; sum: number; pct: number; bar_pct: number;
  items: OverviewFeeCategoryItem[]; items_total: number; items_truncated: boolean;
}
export interface OverviewStoredSpoke {
  name: string; note: string; columns: string[]; rows: string[][]; total: number;
}
export interface PatientOverview {
  patient_id: string;
  admit_date: string; discharge_date: string; los_days: number;
  notes_total: number; fees_count: number; fees_sum: number;
  gender: string; age: string; anesthesia: string; asa: string;
  pathology: string; actual_surgery: string;
  top_depts: [string, number][]; top_drs: [string, number][]; top_stages: [string, number][];
  primary_dx: string; primary_source: string;
  other_dx: string[]; post_dx: string[];
  surgeries: OverviewSurgery[];
  fee_items: OverviewFeeItem[];
  drugs: OverviewDrug[];
  fee_categories: OverviewFeeCategory[];
  stored_spokes: OverviewStoredSpoke[];
}

// Javert 富集后的任务原生结果（US-009：{results 含 hits, overview}）。
export interface JavertNativeResult {
  results: JavertAuditResult[];
  overview: PatientOverview;
}

// ===== 原文对照原始数据（对标 BFF app/clinical/source.build_source）=====
export interface RawNote {
  section: string; subsection: string; content: string; ts: string; source: string;
  bucket: string; bucket_order: number;
}
export interface RawFee {
  medins_list_name?: string; spec?: string; cnt?: string; pric?: string;
  det_item_fee_sumamt?: string; medins_chrgitm_type?: string; fee_ocur_time?: string; fee_date?: string;
}
export interface RawLab {
  date: string; item: string; inspection: string; result: string;
  unit: string; ref: string; flag: string; department: string;
}
export interface RawExam {
  date: string; check_type: string; item: string; conclusion: string; describe: string; department: string;
}
export interface RawPatientData {
  patient_id: string;
  main_diagnosis: string | null;
  fees: RawFee[]; notes: RawNote[]; labs: RawLab[]; exams: RawExam[];
  n_fees: number; n_notes: number; n_labs: number; n_exams: number;
}

// reconfirm 原生复核响应（对标 reconfirm /api/drg-reconfirm 的 ReconfirmResponse）。
export type ReconfirmDecision = 'ACCEPT' | 'REJECT';
export interface ReconfirmCodeEntry { code: string; name: string; source_hint?: string | null; }
export interface ReconfirmEvidenceItem { source: string; text: string; weight?: number | null; }
export interface ReconfirmSlot {
  code: string;
  name: string;
  decision: ReconfirmDecision;
  external_input: ReconfirmCodeEntry;
  note_based_reasoning: string;
  evidence_chain: ReconfirmEvidenceItem[];
  decision_reason?: string | null;
}
export interface ReconfirmReview {
  main_diagnosis?: ReconfirmSlot | null;
  surgeries: ReconfirmSlot[];
}
export interface ReconfirmNativeResult {
  patient_id: string;
  status: string;
  review: ReconfirmReview;
  phase1_independent?: {
    main_diagnosis?: ReconfirmCodeEntry | null;
    surgeries: ReconfirmCodeEntry[];
  };
  warnings?: string[];
  metadata?: Record<string, unknown>;
}

// Javert：新任务为 {results, overview}（US-009 富集），旧任务为裸 JavertAuditResult[]（向后兼容）。
export type NativeResult =
  | JavertNativeResult
  | JavertAuditResult[]
  | ReconfirmNativeResult
  | null;

// 患者花名册（US-002）
export interface PatientView {
  patient_id: string;
  name: string;
  dept: string;
  is_demo: boolean;
  has_fee: boolean;
  has_main_diagnosis: boolean;
  has_main_surgery: boolean;
  has_precompute: Record<string, boolean>;
  runnable_engines: string[];
}

// 引擎在线状态（US-005）
export interface EngineHealth {
  engine_id: string;
  online: boolean;
  latency_ms: number | null;
  checked_at: string;
}

export interface TaskView {
  id: string;
  name: string;
  engine_id: string;
  status: TaskStatus;
  source: 'assembled' | 'live';
  progress: number;
  config: Record<string, unknown>;
  projected_tokens: number;
  consumed_tokens: number;
  created_at: string;
  completed_at?: string | null;
  error?: string | null;
  findings: UnifiedFinding[];
  summary_counts: Record<string, number>;
  // 引擎原生结果（旧任务/未跑完为 null，前端回退 FindingCard）
  native_result?: NativeResult;
}
