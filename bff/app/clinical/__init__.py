"""临床原始数据访问层（本地 CSV/XLS）。

把 Javert 的数据读取逻辑端口进 BFF：按病人切出 文书/费用/检验/检查/首页，
供 病案概览(overview) / 命中项目(hits) / 原文对照(source) 三块复用。

设计：
- `mapping`  —— 可换源的字段映射适配层（源文件名、病人键、列别名）。换数据中台只改这层。
- `loader`   —— 文书/费用 CsvLoader（US-001）；检验/检查/首页 loader 后续故事补。

不读 142、不依赖 Javert 进程；数据目录由 `BFF_CLINICAL_DATA_DIR` 配置。
"""
