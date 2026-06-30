// package-audit-flow Mock 数据源（细项↔引擎映射 + 定价 + 预设套餐 + 激活码 + 跑批模板）。
// 定价数字为占位（OQ-2，DB 驱动后定档）。引擎绑定诚实对应可独立跑的能力（D4）。
import type {
  ActivationCode,
  CaseResult,
  PresetPackage,
  ServiceCategory,
  SubItem,
} from '@/types';
import type {
  JavertAuditResult,
  PatientOverview,
  RawPatientData,
  ReconfirmNativeResult,
} from '@/types/api';

// ===== Layer1 营销分类 → Layer2 真细项（诚实绑定引擎）=====
export const serviceCategories: ServiceCategory[] = [
  {
    id: 'coding',
    name: '编码与分组复核',
    emoji: '🧬',
    icon: 'FileCode',
    description: 'AI 复核主诊断 / 手术编码，识别高低套分组风险',
    subItems: [
      { id: 'cd-main', name: '主诊断编码复核', desc: '复核主要诊断选择是否成立', pricePerCase: 4.5, binding: { engine: 'reconfirm', slot: 'main_diagnosis' } },
      { id: 'cd-surg', name: '手术操作编码复核', desc: '复核手术/操作编码是否有文书支持', pricePerCase: 4.5, binding: { engine: 'reconfirm', slot: 'surgery' } },
      { id: 'cd-group', name: '高/低套分组风险', desc: '基于复核结果比对分组合理性（即将上线）', pricePerCase: 0, binding: { engine: 'reconfirm', slot: 'grouping', comingSoon: true } },
      { id: 'cd-drg', name: 'DRG/DIP 分组校验', desc: '入组逻辑校验（即将上线）', pricePerCase: 0, binding: { engine: 'dip', comingSoon: true } },
    ],
  },
  {
    id: 'compliance',
    name: '费用合规监测',
    emoji: '🛡',
    icon: 'ShieldCheck',
    description: '逐条审查收费明细，关联政策依据定位违规',
    subItems: [
      { id: 'cm-dup', name: '重复收费检测', desc: '同项目重复计费', pricePerCase: 2.5, binding: { engine: 'javert', ruleCode: 'M1', ruleId: 'R101' } },
      { id: 'cm-swap', name: '串换项目收费', desc: '低码高套 / 项目串换', pricePerCase: 3.0, binding: { engine: 'javert', ruleCode: 'M3', ruleId: 'R305' } },
      { id: 'cm-fake', name: '虚构服务检测', desc: '无文书支撑的收费项', pricePerCase: 3.5, binding: { engine: 'javert', ruleCode: 'M5', ruleId: 'R508' } },
      { id: 'cm-over', name: '超标准收费检测', desc: '超物价/超限价收费', pricePerCase: 2.5, binding: { engine: 'javert', ruleCode: 'M4', ruleId: 'R412' } },
      { id: 'cm-drug', name: '药品限定支付范围', desc: '医保限定适应症外用药', pricePerCase: 3.0, binding: { engine: 'javert', ruleCode: 'M7', ruleId: 'R701' } },
      { id: 'cm-mat', name: '耗材限定支付范围', desc: '耗材限定支付范围外', pricePerCase: 3.0, binding: { engine: 'javert', ruleCode: 'M8', ruleId: 'R803' } },
    ],
  },
  {
    id: 'rationality',
    name: '诊疗合理性审核',
    emoji: '🩺',
    icon: 'Stethoscope',
    description: '结合诊断与文书判断检查 / 用药 / 诊疗是否合理',
    subItems: [
      { id: 'rt-exam', name: '过度 / 无指征检查', desc: '无指征的检查检验', pricePerCase: 3.5, binding: { engine: 'javert', ruleCode: 'M2', ruleId: 'R208' } },
      { id: 'rt-treat', name: '过度诊疗路径', desc: '超出临床路径的诊疗', pricePerCase: 4.0, binding: { engine: 'javert', ruleCode: 'M6', ruleId: 'R602' } },
      { id: 'rt-drug', name: '超量 / 无指征用药', desc: '超量或无指征用药', pricePerCase: 3.5, binding: { engine: 'javert', ruleCode: 'M8', ruleId: 'R811' } },
    ],
  },
  {
    id: 'analysis',
    name: '费用专项分析',
    emoji: '📊',
    icon: 'BarChart3',
    description: '费用构成 / 同类对比 / 重点监控（统计聚合，便宜赠送）',
    subItems: [
      { id: 'fa-struct', name: '费用结构分析', desc: '药/耗/检/治占比拆解', pricePerCase: 1.5, binding: { engine: 'stat' } },
      { id: 'fa-compare', name: '同类病案费用对比', desc: '同 DRG 组费用偏离', pricePerCase: 2.0, binding: { engine: 'stat' } },
      { id: 'fa-monitor', name: '重点监控品种标记', desc: '重点监控药品/耗材', pricePerCase: 1.5, binding: { engine: 'stat' } },
    ],
  },
];

