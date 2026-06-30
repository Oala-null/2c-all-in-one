-- =====================================================================
-- 医保智能审核平台 —— 平台持久化 schema（app_ 前缀，落 142 zadig 库）
-- PRD: app/tasks/prd-yibao-audit-platform.md  US-001
-- 设计原则：
--   * 幂等：每张表用 OBJECT_ID 判存在，可重复执行
--   * 纯增量：只创建 app_ 前缀新表，绝不触碰现有引擎/临床表
--     （patients / case_notes / fees / Javert_audit_runs / drg_reconfirm_audit 等）
--   * 与 BFF ORM 对齐：前 12 张镜像 bff/app/models.py，后 7 张为交易/计费/结算新表
--   * 类型约定：中文 NVARCHAR / ASCII 标识 VARCHAR / JSON NVARCHAR(MAX)
--               金额 DECIMAL(18,2) / token·credit BIGINT / 布尔 BIT
--               时间 DATETIME2(3) DEFAULT SYSUTCDATETIME()
-- 执行：sqlcmd -S 192.168.31.142,1433 -U machendong -P *** -d zadig -C -N -i create_app_schema.sql
-- =====================================================================

SET NOCOUNT ON;
GO

-- ============================ 1. 租户 / 钱包 / 体验码 / 账户 / 会话 ============================

