"""配置层（任务 1.2）。

统一从环境变量 / .env 读取：LLM 网关地址、Javert API、reconfirm API、DB 连接、
积分换算比率、worker 并发、系统版本（预计算快照失效用）。
"""
from __future__ import annotations

from functools import lru_cache
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """平台运行配置。所有字段可被 `BFF_*` 环境变量覆盖。"""

    model_config = SettingsConfigDict(
        env_prefix="BFF_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ===== 数据库 =====
    # 后端选择：sqlite（默认，本地/离线开发，Mac 无 ODBC 也能跑测试）/ mssql（142 zadig 生产库）
    db_backend: str = "sqlite"
    # sqlite 后端连接串（db_backend=sqlite 时生效）
    db_url: str = "sqlite:///./bff.db"

    # MSSQL（142 zadig）连接参数（db_backend=mssql 时生效）。
    # 默认指向内网 142；生产请用 BFF_MSSQL_PASSWORD 覆盖密码、勿提交真实密码到仓库。
    mssql_host: str = "192.168.31.142"
    mssql_port: int = 1433
    mssql_database: str = "zadig"
    mssql_user: str = "machendong"
    mssql_password: str = "Jyn_Machendong"
    mssql_driver: str = "ODBC Driver 18 for SQL Server"
    # 连接池
    mssql_pool_size: int = 10
    mssql_max_overflow: int = 5
    mssql_pool_timeout: int = 30

    def effective_db_url(self) -> str:
        """按 db_backend 返回真正的 SQLAlchemy 连接串。

        - sqlite：直接用 db_url
        - mssql ：拼 mssql+pyodbc://… 串（host/库/账号/驱动 + TrustServerCertificate）
        """
        if self.db_backend == "mssql":
            user = quote_plus(self.mssql_user)
            pwd = quote_plus(self.mssql_password)
            driver = quote_plus(self.mssql_driver)
            return (
                f"mssql+pyodbc://{user}:{pwd}@{self.mssql_host}:{self.mssql_port}/"
                f"{self.mssql_database}?driver={driver}&TrustServerCertificate=yes"
            )
        return self.db_url

    # 外部引擎
    javert_url: str = "http://127.0.0.1:8090"
    reconfirm_url: str = "http://127.0.0.1:8080"
    # DIP/DRG 分组器（同事的外部服务，工作区内尚无实现）。未配置/不可达时走 stub。
    grouping_url: str = "http://127.0.0.1:8095"
    llm_gateway_url: str = "http://192.168.31.62:30000/v1"

    # DIP 分组测算占位参数（对接正式分组器后由其返回，勿当真值用）：
    # 预测支付 = 病种分值 × dip_point_value(地区点值, 元/点)
    grouping_stub: bool = True          # True=用内置 stub 测算；False=调 grouping_url
    dip_point_value: float = 100.0      # 地区点值占位（元/点）

    # 计量 / 积分：1 积分 = credit_ratio 个 token
    credit_ratio: int = 1000
    # 前台展示汇率：1 积分 ≈ rmb_per_credit 元（实际购买以积分包成交价为准，见 /api/credit-packs）
    rmb_per_credit: float = 0.1

    # 任务编排：worker 并发上限（= GPU 容量，仅实时跑相关）
    worker_concurrency: int = 3

    # 演示免单（US-004）：本阶段「先保证都能跑」对实时/秒出任务都免单。
    # True=跳过余额预检 + 结算计 0 + 钱包记「演示免单」0 流水留痕；False=恢复分层计费。
    demo_free_live: bool = True

    # 当前规则 / 模型版本（预计算快照失效判定）
    system_version: str = "v1-bootstrap"

    # ===== 临床原始数据（本地 CSV/XLS，Javert/data）=====
    # 病案概览 / 命中项目 / 原文对照 的底层数据目录（文书 case_notes.csv、费用 shi_fee.csv、
    # 检验 sy_检验.csv、检查 sy_patient_examination.csv、首页 shi_zd.xls / shi_ss.xls）。
    # 不读 142、不依赖 Javert 进程；将来接数据中台时只改 app/clinical 的字段映射层。
    # 默认空 = 未配置：相关接口返回明确错误（应用照常启动）。本地请在 .env 指向 Javert/data。
    clinical_data_dir: str = ""

    # 外部引擎调用超时（秒）。reconfirm 盲评冷缓存含 note_diagnosis 长尾(可达 11 分钟)，
    # zadig 文档建议 ≥15 分钟；Javert 单规则 ~1 分钟。取 900s 兼容两者。
    engine_timeout: float = 900.0

    # ===== 患者花名册（US-001/002）：复用引擎本地 CSV，非 142 DB =====
    # 过渡来源；数据中台统一表结构后只改这里 / 换 PatientRosterProvider 实现。
    # 缺文件 / 未配置时回退 DemoPatient 种子（sqlite 测试、Mac 无引擎数据也能跑）。
    roster_data_root: str = "/Users/shane/26er"          # 拼默认相对路径用
    roster_notes_csv: str = ""   # 空=data_root/zadig_agent/data/case_notes/case_notes.csv
    roster_fee_csv: str = ""     # 空=data_root/zadig_agent/data/patients/shi_fee.csv
    roster_zd_csv: str = ""      # 空=data_root/Zadig/data/ground_truth/shi_zd.csv（主诊断 GT）
    roster_ss_csv: str = ""      # 空=data_root/Zadig/data/ground_truth/shi_ss.csv（主手术 GT）

    # ===== 客户数据接入：引擎供数桥（路线 A′，US-010） =====
    # 入库时把映射后的明细物化成引擎读取的 overlay CSV，并调引擎 reload 端点刷新缓存。
    # 引擎读 CSV 文件（非 142 表），Reconfirm 启动载入内存故必须 reload。
    # Javert overlay 目录（落 case_notes.csv / shi_fee.csv / shi_zd.csv / shi_ss.csv）
    javert_overlay_dir: str = "./_engine_overlay/javert"
    # Reconfirm data 目录（落 case_notes/case_notes.csv、patients/shi_fee.csv）
    reconfirm_data_dir: str = "./_engine_overlay/reconfirm"
    # 引擎 reload 端点（空串=跳过 reload，仅写 overlay；不可达时降级 warn 不阻塞入库）
    javert_reload_url: str = ""
    reconfirm_reload_url: str = ""


@lru_cache
def get_settings() -> Settings:
    """单例配置（进程内缓存）。"""
    return Settings()