// 扁平索引
const ALL_SUBITEMS: SubItem[] = serviceCategories.flatMap((c) => c.subItems);

export function findSubItem(id: string): (SubItem & { categoryName: string; categoryId: string }) | null {
  for (const c of serviceCategories) {
    const s = c.subItems.find((x) => x.id === id);
    if (s) return { ...s, categoryName: c.name, categoryId: c.id };
  }
  return null;
}

// 每份单价 = Σ勾选细项单价
export function sumUnitPrice(subItemIds: string[]): number {
  const total = subItemIds.reduce((acc, id) => acc + (findSubItem(id)?.pricePerCase ?? 0), 0);
  return Math.round(total * 100) / 100;
}

// 套餐每份单价 = Σ细项 × 折扣
export function packageUnitPrice(pkg: PresetPackage): { original: number; discounted: number } {
  const original = sumUnitPrice(pkg.subItemIds);
  return { original, discounted: Math.round(original * pkg.discount * 100) / 100 };
}

// 购买的细项涉及哪些营销分类（驱动跑批阶段与详情 Tab）
export function categoriesOf(subItemIds: string[]): Set<string> {
  const set = new Set<string>();
  for (const id of subItemIds) {
    const s = findSubItem(id);
    if (s) set.add(s.categoryId);
  }
  return set;
}

export function hasEngine(subItemIds: string[], engine: 'javert' | 'reconfirm'): boolean {
  return subItemIds.some((id) => findSubItem(id)?.binding.engine === engine);
}

// ===== 预设套餐（跨分类 + 折扣）=====
export const presetPackages: PresetPackage[] = [
  {
    id: 'pkg-coding',
    name: '编码质控包',
    description: '主诊 + 手术编码复核，适合日常编码质控',
    subItemIds: ['cd-main', 'cd-surg'],
    discount: 0.9,
  },
  {
    id: 'pkg-compliance',
    name: '合规审查包',
    description: '费用合规 + 诊疗合理性全覆盖',
    subItemIds: ['cm-dup', 'cm-swap', 'cm-fake', 'cm-drug', 'rt-exam', 'rt-drug', 'fa-struct'],
    discount: 0.85,
    recommended: true,
  },
  {
    id: 'pkg-full',
    name: '全维审核包',
    description: '编码 + 合规 + 诊疗 + 费用分析，全部细项最高性价比',
    subItemIds: ALL_SUBITEMS.filter((s) => !s.binding.comingSoon).map((s) => s.id),
    discount: 0.75,
  },
];

// ===== 种子激活码（首登钱包不空）=====
export const seedActivationCodes: ActivationCode[] = [
  {
    code: 'AUTH-DEMO0001',
    packageName: '合规审查包',
    subItemIds: presetPackages[1].subItemIds,
    quotaTotal: 100,
    quotaUsed: 18,
    unitPrice: packageUnitPrice(presetPackages[1]).discounted,
    issuedAt: '2026-05-01T09:00:00',
    expiry: '2026-12-31',
  },
];

// ===== EDA 样例数据集（含模式化 PII 列，供脱敏演示；上传非 CSV 时回退此样例）=====
export const sampleDataset = {
  headers: ['住院号', '姓名', '身份证号', '手机号', '邮箱', '主诊断', '总费用', '入院日期'],
  rows: [
    ['ZY20260001', '张**', '110105199003078215', '13800138000', 'zhang@hosp.cn', '急性心肌梗死', '28500.00', '2026-03-01'],
    ['ZY20260002', '李**', '310101198805129043', '13912345678', 'li@hosp.cn', '2型糖尿病', '12300.50', '2026-03-02'],
    ['ZY20260003', '王**', '440308197212016531', '13700137000', 'wang@hosp.cn', '脑梗死', '45600.00', '2026-03-02'],
    ['ZY20260004', '赵**', '120103196509224428', '13600136000', 'zhao@hosp.cn', '社区获得性肺炎', '8900.00', '2026-03-03'],
    ['ZY20260005', '钱**', '510107194811301517', '13511112222', 'qian@hosp.cn', '股骨颈骨折', '32100.00', '2026-03-03'],
    ['ZY20260006', '孙**', '330106198302145520', '13433334444', 'sun@hosp.cn', '冠状动脉粥样硬化性心脏病', '21800.00', '2026-03-04'],
  ],
};