-- 1) 租户
IF OBJECT_ID(N'dbo.app_tenant', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_tenant (
        id          VARCHAR(64)   NOT NULL CONSTRAINT pk_app_tenant PRIMARY KEY,
        name        NVARCHAR(255) NOT NULL,
        role        VARCHAR(32)   NOT NULL CONSTRAINT df_app_tenant_role DEFAULT 'yljg',  -- ybj/yljg/internal
        created_at  DATETIME2(3)  NOT NULL CONSTRAINT df_app_tenant_created DEFAULT SYSUTCDATETIME()
    );
END
GO

-- 2) token 钱包
IF OBJECT_ID(N'dbo.app_wallet', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_wallet (
        id              VARCHAR(64) NOT NULL CONSTRAINT pk_app_wallet PRIMARY KEY,
        balance_tokens  BIGINT      NOT NULL CONSTRAINT df_app_wallet_balance DEFAULT 0,
        source          VARCHAR(16) NOT NULL CONSTRAINT df_app_wallet_source  DEFAULT 'grant',  -- topup/grant
        created_at      DATETIME2(3) NOT NULL CONSTRAINT df_app_wallet_created DEFAULT SYSUTCDATETIME()
    );
END
GO

-- 3) 体验码（试用/演示分发）
IF OBJECT_ID(N'dbo.app_experience_code', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_experience_code (
        id                 VARCHAR(64)   NOT NULL CONSTRAINT pk_app_experience_code PRIMARY KEY,
        code               VARCHAR(64)   NOT NULL,
        created_by         VARCHAR(64)   NOT NULL,
        customer_name      NVARCHAR(255) NULL,
        customer_role      VARCHAR(32)   NOT NULL CONSTRAINT df_app_expcode_role DEFAULT 'yljg',
        scope_engines      NVARCHAR(MAX) NULL,   -- JSON: ["javert","drg_reconfirm"]
        patient_whitelist  NVARCHAR(MAX) NULL,   -- JSON: ["J66252","K03341"]
        quota_tokens       BIGINT        NOT NULL CONSTRAINT df_app_expcode_quota DEFAULT 0,
        expires_at         DATETIME2(3)  NOT NULL,
        status             VARCHAR(16)   NOT NULL CONSTRAINT df_app_expcode_status DEFAULT 'inactive', -- inactive/active/used_up/expired/converted
        preset_menu        NVARCHAR(MAX) NULL,   -- JSON: {engine,patient_id,rules[]}
        wallet_id          VARCHAR(64)   NOT NULL,
        created_at         DATETIME2(3)  NOT NULL CONSTRAINT df_app_expcode_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT uq_app_experience_code_code UNIQUE (code),
        CONSTRAINT fk_app_expcode_wallet FOREIGN KEY (wallet_id) REFERENCES dbo.app_wallet(id)
    );
END
GO

-- 4) 账户（saas/trial/internal）
IF OBJECT_ID(N'dbo.app_account', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_account (
        id                  VARCHAR(64)   NOT NULL CONSTRAINT pk_app_account PRIMARY KEY,
        tenant_id           VARCHAR(64)   NOT NULL,
        phone               VARCHAR(32)   NULL,
        name                NVARCHAR(255) NOT NULL,
        role                VARCHAR(32)   NOT NULL CONSTRAINT df_app_account_role DEFAULT 'yljg',  -- ybj/yljg/internal
        kind                VARCHAR(16)   NOT NULL CONSTRAINT df_app_account_kind DEFAULT 'saas',  -- saas/trial/internal
        wallet_id           VARCHAR(64)   NOT NULL,
        experience_code_id  VARCHAR(64)   NULL,
        created_at          DATETIME2(3)  NOT NULL CONSTRAINT df_app_account_created DEFAULT SYSUTCDATETIME(),
        INDEX ix_app_account_tenant NONCLUSTERED (tenant_id),
        CONSTRAINT fk_app_account_tenant  FOREIGN KEY (tenant_id) REFERENCES dbo.app_tenant(id),
        CONSTRAINT fk_app_account_wallet  FOREIGN KEY (wallet_id) REFERENCES dbo.app_wallet(id),
        CONSTRAINT fk_app_account_expcode FOREIGN KEY (experience_code_id) REFERENCES dbo.app_experience_code(id)
    );
END
GO

-- 5) 登录会话
IF OBJECT_ID(N'dbo.app_auth_session', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_auth_session (
        token       VARCHAR(64)  NOT NULL CONSTRAINT pk_app_auth_session PRIMARY KEY,
        account_id  VARCHAR(64)  NOT NULL,
        created_at  DATETIME2(3) NOT NULL CONSTRAINT df_app_session_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT fk_app_session_account FOREIGN KEY (account_id) REFERENCES dbo.app_account(id)
    );
END
GO

-- 6) 钱包流水（含 order_id 关联充值）
IF OBJECT_ID(N'dbo.app_wallet_txn', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_wallet_txn (
        id            VARCHAR(64)  NOT NULL CONSTRAINT pk_app_wallet_txn PRIMARY KEY,
        wallet_id     VARCHAR(64)  NOT NULL,
        delta_tokens  BIGINT       NOT NULL,                 -- 负=扣减 正=充值/授予
        reason        VARCHAR(64)  NOT NULL,                 -- consume/topup/grant/refund
        task_id       VARCHAR(64)  NULL,
        order_id      VARCHAR(64)  NULL,
        created_at    DATETIME2(3) NOT NULL CONSTRAINT df_app_wallettxn_created DEFAULT SYSUTCDATETIME(),
        INDEX ix_app_wallet_txn_wallet NONCLUSTERED (wallet_id, created_at DESC),
        CONSTRAINT fk_app_wallettxn_wallet FOREIGN KEY (wallet_id) REFERENCES dbo.app_wallet(id)
    );
END
GO

-- 7) 留资
IF OBJECT_ID(N'dbo.app_lead', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_lead (
        id            VARCHAR(64)   NOT NULL CONSTRAINT pk_app_lead PRIMARY KEY,
        code_id       VARCHAR(64)   NOT NULL,
        phone         VARCHAR(32)   NULL,
        organization  NVARCHAR(255) NULL,
        captured_at   DATETIME2(3)  NOT NULL CONSTRAINT df_app_lead_captured DEFAULT SYSUTCDATETIME(),
        CONSTRAINT fk_app_lead_code FOREIGN KEY (code_id) REFERENCES dbo.app_experience_code(id)
    );
END
GO

-- ============================ 8. demo 病案 / 规则菜单 / 预计算库 ============================

-- 8) demo 病案
IF OBJECT_ID(N'dbo.app_demo_patient', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_demo_patient (
        patient_id       VARCHAR(64)   NOT NULL CONSTRAINT pk_app_demo_patient PRIMARY KEY,
        name             NVARCHAR(255) NOT NULL CONSTRAINT df_app_demopat_name DEFAULT N'',
        dept             NVARCHAR(128) NOT NULL CONSTRAINT df_app_demopat_dept DEFAULT N'',
        current_filing   NVARCHAR(MAX) NULL,   -- JSON: {main_diagnosis,surgeries[]}
        meta             NVARCHAR(MAX) NULL    -- JSON
    );
END
GO

-- 9) Javert 策展规则菜单
IF OBJECT_ID(N'dbo.app_menu_rule', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_menu_rule (
        rule_id      VARCHAR(32)   NOT NULL CONSTRAINT pk_app_menu_rule PRIMARY KEY,
        engine_id    VARCHAR(32)   NOT NULL CONSTRAINT df_app_menurule_engine DEFAULT 'javert',
        [group]      VARCHAR(8)    NOT NULL CONSTRAINT df_app_menurule_group DEFAULT '',   -- M1-M8
        group_name   NVARCHAR(64)  NOT NULL CONSTRAINT df_app_menurule_groupname DEFAULT N'',
        name         NVARCHAR(255) NOT NULL CONSTRAINT df_app_menurule_name DEFAULT N'',
        priority     VARCHAR(4)    NOT NULL CONSTRAINT df_app_menurule_priority DEFAULT 'P2', -- P0-P3
        status       VARCHAR(16)   NOT NULL CONSTRAINT df_app_menurule_status DEFAULT 'ready',
        cost_tokens  BIGINT        NOT NULL CONSTRAINT df_app_menurule_cost DEFAULT 0,
        in_menu      BIT           NOT NULL CONSTRAINT df_app_menurule_inmenu DEFAULT 0,
        validated    BIT           NOT NULL CONSTRAINT df_app_menurule_validated DEFAULT 0
    );
END
GO

-- 10) 预计算库
IF OBJECT_ID(N'dbo.app_precompute_result', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_precompute_result (
        id              VARCHAR(64)   NOT NULL CONSTRAINT pk_app_precompute PRIMARY KEY,
        engine_id       VARCHAR(32)   NOT NULL,
        patient_id      VARCHAR(64)   NOT NULL,
        rule_id         VARCHAR(32)   NULL,                  -- reconfirm 为 NULL
        verdict_raw     VARCHAR(32)   NOT NULL CONSTRAINT df_app_precompute_verdict DEFAULT '',
        cost_tokens     BIGINT        NOT NULL CONSTRAINT df_app_precompute_cost DEFAULT 0,
        raw_json        NVARCHAR(MAX) NULL,
        finding_json    NVARCHAR(MAX) NULL,
        system_version  VARCHAR(64)   NOT NULL CONSTRAINT df_app_precompute_ver DEFAULT '',
        stale           BIT           NOT NULL CONSTRAINT df_app_precompute_stale DEFAULT 0,
        created_at      DATETIME2(3)  NOT NULL CONSTRAINT df_app_precompute_created DEFAULT SYSUTCDATETIME(),
        INDEX ix_app_precompute_lookup NONCLUSTERED (engine_id, patient_id, rule_id)
    );
END
GO

-- ============================ 11. 任务编排 ============================

-- 11) 任务（job 表）
IF OBJECT_ID(N'dbo.app_task', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_task (
        id                VARCHAR(64)   NOT NULL CONSTRAINT pk_app_task PRIMARY KEY,
        account_id        VARCHAR(64)   NOT NULL,
        tenant_id         VARCHAR(64)   NOT NULL,
        name              NVARCHAR(255) NOT NULL CONSTRAINT df_app_task_name DEFAULT N'',
        engine_id         VARCHAR(32)   NOT NULL,
        config            NVARCHAR(MAX) NULL,   -- JSON: {patient_id,rules?}
        status            VARCHAR(16)   NOT NULL CONSTRAINT df_app_task_status DEFAULT 'pending', -- pending/running/completed/failed
        source            VARCHAR(16)   NOT NULL CONSTRAINT df_app_task_source DEFAULT 'assembled', -- assembled/live
        projected_tokens  BIGINT        NOT NULL CONSTRAINT df_app_task_proj DEFAULT 0,
        consumed_tokens   BIGINT        NOT NULL CONSTRAINT df_app_task_cons DEFAULT 0,
        progress          INT           NOT NULL CONSTRAINT df_app_task_progress DEFAULT 0,
        error             NVARCHAR(MAX) NULL,
        native_result     NVARCHAR(MAX) NULL,   -- JSON: 引擎原生结果（javert result[] / reconfirm 响应），UnifiedFinding 之外的原生面板数据源
        created_at        DATETIME2(3)  NOT NULL CONSTRAINT df_app_task_created DEFAULT SYSUTCDATETIME(),
        started_at        DATETIME2(3)  NULL,
        completed_at      DATETIME2(3)  NULL,
        INDEX ix_app_task_tenant  NONCLUSTERED (tenant_id, created_at DESC),
        INDEX ix_app_task_account NONCLUSTERED (account_id),
        CONSTRAINT fk_app_task_account FOREIGN KEY (account_id) REFERENCES dbo.app_account(id),
        CONSTRAINT fk_app_task_tenant  FOREIGN KEY (tenant_id) REFERENCES dbo.app_tenant(id)
    );
END
GO

-- 11b) 增量列：native_result（旧库幂等补列；与上方 CREATE TABLE 对齐，存引擎原生结果 JSON）
IF OBJECT_ID(N'dbo.app_task', N'U') IS NOT NULL
   AND COL_LENGTH(N'dbo.app_task', N'native_result') IS NULL
