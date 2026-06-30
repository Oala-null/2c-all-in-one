// BFF API client（US-014）。token 持久化 localStorage，统一注入 Authorization，解析 ErrorEnvelope。
import * as pkgMock from './packageMock';
import type { ActivationCode, BatchTask } from '@/types';
import type {
  AuthResponse,
  CreditPackView,
  EngineHealth,
  EngineMeta,
  FormSchema,
  OrderView,
  PatientView,
  PaymentView,
  PricingCatalogView,
  PrincipalView,
  RawPatientData,
  TaskView,
  WalletTxnView,
  WalletView,
} from '@/types/api';
import type {
  DatasetFileView,
  DatasetListItem,
  DatasetView,
  DateAmbiguity,
  IngestSummary,
  MappingView,
  PreflightReport,
  SpokeMeta,
} from '@/types/ingestion';

const TOKEN_KEY = 'bff_token';
// dev 走 vite 代理 /api → BFF；生产可用 VITE_API_BASE 覆盖
const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '';

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}
export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, opts: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers as Record<string, string>) };
  if (opts.body) headers['Content-Type'] = 'application/json';
  const token = getToken();
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const resp = await fetch(`${BASE}${path}`, { ...opts, headers });
  const text = await resp.text();
  const data = text ? JSON.parse(text) : null;
  if (!resp.ok) {
    // 兼容 BFF ErrorEnvelope {error:{message,code}} 与 FastAPI {detail}
    const msg =
      data?.error?.message ?? data?.detail ?? data?.message ?? `请求失败 (${resp.status})`;
    const code = data?.error?.code;
    throw new ApiError(typeof msg === 'string' ? msg : JSON.stringify(msg), resp.status, code);
  }
  return data as T;
}

export const api = {
  // ===== 鉴权 =====
  login(body: { username: string; password: string }) {
    return request<AuthResponse>('/api/auth/login', { method: 'POST', body: JSON.stringify(body) });
  },
  register(body: { phone?: string; name: string; org?: string; role?: string }) {
    return request<AuthResponse>('/api/auth/register', { method: 'POST', body: JSON.stringify(body) });
  },
  enterCode(body: { code: string; phone?: string; organization?: string }) {
    return request<AuthResponse>('/api/auth/experience-code', { method: 'POST', body: JSON.stringify(body) });
  },
  me() {
    return request<PrincipalView>('/api/auth/me');
  },

  // ===== 钱包 / 定价 / 积分包 =====
  wallet() {
    return request<WalletView>('/api/wallet');
  },
  walletTransactions() {
    return request<WalletTxnView[]>('/api/wallet/transactions');
  },
  pricingCatalog() {
    return request<PricingCatalogView>('/api/pricing/catalog');
  },
  creditPacks() {
    return request<CreditPackView[]>('/api/credit-packs');
  },

  // ===== 引擎市场 =====
  engines() {
    return request<EngineMeta[]>('/api/engines');
  },
  menuSchema(engineId: string) {
    return request<FormSchema>(`/api/engines/${engineId}/menu-schema`);
  },
  enginesHealth() {
    return request<Record<string, EngineHealth>>('/api/engines/health');
  },

  // ===== 患者花名册（US-002） =====
  patients(params?: { limit?: number; offset?: number }) {
    const q = new URLSearchParams();
    if (params?.limit) q.set('limit', String(params.limit));
    if (params?.offset) q.set('offset', String(params.offset));
    const qs = q.toString();
    return request<PatientView[]>(`/api/patients${qs ? `?${qs}` : ''}`);
  },

  // ===== 订单 / 支付 =====
  createOrder(packId: string) {
    return request<OrderView>('/api/orders', { method: 'POST', body: JSON.stringify({ pack_id: packId }) });
  },
  orders() {
    return request<OrderView[]>('/api/orders');
  },
  order(id: string) {
    return request<OrderView>(`/api/orders/${id}`);
  },
  createPayment(orderId: string, provider = 'mock') {
    return request<PaymentView>('/api/payments', {
      method: 'POST',
      body: JSON.stringify({ order_id: orderId, provider }),
    });
  },
  payCallback(paymentId: string, success: boolean) {
    return request<PaymentView>(`/api/payments/${paymentId}/callback`, {
      method: 'POST',
      body: JSON.stringify({ success }),
    });
  },

  // ===== 任务 =====
  createTask(body: { engine_id: string; config: Record<string, unknown>; name?: string }) {
    return request<TaskView>('/api/tasks', { method: 'POST', body: JSON.stringify(body) });
  },
  tasks() {
    return request<TaskView[]>('/api/tasks');
  },
  task(id: string) {
    return request<TaskView>(`/api/tasks/${id}`);
  },
  // 原文对照数据（文书分桶/费用/检验/检查）—— 原文面板 + trace 跳转用（US-008/010）
  source(id: string) {
    return request<RawPatientData>(`/api/tasks/${id}/source`);
  },
  // SSE：EventSource 不支持自定义头，token 走 query
  taskStream(id: string): EventSource {
    const token = getToken() ?? '';
    return new EventSource(`${BASE}/api/tasks/${id}/stream?token=${encodeURIComponent(token)}`);
  },

  // ===== 数据接入（PRD prd-data-ingestion-field-mapping） =====
  ingestionManifest() {
    return request<{ spokes: SpokeMeta[] }>('/api/datasets/manifest');
  },
  datasets() {
    return request<DatasetListItem[]>('/api/datasets');
  },
  createDataset(body: { name: string; hospital_code?: string }) {
    return request<DatasetView>('/api/datasets', { method: 'POST', body: JSON.stringify(body) });
  },
  dataset(id: string) {
    return request<DatasetView>(`/api/datasets/${id}`);
  },
  async uploadDatasetFile(id: string, file: File): Promise<DatasetFileView> {
    const fd = new FormData();
    fd.append('file', file);
    const token = getToken();
    const resp = await fetch(`${BASE}/api/datasets/${id}/files`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: fd, // 不设 Content-Type，浏览器自带 multipart boundary
    });
    const text = await resp.text();
    const data = text ? JSON.parse(text) : null;
    if (!resp.ok) {
      const msg = data?.detail ?? data?.error?.message ?? `上传失败 (${resp.status})`;
      throw new ApiError(typeof msg === 'string' ? msg : JSON.stringify(msg), resp.status);
    }
    return data as DatasetFileView;
  },
  classifyFile(id: string, body: { file_id: string; spoke?: string }) {
    return request<DatasetFileView>(`/api/datasets/${id}/classify`, {
      method: 'POST',
      body: JSON.stringify(body),
    });
  },
  datasetMapping(id: string) {
    return request<MappingView[]>(`/api/datasets/${id}/mapping`);
  },
  putDatasetMapping(id: string, body: MappingView) {
    return request<MappingView>(`/api/datasets/${id}/mapping`, {
      method: 'PUT',
      body: JSON.stringify(body),
    });
  },
  datasetProfile(id: string, body: { file_id: string; col: string; mode?: string }) {
    return request<Record<string, unknown>>(`/api/datasets/${id}/profile`, {
      method: 'POST',
      body: JSON.stringify(body),
    });
  },
  datasetDateAmbiguities(id: string) {
    return request<DateAmbiguity[]>(`/api/datasets/${id}/date-ambiguities`, { method: 'POST' });
  },
  datasetPreflight(id: string) {
    return request<PreflightReport>(`/api/datasets/${id}/preflight`, { method: 'POST' });
  },
  datasetIngest(id: string) {
    return request<IngestSummary>(`/api/datasets/${id}/ingest`, { method: 'POST' });
  },
  saveDatasetLayout(id: string, nodePositions: Record<string, { x: number; y: number }>) {
    return request<{ node_positions: Record<string, { x: number; y: number }> }>(
      `/api/datasets/${id}/layout`,
      { method: 'PUT', body: JSON.stringify({ node_positions: nodePositions }) },
    );
  },
};