// ===== 跑批病案种子（生成 CaseResult 用，循环取样保证多样性）=====
export const caseSeeds: Omit<CaseResult, 'id' | 'caseNo'>[] = [
  { patientName: '张**', gender: '男', age: 65, dept: '心血管内科', mainDiagnosis: '急性心肌梗死', drgGroup: 'FB19', violationCount: 3, riskScore: 78, totalFee: 28500, profitLoss: -2300, status: 'warning' },
  { patientName: '李**', gender: '女', age: 58, dept: '内分泌科', mainDiagnosis: '2型糖尿病', drgGroup: 'KT19', violationCount: 0, riskScore: 22, totalFee: 12300, profitLoss: 1200, status: 'pass' },
  { patientName: '王**', gender: '男', age: 72, dept: '神经内科', mainDiagnosis: '脑梗死', drgGroup: 'BR29', violationCount: 5, riskScore: 92, totalFee: 45600, profitLoss: -5400, status: 'risk' },
  { patientName: '赵**', gender: '女', age: 45, dept: '呼吸内科', mainDiagnosis: '社区获得性肺炎', drgGroup: 'ES31', violationCount: 1, riskScore: 48, totalFee: 8900, profitLoss: 600, status: 'warning' },
  { patientName: '钱**', gender: '男', age: 80, dept: '骨科', mainDiagnosis: '股骨颈骨折', drgGroup: 'IC39', violationCount: 0, riskScore: 30, totalFee: 32100, profitLoss: 2100, status: 'pass' },
  { patientName: '孙**', gender: '男', age: 61, dept: '心血管内科', mainDiagnosis: '冠状动脉粥样硬化性心脏病', drgGroup: 'FM19', violationCount: 4, riskScore: 81, totalFee: 21800, profitLoss: -1800, status: 'risk' },
  { patientName: '周**', gender: '女', age: 53, dept: '普外科', mainDiagnosis: '急性阑尾炎', drgGroup: 'GD29', violationCount: 2, riskScore: 55, totalFee: 15600, profitLoss: -400, status: 'warning' },
  { patientName: '吴**', gender: '男', age: 68, dept: '泌尿外科', mainDiagnosis: '前列腺增生', drgGroup: 'MA19', violationCount: 1, riskScore: 41, totalFee: 18900, profitLoss: 300, status: 'warning' },
];

// ===== 单患者多引擎结果模板（详情页 Tab 数据源；按购买细项过滤后展示）=====

