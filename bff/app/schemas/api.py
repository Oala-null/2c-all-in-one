"""HTTP 请求 / 响应 DTO（路由层用）。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.finding import UnifiedFinding


# ===== auth / 双入口 =====

class RegisterRequest(BaseModel):
    """免码注册（SaaS）。"""

    phone: str
    name: str
    org: str = ""
    role: str = "yljg"  # ybj / yljg


class LoginRequest(BaseModel):
    username: str
    password: str


class EnterCodeRequest(BaseModel):
    """体验码进入（trial）+ 留资。"""

    code: str
    phone: str | None = None
    organization: str | None = None


class AuthResponse(BaseModel):
    token: str
    account_id: str
    name: str
    role: str
    kind: str  # saas / trial / internal
    tenant_id: str


class PrincipalView(BaseModel):
    account_id: str
    name: str
    role: str
    kind: str
    tenant_id: str
    can_generate_demo_code: bool
    # 钱包视图
    balance_tokens: int
    credits: float
    scope_engines: list[str] | None = None
    patient_whitelist: list[str] | None = None
    preset_menu: dict | None = None


# ===== 钱包 =====

class WalletView(BaseModel):
    wallet_id: str
    balance_tokens: int
    credits: float
    credit_ratio: int
    source: str


class WalletTxnView(BaseModel):
    id: str
    delta_tokens: int
    delta_credits: float       # 前台展示用（delta_tokens / credit_ratio）
    reason: str                # topup / consume / grant / refund
    task_id: str | None = None
    order_id: str | None = None
    created_at: datetime


# ===== 体验码 =====

class CreateCodeRequest(BaseModel):
    customer_name: str
    customer_role: str = "yljg"
    scope_engines: list[str]
    patient_whitelist: list[str]
    quota_tokens: int
    valid_days: int = 7
    preset_menu: dict | None = None


class CodeView(BaseModel):
    id: str
    code: str
    customer_name: str | None
    customer_role: str
    scope_engines: list[str]
    patient_whitelist: list[str]
    quota_tokens: int
    balance_tokens: int
    status: str
    expires_at: datetime
    preset_menu: dict | None = None


# ===== 患者花名册（US-002） =====

class PatientView(BaseModel):
    patient_id: str
    name: str = ""
    dept: str = ""
    is_demo: bool = False
    has_fee: bool = False
    has_main_diagnosis: bool = False
    has_main_surgery: bool = False               # 内科/保守患者为 False（合法无手术）
    has_precompute: dict[str, bool] = Field(default_factory=dict)  # {engine_id: 是否有预计算（秒出）}
    runnable_engines: list[str] = Field(default_factory=list)      # 数据层面可跑引擎（US-005 再 AND 在线状态）


# ===== 任务 =====

class CreateTaskRequest(BaseModel):
    engine_id: str
    config: dict = Field(default_factory=dict)  # {patient_id, rules?: [...]}
    name: str = ""


class TaskView(BaseModel):
    id: str
    name: str
    engine_id: str
    status: str
    source: str
    progress: int
    config: dict
    projected_tokens: int
    consumed_tokens: int
    created_at: datetime
    completed_at: datetime | None = None
    error: str | None = None
    findings: list[UnifiedFinding] = Field(default_factory=list)
    # 跨引擎三档汇总（任务 12.4）
    summary_counts: dict = Field(default_factory=dict)
    # 引擎原生结果（javert result[] / reconfirm 响应）。无值（旧任务/未跑完）为 None，前端回退 FindingCard。
    native_result: Any = None


# ===== 定价目录 / 积分包（US-005 / US-006） =====

class PricingCatalogItem(BaseModel):
    id: str
    engine_id: str
    module_id: str | None = None
    module_name: str | None = None
    base_credit_per_case: int       # 算力费兜底（token 缺失时）
    token_markup: float             # 算力加成系数
    value_credit_confirmed: int     # 确诊疑点价值附加费/个
    value_credit_review: int        # 待核
    value_credit_info: int          # 提示


class PricingCatalogView(BaseModel):
    credit_ratio: int               # 1 积分 = N token
    rmb_per_credit: float           # 前台展示汇率（1 积分 ≈ ¥）
    items: list[PricingCatalogItem] = Field(default_factory=list)


class CreditPackView(BaseModel):
    id: str
    name: str
    rmb_price: float
    credits: int                    # 基础积分
    bonus_credits: int              # 赠送积分
    total_credits: int              # credits + bonus_credits（前台直接展示）


# ===== 订单 / 支付（US-007 / US-008） =====

class CreateOrderRequest(BaseModel):
    pack_id: str                    # 购买的积分包 id


class OrderItemView(BaseModel):
    item_type: str
    ref_id: str | None = None
    name: str
    quantity: int
    unit_price_rmb: float
    credits: int


class OrderView(BaseModel):
    id: str
    order_no: str
    kind: str
    status: str                     # created/pending_payment/paid/refunded/cancelled/expired
    amount_rmb: float
    credits_total: int
    currency: str
    created_at: datetime
    paid_at: datetime | None = None
    expires_at: datetime | None = None
    items: list[OrderItemView] = Field(default_factory=list)


class CreatePaymentRequest(BaseModel):
    order_id: str
    provider: str = "mock"          # mock/wechat/alipay


class PaymentCallbackRequest(BaseModel):
    # Mock：success=True 模拟支付成功；False 模拟失败/取消
    success: bool = True
    raw: dict | None = None


class PaymentView(BaseModel):
    id: str
    order_id: str
    provider: str
    intent_id: str
    status: str                     # created/pending/succeeded/failed/cancelled/refunded
    amount_rmb: float
    currency: str
    created_at: datetime
    paid_at: datetime | None = None