// ===== package-audit-flow 契约（同真接口签名 + Mock 实现）=====
// 计价/钱包/跑批/接入的「单点可插拔契约」。Mock 实现见 lib/packageMock（localStorage，纯前端无模型）。
// 响应式读取（钱包/任务列表/份数余额）走 packageMock 的 useSyncExternalStore hooks；此处仅暴露「动作」契约。
// TODO(BFF): 逐个替换为 fetch 调用，命名对齐 bff/README.md（app_* 表 + 激活码/批量编排接口）：
//   POST /api/activation-codes             ← issueActivationCode（结算签发，份数配额）
//   POST /api/activation-codes/validate    ← validateActivationCode（新建任务校验）
//   POST /api/batch-tasks                   ← createBatchTask（绑激活码、继承套餐细项）
//   POST /api/batch-tasks/:id/ingest        ← markIngested（脱敏入库写患者数 P，超份数 422）
//   POST /api/batch-tasks/:id/run           ← runBatch（Javert 多规则 + reconfirm 复核 + 统计聚合，按份扣减）
//   GET  /api/batch-tasks/:id               ← task.stats / cases（批次聚合）
export const pkgApi = {
  issueActivationCode(pkg: { name: string; subItemIds: string[]; unitPrice: number }, quota: number): Promise<ActivationCode> {
    return Promise.resolve(pkgMock.issueActivationCode(pkg, quota));
  },
  validateActivationCode(code: string) {
    return Promise.resolve(pkgMock.validateCode(code));
  },
  createBatchTask(code: ActivationCode, name: string): Promise<BatchTask> {
    return Promise.resolve(pkgMock.createBatchTask(code, name));
  },
  markIngested(taskId: string, patientCount: number): Promise<void> {
    pkgMock.setIngested(taskId, patientCount);
    return Promise.resolve();
  },
  runBatch(taskId: string): Promise<BatchTask | null> {
    return Promise.resolve(pkgMock.completeBatch(taskId));
  },
};