// Javert 违规候选池（详情生成时按购买的 ruleCode 过滤）。anchor.query 命中 source.notes 文本以支持证据跳原文。
export const javertResultPool: JavertAuditResult[] = [
  {
    rule_id: 'R101', patient_id: '', verdict: 'VIOLATION', confidence: 0.93,
    reasoning: '同一治疗日「一级护理」收费 2 次，费用明细存在重复计费，无对应文书支撑第二次计费。',
    evidence: [{ source: 'fee', locator: '费用明细', text: '一级护理 ×2（同日）' }],
    hits: [{ source: 'fee', name: '一级护理', matched_fee_name: '一级护理', anchor: { tab: 'fees', query: '一级护理' } }],
    gate_tag: null,
  },
  {
    rule_id: 'R305', patient_id: '', verdict: 'VIOLATION', confidence: 0.88,
    reasoning: '收费项「彩色多普勒超声常规检查」实际文书仅描述黑白超声，存在低码高套串换。',
    evidence: [{ source: 'note', locator: '检查记录', text: '行腹部黑白超声检查' }],
    hits: [{ source: 'fee', name: '彩色多普勒超声', matched_fee_name: '彩色多普勒超声常规检查', anchor: { tab: 'fees', query: '彩色多普勒超声' } }],
    gate_tag: null,
  },
  {
    rule_id: 'R508', patient_id: '', verdict: 'INCONCLUSIVE', confidence: 0.61,
    reasoning: '收费含「特级护理」但文书未见特级护理医嘱与记录，疑似虚构服务，待线下核查。',
    evidence: [{ source: 'fee', locator: '费用明细', text: '特级护理' }],
    hits: [{ source: 'fee', name: '特级护理', matched_fee_name: '特级护理', anchor: { tab: 'fees', query: '特级护理' } }],
    gate_tag: '缺文书',
  },
  {
    rule_id: 'R701', patient_id: '', verdict: 'VIOLATION', confidence: 0.9,
    reasoning: '「注射用头孢曲松钠」医保限定二线用药，病程未见一线治疗失败记录，超限定支付范围。',
    evidence: [{ source: 'note', locator: '病程记录', text: '入院即予注射用头孢曲松钠抗感染' }],
    hits: [{ source: 'drug', name: '注射用头孢曲松钠', restriction: '限二线用药', anchor: { tab: 'notes', query: '头孢曲松' } }],
    gate_tag: null,
  },
  {
    rule_id: 'R208', patient_id: '', verdict: 'INCONCLUSIVE', confidence: 0.58,
    reasoning: '入院当日开「头颅 MRI 平扫+增强」，文书未见明确神经系统阳性体征，疑过度检查。',
    evidence: [{ source: 'note', locator: '入院记录', text: '神经系统查体未见明显异常' }],
    hits: [{ source: 'exam', name: '头颅MRI', anchor: { tab: 'labs', query: '头颅MRI' } }],
    gate_tag: null,
  },
  {
    rule_id: 'R811', patient_id: '', verdict: 'VIOLATION', confidence: 0.85,
    reasoning: '「注射用泮托拉唑钠」单日剂量 80mg×2，超说明书推荐最大剂量，无应激性溃疡高危记录。',
    evidence: [{ source: 'note', locator: '医嘱', text: '泮托拉唑钠 80mg bid' }],
    hits: [{ source: 'drug', name: '注射用泮托拉唑钠', anchor: { tab: 'notes', query: '泮托拉唑' } }],
    gate_tag: null,
  },
];

export const reconfirmTemplate: ReconfirmNativeResult = {
  patient_id: '',
  status: 'ok',
  review: {
    main_diagnosis: {
      code: 'I21.900', name: '急性心肌梗死',
      decision: 'ACCEPT',
      external_input: { code: 'I21.900', name: '急性心肌梗死' },
      note_based_reasoning: '入院记录、心电图（ST 段抬高）、肌钙蛋白升高均支持急性心肌梗死作为主要诊断。',
      evidence_chain: [
        { source: '入院记录', text: '胸痛 3 小时，心电图示 II/III/aVF 导联 ST 段抬高' },
        { source: '检验', text: '肌钙蛋白 I 4.8 ng/mL（↑）' },
      ],
    },
    surgeries: [
      {
        code: '00.6600x002', name: '经皮冠状动脉介入治疗',
        decision: 'ACCEPT',
        external_input: { code: '00.6600x002', name: '经皮冠状动脉介入治疗' },
        note_based_reasoning: '手术记录详述冠脉造影 + 支架植入过程，编码成立。',
        evidence_chain: [{ source: '手术记录', text: '于 LAD 近段植入药物洗脱支架 1 枚' }],
      },
      {
        code: '88.5700', name: '冠状动脉造影',
        decision: 'REJECT',
        external_input: { code: '88.5700', name: '冠状动脉造影' },
        note_based_reasoning: '冠脉造影为 PCI 手术组成步骤，已包含在介入治疗编码内，单独编码构成手术拆分高套，建议删除。',
        evidence_chain: [{ source: '手术记录', text: '造影后即行支架植入，同台完成' }],
        decision_reason: '与主手术合并，避免重复编码',
      },
    ],
  },
  warnings: [],
};