BEGIN
    ALTER TABLE dbo.app_task ADD native_result NVARCHAR(MAX) NULL;
END
GO

-- 12) 任务疑点（UnifiedFinding 持久化行）
IF OBJECT_ID(N'dbo.app_task_finding', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_task_finding (
        id            VARCHAR(64)   NOT NULL CONSTRAINT pk_app_task_finding PRIMARY KEY,
        task_id       VARCHAR(64)   NOT NULL,
        finding_json  NVARCHAR(MAX) NULL,   -- 完整 UnifiedFinding
        verdict       VARCHAR(32)   NOT NULL,  -- confirmed_issue/needs_review/info
        engine_id     VARCHAR(32)   NOT NULL,
        cost_tokens   BIGINT        NOT NULL CONSTRAINT df_app_finding_cost DEFAULT 0,
        INDEX ix_app_task_finding_task NONCLUSTERED (task_id),
        CONSTRAINT fk_app_finding_task FOREIGN KEY (task_id) REFERENCES dbo.app_task(id)
    );
END
GO

-- ============================ 13. 计费 / 交易 / 结算（新增） ============================

-- 13) 定价目录（DB 驱动，US-005）
IF OBJECT_ID(N'dbo.app_pricing_catalog', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_pricing_catalog (
        id                      VARCHAR(64)   NOT NULL CONSTRAINT pk_app_pricing PRIMARY KEY,
        engine_id               VARCHAR(32)   NOT NULL,
        module_id               VARCHAR(64)   NULL,           -- 服务模块标识 fee_compliance / diag_rationality ...
        module_name             NVARCHAR(128) NULL,
        base_credit_per_case    BIGINT        NOT NULL CONSTRAINT df_app_pricing_base DEFAULT 0,   -- 基础算力费兜底(token 缺失时)
        token_markup            DECIMAL(9,4)  NOT NULL CONSTRAINT df_app_pricing_markup DEFAULT 1.0, -- 算力加成系数
        value_credit_confirmed  BIGINT        NOT NULL CONSTRAINT df_app_pricing_vconf DEFAULT 0,  -- 确诊疑点价值附加费/个
        value_credit_review     BIGINT        NOT NULL CONSTRAINT df_app_pricing_vrev DEFAULT 0,   -- 待核
        value_credit_info       BIGINT        NOT NULL CONSTRAINT df_app_pricing_vinfo DEFAULT 0,  -- 提示
        active                  BIT           NOT NULL CONSTRAINT df_app_pricing_active DEFAULT 1,
        created_at              DATETIME2(3)  NOT NULL CONSTRAINT df_app_pricing_created DEFAULT SYSUTCDATETIME(),
        updated_at              DATETIME2(3)  NOT NULL CONSTRAINT df_app_pricing_updated DEFAULT SYSUTCDATETIME(),
        INDEX ix_app_pricing_lookup NONCLUSTERED (engine_id, module_id)
    );
END
GO

-- 14) RMB 积分包（US-006）
IF OBJECT_ID(N'dbo.app_credit_pack', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_credit_pack (
        id             VARCHAR(64)   NOT NULL CONSTRAINT pk_app_credit_pack PRIMARY KEY,
        name           NVARCHAR(128) NOT NULL,
        rmb_price      DECIMAL(18,2) NOT NULL,
        credits        BIGINT        NOT NULL,                 -- 基础积分
        bonus_credits  BIGINT        NOT NULL CONSTRAINT df_app_pack_bonus DEFAULT 0,  -- 赠送
        active         BIT           NOT NULL CONSTRAINT df_app_pack_active DEFAULT 1,
        sort_order     INT           NOT NULL CONSTRAINT df_app_pack_sort DEFAULT 0,
        created_at     DATETIME2(3)  NOT NULL CONSTRAINT df_app_pack_created DEFAULT SYSUTCDATETIME()
    );
END
GO

-- 15) 订单（状态机，US-007）
IF OBJECT_ID(N'dbo.app_order', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_order (
        id             VARCHAR(64)   NOT NULL CONSTRAINT pk_app_order PRIMARY KEY,
        order_no       VARCHAR(40)   NOT NULL,                 -- 服务端生成订单号
        account_id     VARCHAR(64)   NOT NULL,
        tenant_id      VARCHAR(64)   NULL,
        kind           VARCHAR(16)   NOT NULL CONSTRAINT df_app_order_kind DEFAULT 'credit_pack', -- credit_pack/service
        status         VARCHAR(20)   NOT NULL CONSTRAINT df_app_order_status DEFAULT 'created',   -- created/pending_payment/paid/refunded/cancelled/expired
        amount_rmb     DECIMAL(18,2) NOT NULL CONSTRAINT df_app_order_amount DEFAULT 0,
        credits_total  BIGINT        NOT NULL CONSTRAINT df_app_order_credits DEFAULT 0,          -- 含赠送
        currency       VARCHAR(8)    NOT NULL CONSTRAINT df_app_order_ccy DEFAULT 'CNY',
        meta           NVARCHAR(MAX) NULL,   -- JSON 购物意图快照
        created_at     DATETIME2(3)  NOT NULL CONSTRAINT df_app_order_created DEFAULT SYSUTCDATETIME(),
        paid_at        DATETIME2(3)  NULL,
        expires_at     DATETIME2(3)  NULL,
        CONSTRAINT uq_app_order_no UNIQUE (order_no),
        INDEX ix_app_order_account NONCLUSTERED (account_id, created_at DESC),
        CONSTRAINT fk_app_order_account FOREIGN KEY (account_id) REFERENCES dbo.app_account(id)
    );
END
GO

-- 16) 订单明细
IF OBJECT_ID(N'dbo.app_order_item', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_order_item (
        id              VARCHAR(64)   NOT NULL CONSTRAINT pk_app_order_item PRIMARY KEY,
        order_id        VARCHAR(64)   NOT NULL,
        item_type       VARCHAR(24)   NOT NULL,                -- credit_pack/engine_service
        ref_id          VARCHAR(64)   NULL,                    -- credit_pack_id / pricing_catalog_id
        name            NVARCHAR(128) NOT NULL,
        quantity        INT           NOT NULL CONSTRAINT df_app_orderitem_qty DEFAULT 1,
        unit_price_rmb  DECIMAL(18,2) NOT NULL CONSTRAINT df_app_orderitem_price DEFAULT 0,
        credits         BIGINT        NOT NULL CONSTRAINT df_app_orderitem_credits DEFAULT 0,
        meta            NVARCHAR(MAX) NULL,
        INDEX ix_app_order_item_order NONCLUSTERED (order_id),
        CONSTRAINT fk_app_orderitem_order FOREIGN KEY (order_id) REFERENCES dbo.app_order(id)
    );
END
GO

-- 17) 支付（可插拔 Provider，US-008/009）
IF OBJECT_ID(N'dbo.app_payment', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_payment (
        id            VARCHAR(64)   NOT NULL CONSTRAINT pk_app_payment PRIMARY KEY,
        order_id      VARCHAR(64)   NOT NULL,
        provider      VARCHAR(24)   NOT NULL CONSTRAINT df_app_payment_provider DEFAULT 'mock',  -- mock/wechat/alipay
        intent_id     VARCHAR(128)  NOT NULL,                  -- provider 侧意图号（幂等键）
        status        VARCHAR(20)   NOT NULL CONSTRAINT df_app_payment_status DEFAULT 'created', -- created/pending/succeeded/failed/cancelled/refunded
        amount_rmb    DECIMAL(18,2) NOT NULL CONSTRAINT df_app_payment_amount DEFAULT 0,
        currency      VARCHAR(8)    NOT NULL CONSTRAINT df_app_payment_ccy DEFAULT 'CNY',
        raw_callback  NVARCHAR(MAX) NULL,   -- JSON 回调原文
        created_at    DATETIME2(3)  NOT NULL CONSTRAINT df_app_payment_created DEFAULT SYSUTCDATETIME(),
        paid_at       DATETIME2(3)  NULL,
        CONSTRAINT uq_app_payment_intent UNIQUE (intent_id),
        INDEX ix_app_payment_order NONCLUSTERED (order_id),
        CONSTRAINT fk_app_payment_order FOREIGN KEY (order_id) REFERENCES dbo.app_order(id)
    );
END
GO

-- 18) 授权/兑换码（兑换积分 or 绑定服务范围份数）
IF OBJECT_ID(N'dbo.app_auth_code', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_auth_code (
        id                 VARCHAR(64)   NOT NULL CONSTRAINT pk_app_auth_code PRIMARY KEY,
        code               VARCHAR(64)   NOT NULL,
        kind               VARCHAR(16)   NOT NULL CONSTRAINT df_app_authcode_kind DEFAULT 'redeem',  -- redeem/service
        credits            BIGINT        NOT NULL CONSTRAINT df_app_authcode_credits DEFAULT 0,
        scope_engines      NVARCHAR(MAX) NULL,   -- JSON
        patient_whitelist  NVARCHAR(MAX) NULL,   -- JSON
        total_cases        INT           NOT NULL CONSTRAINT df_app_authcode_total DEFAULT 0,
        used_cases         INT           NOT NULL CONSTRAINT df_app_authcode_used DEFAULT 0,
        status             VARCHAR(16)   NOT NULL CONSTRAINT df_app_authcode_status DEFAULT 'active', -- active/redeemed/expired/disabled
        bound_account_id   VARCHAR(64)   NULL,
        wallet_id          VARCHAR(64)   NULL,
        expires_at         DATETIME2(3)  NULL,
        created_by         VARCHAR(64)   NULL,
        created_at         DATETIME2(3)  NOT NULL CONSTRAINT df_app_authcode_created DEFAULT SYSUTCDATETIME(),
        redeemed_at        DATETIME2(3)  NULL,
        CONSTRAINT uq_app_auth_code_code UNIQUE (code)
    );
END
GO

-- 19) 用量结算台账（分层定价落账，US-010）
IF OBJECT_ID(N'dbo.app_usage_settlement', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_usage_settlement (
        id                VARCHAR(64)   NOT NULL CONSTRAINT pk_app_usage_settlement PRIMARY KEY,
        task_id           VARCHAR(64)   NOT NULL,
        account_id        VARCHAR(64)   NOT NULL,
        engine_id         VARCHAR(32)   NOT NULL,
        output_tokens     BIGINT        NOT NULL CONSTRAINT df_app_settle_tokens DEFAULT 0,
        base_credits      BIGINT        NOT NULL CONSTRAINT df_app_settle_base DEFAULT 0,   -- 算力费
        value_credits     BIGINT        NOT NULL CONSTRAINT df_app_settle_value DEFAULT 0,  -- 价值附加费
        total_credits     BIGINT        NOT NULL CONSTRAINT df_app_settle_total DEFAULT 0,
        confirmed_count   INT           NOT NULL CONSTRAINT df_app_settle_conf DEFAULT 0,
        review_count      INT           NOT NULL CONSTRAINT df_app_settle_rev DEFAULT 0,
        info_count        INT           NOT NULL CONSTRAINT df_app_settle_info DEFAULT 0,
        recovered_amount  DECIMAL(18,2) NULL,   -- 预留: 真实追回额（企业版成功费用）
        created_at        DATETIME2(3)  NOT NULL CONSTRAINT df_app_settle_created DEFAULT SYSUTCDATETIME(),
        INDEX ix_app_settle_task    NONCLUSTERED (task_id),
        INDEX ix_app_settle_account NONCLUSTERED (account_id, created_at DESC),
        CONSTRAINT fk_app_settle_task    FOREIGN KEY (task_id)    REFERENCES dbo.app_task(id),
        CONSTRAINT fk_app_settle_account FOREIGN KEY (account_id) REFERENCES dbo.app_account(id)
    );
END
GO

-- ============================ 20. 客户数据接入（data-ingestion，PRD prd-data-ingestion-field-mapping US-001） ============================

-- 20) 接入批次（数据集）—— 持久化接入会话
IF OBJECT_ID(N'dbo.app_dataset', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_dataset (
        id              VARCHAR(64)   NOT NULL CONSTRAINT pk_app_dataset PRIMARY KEY,
        account_id      VARCHAR(64)   NOT NULL,
        tenant_id       VARCHAR(64)   NOT NULL,
        name            NVARCHAR(255) NOT NULL CONSTRAINT df_app_dataset_name DEFAULT N'',
        status          VARCHAR(16)   NOT NULL CONSTRAINT df_app_dataset_status DEFAULT 'uploading', -- uploading/mapping/preflight/ingesting/ingested/failed
        hospital_code   VARCHAR(64)   NULL,
        row_counts      NVARCHAR(MAX) NULL,   -- JSON: {spoke: 入库行数}
        preflight       NVARCHAR(MAX) NULL,   -- JSON: 最近一次预检快照
        node_positions  NVARCHAR(MAX) NULL,   -- JSON: ER 流向图节点位置
        created_at      DATETIME2(3)  NOT NULL CONSTRAINT df_app_dataset_created DEFAULT SYSUTCDATETIME(),
        ingested_at     DATETIME2(3)  NULL,
        INDEX ix_app_dataset_tenant  NONCLUSTERED (tenant_id, created_at DESC),
        INDEX ix_app_dataset_account NONCLUSTERED (account_id),
        CONSTRAINT fk_app_dataset_account FOREIGN KEY (account_id) REFERENCES dbo.app_account(id),
        CONSTRAINT fk_app_dataset_tenant  FOREIGN KEY (tenant_id)  REFERENCES dbo.app_tenant(id)
    );
END
GO

-- 21) 数据集内上传文件（原始字节 + 抽列/样本 + 自动归类）
IF OBJECT_ID(N'dbo.app_dataset_file', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_dataset_file (
        id             VARCHAR(64)    NOT NULL CONSTRAINT pk_app_dataset_file PRIMARY KEY,
        dataset_id     VARCHAR(64)    NOT NULL,
        filename       NVARCHAR(255)  NOT NULL,
        content        VARBINARY(MAX) NULL,   -- 原始文件字节（入库 ETL 重读全量）
        storage_ref    NVARCHAR(512)  NULL,   -- 外部存储路径/键（备选）
        spoke          VARCHAR(32)    NULL,   -- 归类目标 spoke；NULL=未归类
        n_rows         INT            NOT NULL CONSTRAINT df_app_dsfile_rows DEFAULT 0,
        columns        NVARCHAR(MAX)  NULL,   -- JSON: 列名清单
        sample_rows    NVARCHAR(MAX)  NULL,   -- JSON: 前 N 行样本
        classify_meta  NVARCHAR(MAX)  NULL,   -- JSON: {spoke,ambiguous,candidates,reason}
        uploaded_at    DATETIME2(3)   NOT NULL CONSTRAINT df_app_dsfile_uploaded DEFAULT SYSUTCDATETIME(),
        INDEX ix_app_dataset_file_dataset NONCLUSTERED (dataset_id),
        CONSTRAINT fk_app_dsfile_dataset FOREIGN KEY (dataset_id) REFERENCES dbo.app_dataset(id)
    );
END
GO

-- 22) 字段映射配置（每 spoke 一条）
IF OBJECT_ID(N'dbo.app_field_mapping', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_field_mapping (
        id              VARCHAR(64)   NOT NULL CONSTRAINT pk_app_field_mapping PRIMARY KEY,
        dataset_id      VARCHAR(64)   NOT NULL,
        spoke           VARCHAR(32)   NOT NULL,
        key_mode        VARCHAR(16)   NOT NULL CONSTRAINT df_app_fmap_keymode DEFAULT 'synth', -- synth/asis/bridge
        bridge_config   NVARCHAR(MAX) NULL,   -- JSON: {file,source_col,canonical_col}
        field_map       NVARCHAR(MAX) NULL,   -- JSON: {语义字段:{file,col,auto}}
        date_decisions  NVARCHAR(MAX) NULL,   -- JSON: {"spoke.col": dayfirst}
        updated_at      DATETIME2(3)  NOT NULL CONSTRAINT df_app_fmap_updated DEFAULT SYSUTCDATETIME(),
        INDEX ix_app_field_mapping_dataset NONCLUSTERED (dataset_id),
        CONSTRAINT uq_app_field_mapping_dataset_spoke UNIQUE (dataset_id, spoke),
        CONSTRAINT fk_app_fmap_dataset FOREIGN KEY (dataset_id) REFERENCES dbo.app_dataset(id)
    );
END
GO

-- 23) 入库病案登记（多租户版 demo 病案；current_filing 供 reconfirm）
IF OBJECT_ID(N'dbo.app_patient', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_patient (
        id              VARCHAR(64)   NOT NULL CONSTRAINT pk_app_patient PRIMARY KEY,
        patient_id      VARCHAR(64)   NOT NULL,
        dataset_id      VARCHAR(64)   NOT NULL,
        tenant_id       VARCHAR(64)   NOT NULL,
        account_id      VARCHAR(64)   NOT NULL,
        name            NVARCHAR(255) NOT NULL CONSTRAINT df_app_patient_name DEFAULT N'',
        dept            NVARCHAR(128) NOT NULL CONSTRAINT df_app_patient_dept DEFAULT N'',
        current_filing  NVARCHAR(MAX) NULL,   -- JSON: {main_diagnosis,surgeries[]}
        meta            NVARCHAR(MAX) NULL,   -- JSON
        created_at      DATETIME2(3)  NOT NULL CONSTRAINT df_app_patient_created DEFAULT SYSUTCDATETIME(),
        INDEX ix_app_patient_pid     NONCLUSTERED (patient_id),
        INDEX ix_app_patient_dataset NONCLUSTERED (dataset_id),
        INDEX ix_app_patient_tenant  NONCLUSTERED (tenant_id),
        CONSTRAINT uq_app_patient_tenant_pid UNIQUE (tenant_id, patient_id),
        CONSTRAINT fk_app_patient_dataset FOREIGN KEY (dataset_id) REFERENCES dbo.app_dataset(id),
        CONSTRAINT fk_app_patient_tenant  FOREIGN KEY (tenant_id)  REFERENCES dbo.app_tenant(id),
        CONSTRAINT fk_app_patient_account FOREIGN KEY (account_id) REFERENCES dbo.app_account(id)
    );
END
GO

-- 24) 病案明细统一表（按 spoke 落 row_json；引擎供数桥读）
IF OBJECT_ID(N'dbo.app_ingest_record', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.app_ingest_record (
        id           VARCHAR(64)   NOT NULL CONSTRAINT pk_app_ingest_record PRIMARY KEY,
        dataset_id   VARCHAR(64)   NOT NULL,
        tenant_id    VARCHAR(64)   NOT NULL,
        patient_id   VARCHAR(64)   NOT NULL,
        spoke        VARCHAR(32)   NOT NULL,
        row_json     NVARCHAR(MAX) NULL,   -- JSON: 按 spoke output_schema 的一行
        event_time   VARCHAR(32)   NULL,   -- ISO 事件时间，排序/筛选用
        created_at   DATETIME2(3)  NOT NULL CONSTRAINT df_app_ingrec_created DEFAULT SYSUTCDATETIME(),
        INDEX ix_app_ingest_record_lookup  NONCLUSTERED (tenant_id, patient_id, spoke),
        INDEX ix_app_ingest_record_dataset NONCLUSTERED (dataset_id),
        CONSTRAINT fk_app_ingrec_dataset FOREIGN KEY (dataset_id) REFERENCES dbo.app_dataset(id)
    );
END
GO

PRINT 'app_* schema ensured (24 tables).';
GO
