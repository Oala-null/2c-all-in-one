"""ORM 模型 —— 平台数据骨架（US-003 起表名统一 app_ 前缀，落 142 zadig 库）。

一张图概览（前 12 张镜像原骨架，后 7 张为 US-005~010 的交易/计费/结算表）：
- Tenant / Account / Session  —— 租户、账户（SaaS 正式 / trial 试用 / 内部员工）、登录会话
- TokenWallet / WalletTxn     —— token 钱包（充值|授予）+ 扣减流水（原子）
- ExperienceCode / Lead       —— 体验码（绑客户+范围+额度+有效期+状态机）+ 留资
- DemoPatient                 —— 预置 demo 病案（含 current_filing 病案首页，用于 reconfirm diff）
- MenuRule                    —— Javert 策展规则菜单（in_menu/validated 由预计算门促成）
- PrecomputeResult            —— 预计算库（引擎原始结果 + cost_tokens + UnifiedFinding 快照）
- Task / TaskFinding          —— 异步任务（job 表）+ 任务产出的统一疑点
- PricingCatalog / CreditPack —— 定价目录（DB 驱动）+ RMB 积分包
- Order / OrderItem / Payment —— 订单状态机 + 明细 + 可插拔支付
- AuthCode                    —— 授权/兑换码
- UsageSettlement             —— 用量结算台账（分层定价落账）

表名与 bff/scripts/sql/create_app_schema.sql 严格一致。
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _now() -> datetime:
    # 统一存 naive UTC，避免 SQLite DateTime 列上 naive/aware 比较报错
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ============================ 租户 / 账户 / 会话（capability: tenancy-and-access） ============================

class Tenant(Base):
    """租户：一个客户机构（医保局 / 医疗机构）或内部。用于租户隔离。"""

    __tablename__ = "app_tenant"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    # 角色：ybj=医保局 / yljg=医疗机构 / internal=内部员工
    role: Mapped[str] = mapped_column(String(32), default="yljg")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    accounts: Mapped[list[Account]] = relationship(back_populates="tenant")


class Account(Base):
    """账户主体（principal）。

    kind:
    - saas     —— 免码注册的正式账户（钱包来源 = 充值 topup）
    - trial    —— 体验码进入的试用会话（钱包来源 = 授予 grant，绑某体验码）
    - internal —— 内部员工（可生成体验码 / 看演示控制台）
    """

    __tablename__ = "app_account"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("app_tenant.id"))
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    name: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), default="yljg")  # ybj/yljg/internal
    kind: Mapped[str] = mapped_column(String(16), default="saas")  # saas/trial/internal
    wallet_id: Mapped[str] = mapped_column(ForeignKey("app_wallet.id"))
    # 体验码进入的 trial 会话绑定的体验码
    experience_code_id: Mapped[str | None] = mapped_column(ForeignKey("app_experience_code.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    tenant: Mapped[Tenant] = relationship(back_populates="accounts")
    wallet: Mapped[TokenWallet] = relationship()

    @property
    def can_generate_demo_code(self) -> bool:
        """演示控制台 = 内部员工专属。"""
        return self.role == "internal"


class AuthSession(Base):
    """登录会话：opaque bearer token → account。"""

    __tablename__ = "app_auth_session"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("app_account.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ============================ token 钱包（capability: token-wallet） ============================

class TokenWallet(Base):
    """token 钱包（原语统一）。SaaS 账户与体验码共用同一形状，只是 source 不同。"""

    __tablename__ = "app_wallet"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    balance_tokens: Mapped[int] = mapped_column(Integer, default=0)
    # 来源：topup=充值（SaaS） / grant=授予（体验码）
    source: Mapped[str] = mapped_column(String(16), default="grant")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class WalletTxn(Base):
    """钱包流水：扣减 / 充值 / 授予的审计记录。"""

    __tablename__ = "app_wallet_txn"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    wallet_id: Mapped[str] = mapped_column(ForeignKey("app_wallet.id"))
    delta_tokens: Mapped[int] = mapped_column(Integer)  # 负=扣减，正=充值/授予
    reason: Mapped[str] = mapped_column(String(64))      # consume / topup / grant / refund
    task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # 关联充值订单（US-009）
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ============================ 体验码（capability: experience-code） ============================

class ExperienceCode(Base):
    """体验码：码绑客户 + token 额度 + 有效期 + 可访问范围（引擎/病案白名单）。

    点菜（选规则）**不固化进码**，是进去后每次任务的动作（D10）。
    可选 preset_menu 给某个码预装一盘菜当首屏 demo。
    """

    __tablename__ = "app_experience_code"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_by: Mapped[str] = mapped_column(String(64))  # 内部员工 account_id
    customer_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    customer_role: Mapped[str] = mapped_column(String(32), default="yljg")  # ybj/yljg
    # 可访问范围
    scope_engines: Mapped[list] = mapped_column(JSON, default=list)        # ["javert","drg_reconfirm"]
    patient_whitelist: Mapped[list] = mapped_column(JSON, default=list)    # ["J66252","K03341"]
    # 额度 + 有效期
    quota_tokens: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    # 状态机：inactive(未激活) → active(体验中) → used_up(已用完)/expired(已过期) → converted(已转化)
    status: Mapped[str] = mapped_column(String(16), default="inactive")
    # 可选预装菜：{"engine":"javert","patient_id":"J66252","rules":["R191","R161"]}
    preset_menu: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # 绑定的钱包（授予额度）
    wallet_id: Mapped[str] = mapped_column(ForeignKey("app_wallet.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    wallet: Mapped[TokenWallet] = relationship()


class Lead(Base):
    """留资：体验码进入时捕获的客户线索（电话 / 机构）。"""

    __tablename__ = "app_lead"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    code_id: Mapped[str] = mapped_column(ForeignKey("app_experience_code.id"))
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    organization: Mapped[str | None] = mapped_column(String(255), nullable=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ============================ demo 病案 / 规则菜单 / 预计算库（capability: precompute） ============================

class DemoPatient(Base):
    """预置 demo 病案（v1 无 Ingestion）。

    meta 含病案首页 current_filing（reconfirm 自身忽略它，diff 由 BFF Normalizer 补）。
    """

    __tablename__ = "app_demo_patient"

    patient_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    dept: Mapped[str] = mapped_column(String(128), default="")
    # current_filing: {"main_diagnosis":{"code","name"}, "surgeries":[{"code","name"}]}
    current_filing: Mapped[dict] = mapped_column(JSON, default=dict)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)


class MenuRule(Base):
    """Javert 策展规则菜单。

    预计算一跑兼作验证门（D16）：只把在 demo 病案上「干净、正确命中」的子集
    上菜单（in_menu=True）并回标 validated=True；误判/空命中暂不上。
    """

    __tablename__ = "app_menu_rule"

    rule_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    engine_id: Mapped[str] = mapped_column(String(32), default="javert")
    group: Mapped[str] = mapped_column(String(8), default="")   # M1-M8
    group_name: Mapped[str] = mapped_column(String(64), default="")
    name: Mapped[str] = mapped_column(String(255), default="")
    priority: Mapped[str] = mapped_column(String(4), default="P2")  # P0-P3
    status: Mapped[str] = mapped_column(String(16), default="ready")  # drafting/ready/validated/abandoned
    # cost_tokens 估算（菜单展示 + count_units 预估；真实扣减按预计算结果记录值）
    cost_tokens: Mapped[int] = mapped_column(Integer, default=0)
    in_menu: Mapped[bool] = mapped_column(Boolean, default=False)
    validated: Mapped[bool] = mapped_column(Boolean, default=False)


class PrecomputeResult(Base):
    """预计算库：离线把（demo 病案 × 菜单规则）/（病案 × reconfirm 盲评）跑一遍存这里。

    运行时点菜 = 取这里的预算结果拼装 + 过滤，零 GPU、毫秒级。
    """

    __tablename__ = "app_precompute_result"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    engine_id: Mapped[str] = mapped_column(String(32))           # javert / drg_reconfirm
    patient_id: Mapped[str] = mapped_column(String(64), index=True)
    rule_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)  # reconfirm 为 None
    verdict_raw: Mapped[str] = mapped_column(String(32), default="")  # VIOLATION/CLEAN/INCONCLUSIVE/blind_read
    cost_tokens: Mapped[int] = mapped_column(Integer, default=0)
    raw_json: Mapped[dict] = mapped_column(JSON, default=dict)        # 引擎原始结果（AuditResult / reconfirm 响应）
    finding_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # UnifiedFinding（CLEAN/无 diff 为 None）
    system_version: Mapped[str] = mapped_column(String(64), default="")
    stale: Mapped[bool] = mapped_column(Boolean, default=False)       # 快照失效标记（6.5）
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ============================ 任务编排（capability: task-orchestration） ============================

class Task(Base):
    """异步任务（job 表）：待运行→运行中→已完成/失败。命中预计算者直接拼装、不入 worker 队列。"""

    __tablename__ = "app_task"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("app_account.id"), index=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("app_tenant.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    engine_id: Mapped[str] = mapped_column(String(32))
    config: Mapped[dict] = mapped_column(JSON, default=dict)  # {patient_id, rules?}
    # pending(待运行) / running(运行中) / completed(已完成) / failed(失败)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    source: Mapped[str] = mapped_column(String(16), default="assembled")  # assembled(拼装) / live(实时跑)
    projected_tokens: Mapped[int] = mapped_column(Integer, default=0)
    consumed_tokens: Mapped[int] = mapped_column(Integer, default=0)
    progress: Mapped[int] = mapped_column(Integer, default=0)  # 0-100
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 引擎原生结果（javert result[] / reconfirm 响应整段）。UnifiedFinding 降级为计价/汇总索引后，
    # 前端原生面板（审核明细表 / 编码复核报告）从此读取；旧任务为 None，前端回退 FindingCard。
    native_result: Mapped[dict | list | None] = mapped_column(JSON, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    findings: Mapped[list[TaskFinding]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )


class TaskFinding(Base):
    """任务产出的统一疑点（UnifiedFinding 的持久化行）。"""

    __tablename__ = "app_task_finding"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("app_task.id"))
    finding_json: Mapped[dict] = mapped_column(JSON)  # 完整 UnifiedFinding
    verdict: Mapped[str] = mapped_column(String(32))  # confirmed_issue/needs_review/info（用于跨引擎统计）
    engine_id: Mapped[str] = mapped_column(String(32))
    cost_tokens: Mapped[int] = mapped_column(Integer, default=0)

    task: Mapped[Task] = relationship(back_populates="findings")


# ============================ 计费 / 交易 / 结算（US-005~010） ============================

class PricingCatalog(Base):
    """定价目录（DB 驱动）：引擎/服务模块 → 基础算力费率 + 各档疑点价值附加费（US-005）。"""

    __tablename__ = "app_pricing_catalog"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    engine_id: Mapped[str] = mapped_column(String(32))
    module_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    module_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    base_credit_per_case: Mapped[int] = mapped_column(Integer, default=0)   # 算力费兜底（token 缺失时）
    token_markup: Mapped[float] = mapped_column(Numeric(9, 4), default=1.0)  # 算力加成系数
    value_credit_confirmed: Mapped[int] = mapped_column(Integer, default=0)  # 确诊疑点价值附加费/个
    value_credit_review: Mapped[int] = mapped_column(Integer, default=0)     # 待核
    value_credit_info: Mapped[int] = mapped_column(Integer, default=0)       # 提示
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class CreditPack(Base):
    """RMB 积分包（US-006）：人民币计价 + 赠送档。"""

    __tablename__ = "app_credit_pack"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    rmb_price: Mapped[float] = mapped_column(Numeric(18, 2))
    credits: Mapped[int] = mapped_column(Integer)            # 基础积分
    bonus_credits: Mapped[int] = mapped_column(Integer, default=0)  # 赠送
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Order(Base):
    """订单状态机（US-007）：created→pending_payment→paid→refunded / cancelled / expired。"""

    __tablename__ = "app_order"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_no: Mapped[str] = mapped_column(String(40), unique=True)  # 服务端生成订单号
    account_id: Mapped[str] = mapped_column(ForeignKey("app_account.id"), index=True)
    tenant_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    kind: Mapped[str] = mapped_column(String(16), default="credit_pack")  # credit_pack / service
    status: Mapped[str] = mapped_column(String(20), default="created")
    amount_rmb: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    credits_total: Mapped[int] = mapped_column(Integer, default=0)  # 含赠送
    currency: Mapped[str] = mapped_column(String(8), default="CNY")
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # 购物意图快照
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    items: Mapped[list[OrderItem]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )


class OrderItem(Base):
    """订单明细（US-007）。"""

    __tablename__ = "app_order_item"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("app_order.id"), index=True)
    item_type: Mapped[str] = mapped_column(String(24))  # credit_pack / engine_service
    ref_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    name: Mapped[str] = mapped_column(String(128))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price_rmb: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    credits: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    order: Mapped[Order] = relationship(back_populates="items")


class Payment(Base):
    """支付（US-008/009）：可插拔 Provider，intent_id 作幂等键。"""

    __tablename__ = "app_payment"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("app_order.id"), index=True)
    provider: Mapped[str] = mapped_column(String(24), default="mock")  # mock/wechat/alipay
    intent_id: Mapped[str] = mapped_column(String(128), unique=True)   # 幂等键
    status: Mapped[str] = mapped_column(String(20), default="created")
    amount_rmb: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    currency: Mapped[str] = mapped_column(String(8), default="CNY")
    raw_callback: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuthCode(Base):
    """授权/兑换码：兑换积分或绑定服务范围份数（兼容前端授权码 UX）。"""

    __tablename__ = "app_auth_code"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(16), default="redeem")  # redeem / service
    credits: Mapped[int] = mapped_column(Integer, default=0)
    scope_engines: Mapped[list | None] = mapped_column(JSON, nullable=True)
    patient_whitelist: Mapped[list | None] = mapped_column(JSON, nullable=True)
    total_cases: Mapped[int] = mapped_column(Integer, default=0)
    used_cases: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active/redeemed/expired/disabled
    bound_account_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    wallet_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class UsageSettlement(Base):
    """用量结算台账（US-010）：每任务的分层定价落账 = 算力费 + 价值附加费。"""

    __tablename__ = "app_usage_settlement"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("app_task.id"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("app_account.id"), index=True)
    engine_id: Mapped[str] = mapped_column(String(32))
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    base_credits: Mapped[int] = mapped_column(Integer, default=0)   # 算力费
    value_credits: Mapped[int] = mapped_column(Integer, default=0)  # 价值附加费
    total_credits: Mapped[int] = mapped_column(Integer, default=0)
    confirmed_count: Mapped[int] = mapped_column(Integer, default=0)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    info_count: Mapped[int] = mapped_column(Integer, default=0)
    recovered_amount: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)  # 预留：真实追回额
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


# ============================ 客户数据接入（capability: data-ingestion，PRD prd-data-ingestion-field-mapping US-001） ============================
#
# 替代 Javert 进程内接入会话：把"上传→归类→映射→预检→入库"全过程持久化、多租户隔离。
# 5 张表：
#   DataSet        —— 一次接入作业（数据集），状态机 + 汇总
#   DataSetFile    —— 数据集内每个上传文件（原始字节 + 抽出的列/样本 + 自动归类结果）
#   FieldMapping   —— 每个 spoke 的字段映射配置（源列→语义字段 + 键模式 + 日期裁决）
#   IngestPatient  —— 入库后的病案登记（多租户版 DemoPatient，current_filing 供 reconfirm）
#   IngestRecord   —— 病案明细统一表（按 spoke 落 row_json，引擎供数桥按 patient_id 读）


class DataSet(Base):
    """接入批次（数据集）：一个客户一次上传作业，持久化整个接入会话状态。"""

    __tablename__ = "app_dataset"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("app_account.id"), index=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("app_tenant.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    # uploading(上传中) / mapping(映射中) / preflight(预检中) / ingesting(入库中) / ingested(已入库) / failed(失败)
    status: Mapped[str] = mapped_column(String(16), default="uploading")
    hospital_code: Mapped[str | None] = mapped_column(String(64), nullable=True)  # 合成复合键用
    row_counts: Mapped[dict] = mapped_column(JSON, default=dict)         # {spoke: 入库行数}
    preflight: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # 最近一次预检快照 🟢🟡🔴
    node_positions: Mapped[dict] = mapped_column(JSON, default=dict)     # ER 流向图节点拖拽位置
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    ingested_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    files: Mapped[list[DataSetFile]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan"
    )
    mappings: Mapped[list[FieldMapping]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan"
    )


class DataSetFile(Base):
    """数据集内的一个上传文件：原始字节 + 抽出的列/样本 + 自动归类结果。"""

    __tablename__ = "app_dataset_file"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("app_dataset.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    # 原始文件字节（142 VARBINARY(MAX)）。入库时 ETL 需重读全量，故必须落库；deferred 避免列表查询时加载大字段。
    content: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    storage_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)  # 外部存储路径/键（备选）
    spoke: Mapped[str | None] = mapped_column(String(32), nullable=True)  # 归类目标 spoke；None=未归类
    n_rows: Mapped[int] = mapped_column(Integer, default=0)
    columns: Mapped[list] = mapped_column(JSON, default=list)       # 列名清单
    sample_rows: Mapped[list] = mapped_column(JSON, default=list)   # 前 N 行样本
    classify_meta: Mapped[dict] = mapped_column(JSON, default=dict) # {spoke, ambiguous, candidates, reason}
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    dataset: Mapped[DataSet] = relationship(back_populates="files")


class FieldMapping(Base):
    """某 spoke 的字段映射配置：源列→语义字段 + 患者键模式 + 桥表 + 日期裁决。"""

    __tablename__ = "app_field_mapping"
    __table_args__ = (
        UniqueConstraint("dataset_id", "spoke", name="uq_app_field_mapping_dataset_spoke"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("app_dataset.id"), index=True)
    spoke: Mapped[str] = mapped_column(String(32))
    # synth(合成复合键) / asis(原样) / bridge(经桥表归一)
    key_mode: Mapped[str] = mapped_column(String(16), default="synth")
    bridge_config: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # {file, source_col, canonical_col}
    field_map: Mapped[dict] = mapped_column(JSON, default=dict)       # {语义字段: {file, col, auto}}
    date_decisions: Mapped[dict] = mapped_column(JSON, default=dict)  # {"spoke.col": dayfirst(bool)}
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    dataset: Mapped[DataSet] = relationship(back_populates="mappings")


class IngestPatient(Base):
    """入库后的病案登记（多租户版 DemoPatient）。

    current_filing 供 DRG-Reconfirm 作 recommendations；引擎点菜列表取 demo ∪ 本租户上传病案。
    (tenant_id, patient_id) 唯一：同一病案重传按数据集覆盖。
    """

    __tablename__ = "app_patient"
    __table_args__ = (
        UniqueConstraint("tenant_id", "patient_id", name="uq_app_patient_tenant_pid"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(64), index=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("app_dataset.id"), index=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("app_tenant.id"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("app_account.id"))
    name: Mapped[str] = mapped_column(String(255), default="")
    dept: Mapped[str] = mapped_column(String(128), default="")
    # {"main_diagnosis":{"code","name"}, "surgeries":[{"code","name"}]}
    current_filing: Mapped[dict] = mapped_column(JSON, default=dict)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class IngestRecord(Base):
    """病案明细统一表：每行明细按 spoke 落 row_json（对齐 schema_manifest output_schema）。

    引擎供数桥按 (tenant_id, patient_id, spoke) 读取、物化成引擎可消费形态。
    """

    __tablename__ = "app_ingest_record"
    __table_args__ = (
        Index("ix_app_ingest_record_lookup", "tenant_id", "patient_id", "spoke"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("app_dataset.id"), index=True)
    tenant_id: Mapped[str] = mapped_column(String(64))
    patient_id: Mapped[str] = mapped_column(String(64))
    spoke: Mapped[str] = mapped_column(String(32))
    row_json: Mapped[dict] = mapped_column(JSON, default=dict)  # 按 spoke output_schema 的一行
    event_time: Mapped[str | None] = mapped_column(String(32), nullable=True)  # ISO 事件时间，排序/筛选用
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