// 原文（抽屉）——note 文本包含上面 hits 的 query 词，保证证据跳原文能高亮。
export const sourceTemplate: RawPatientData = {
  patient_id: '',
  main_diagnosis: '急性心肌梗死',
  n_notes: 4, n_fees: 5, n_labs: 2, n_exams: 1,
  notes: [
    { section: '入院记录', subsection: '现病史', bucket: '入院', bucket_order: 1, ts: '2026-03-01', source: 'note',
      content: '患者因「胸痛 3 小时」入院。神经系统查体未见明显异常。入院即予注射用头孢曲松钠抗感染、泮托拉唑钠 80mg bid 护胃。' },
    { section: '病程记录', subsection: '首次病程', bucket: '病程', bucket_order: 2, ts: '2026-03-01', source: 'note',
      content: '心电图示下壁 ST 段抬高，肌钙蛋白升高，考虑急性心肌梗死。拟行急诊 PCI。' },
    { section: '手术记录', subsection: '手术经过', bucket: '手术', bucket_order: 3, ts: '2026-03-01', source: 'note',
      content: '行冠状动脉造影，于 LAD 近段植入药物洗脱支架 1 枚，造影后即行支架植入同台完成。' },
    { section: '检查记录', subsection: '影像', bucket: '检查', bucket_order: 4, ts: '2026-03-02', source: 'note',
      content: '行腹部黑白超声检查，肝胆胰脾未见明显异常。头颅MRI平扫+增强未见急性梗死灶。' },
  ],
  fees: [
    { medins_list_name: '一级护理', cnt: '2', pric: '15.00', det_item_fee_sumamt: '30.00', medins_chrgitm_type: '护理费', fee_date: '2026-03-01' },
    { medins_list_name: '特级护理', cnt: '1', pric: '80.00', det_item_fee_sumamt: '80.00', medins_chrgitm_type: '护理费', fee_date: '2026-03-01' },
    { medins_list_name: '彩色多普勒超声常规检查', cnt: '1', pric: '120.00', det_item_fee_sumamt: '120.00', medins_chrgitm_type: '检查费', fee_date: '2026-03-02' },
    { medins_list_name: '注射用头孢曲松钠', cnt: '6', pric: '32.00', det_item_fee_sumamt: '192.00', medins_chrgitm_type: '西药费', fee_date: '2026-03-01' },
    { medins_list_name: '药物洗脱支架', cnt: '1', pric: '8500.00', det_item_fee_sumamt: '8500.00', medins_chrgitm_type: '耗材费', fee_date: '2026-03-01' },
  ],
  labs: [
    { date: '2026-03-01', item: '肌钙蛋白 I', inspection: '化学发光', result: '4.8', unit: 'ng/mL', ref: '0-0.04', flag: 'H', department: '检验科' },
    { date: '2026-03-01', item: '肌酸激酶同工酶', inspection: '酶法', result: '56', unit: 'U/L', ref: '0-25', flag: 'H', department: '检验科' },
  ],
  exams: [
    { date: '2026-03-02', check_type: 'MRI', item: '头颅MRI平扫+增强', conclusion: '未见急性梗死灶', describe: '脑实质未见异常信号', department: '影像科' },
  ],
};

export function overviewTemplate(c: CaseResult): PatientOverview {
  return {
    patient_id: c.id,
    admit_date: '2026-03-01', discharge_date: '2026-03-10', los_days: 9,
    notes_total: 4, fees_count: 5, fees_sum: c.totalFee,
    gender: c.gender, age: String(c.age), anesthesia: '局部麻醉', asa: 'II',
    pathology: '', actual_surgery: '',
    top_depts: [[c.dept, 1]], top_drs: [['主治医师', 1]], top_stages: [['入院', 1], ['病程', 1]],
    primary_dx: c.mainDiagnosis, primary_source: '病案首页',
    other_dx: ['高血压 2 级', '2 型糖尿病'], post_dx: [],
    surgeries: [
      { name: '经皮冠状动脉介入治疗', code: '00.6600x002', hi_name: '经皮冠脉介入', hi_code: '00.6600', date: '2026-03-01', main: 1, level: '三级', anesthesia: '局麻', oper_dr: '主治医师', anst_dr: '麻醉师', part: '心脏' },
    ],
    fee_items: [
      { name: '药物洗脱支架', spec: '-', cnt: 1, price_range: '8500.00', sum: 8500, pct: 29.8 },
      { name: '注射用头孢曲松钠', spec: '1g', cnt: 6, price_range: '32.00', sum: 192, pct: 0.7 },
    ],
    drugs: [
      { name: '注射用头孢曲松钠', spec: '1g', cnt: 6, sum: 192 },
      { name: '注射用泮托拉唑钠', spec: '40mg', cnt: 4, sum: 160 },
    ],
    fee_categories: [
      { label: '耗材费', cnt: 3, sum: 8800, pct: 30.9, bar_pct: 100, items: [{ name: '药物洗脱支架', code_nat: 'C0001', code_local: '', cnt: 1, sum: 8500, refund_count: 0 }], items_total: 3, items_truncated: false },
      { label: '西药费', cnt: 12, sum: 3200, pct: 11.2, bar_pct: 36, items: [{ name: '注射用头孢曲松钠', code_nat: 'XJ01', code_local: '', cnt: 6, sum: 192, refund_count: 0 }], items_total: 12, items_truncated: false },
    ],
    stored_spokes: [],
  };
}
