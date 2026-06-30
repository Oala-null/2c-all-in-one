"""探查患者花名册（US-001）：从引擎本地 CSV 统计「可跑患者全集」+ 病案首页 GT 覆盖。

数据源复用 Javert / zadig_agent 读取的**同一批本地 CSV**（不查 142 DB；数据中台统一表结构后只换实现）：

| 用途 | 文件 | 患者列 | 备注 |
|------|------|--------|------|
| 文书 roster（短码主键） | case_notes.csv | `住院号`           | canonical 短码，如 J66252 |
| 费用                    | shi_fee.csv    | `bah`（去 `H...-` 前缀） | has_fee |
| 主诊断 GT               | shi_zd.csv     | `ba_id` + `maindiag_flag=1` | current_filing.main_diagnosis（覆盖 100%） |
| 主手术 GT               | shi_ss.csv     | `ba_id` + `main_oprn_flag=1` | current_filing.surgeries（非全有：内科/保守患者无手术） |

短码规范：`住院号` 原样；`bah`/`ba_id` 形如 `H31010600042-J66252`（含尾随空格），去 `^[^-]*-` 前缀 = 短码。
zadig_agent 运行时即用此短码 `str.contains(patient_id)` 匹配 bah，故「暴露即可跑」。

路径解析（按优先级）：每文件可用专属 env 覆盖，否则 `BFF_ROSTER_DATA_ROOT`（默认 /Users/shane/26er）拼默认相对路径。
  BFF_ROSTER_NOTES_CSV / BFF_ROSTER_FEE_CSV / BFF_ROSTER_ZD_CSV / BFF_ROSTER_SS_CSV

用法：
  python bff/scripts/probe_patient_roster.py                  # 打印统计 + 写 out/patient_roster.csv + out/roster_summary.md
  BFF_ROSTER_DATA_ROOT=/path/to/26er python bff/scripts/probe_patient_roster.py
  python bff/scripts/probe_patient_roster.py --limit 20       # 额外打印前 20 行 roster
  python bff/scripts/probe_patient_roster.py --no-write       # 只打印不落盘

退出码：数据健全返回 0；缺文件 / demo 患者缺失 / 主诊断覆盖 < 100% 返回非 0（CI 可断言）。
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

# CSV 字段里诊断/手术名可能含逗号且行很大，放开字段上限避免 _csv.Error
csv.field_size_limit(10 * 1024 * 1024)

DATA_ROOT = Path(os.environ.get("BFF_ROSTER_DATA_ROOT", "/Users/shane/26er"))

_DEFAULTS = {
    "notes": "zadig_agent/data/case_notes/case_notes.csv",
    "fee": "zadig_agent/data/patients/shi_fee.csv",
    "zd": "Zadig/data/ground_truth/shi_zd.csv",
    "ss": "Zadig/data/ground_truth/shi_ss.csv",
}
_ENV = {
    "notes": "BFF_ROSTER_NOTES_CSV",
    "fee": "BFF_ROSTER_FEE_CSV",
    "zd": "BFF_ROSTER_ZD_CSV",
    "ss": "BFF_ROSTER_SS_CSV",
}

# 演示锚点患者：必须在 roster 内，否则视为数据源选错
SANITY_PATIENTS = ["J66252", "K03341", "J18906"]

_PREFIX = re.compile(r"^[^-]*-")


def short(raw: str | None) -> str:
    """`H31010600042-J66252 ` → `J66252`；已是短码则原样返回。"""
    return _PREFIX.sub("", (raw or "").strip())


def resolve(key: str) -> Path:
    override = os.environ.get(_ENV[key])
    return Path(override) if override else DATA_ROOT / _DEFAULTS[key]


def load_ids(path: Path, id_col: str, flag_col: str | None = None, flag_val: str = "1") -> tuple[set[str], set[str]]:
    """返回 (该表全部短码, flag 命中的短码)。"""
    all_ids: set[str] = set()
    flag_ids: set[str] = set()
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols = reader.fieldnames or []
        if id_col not in cols:
            raise SystemExit(f"❌ 列 `{id_col}` 不在 {path}（实际前几列: {cols[:6]}）")
        if flag_col and flag_col not in cols:
            raise SystemExit(f"❌ 列 `{flag_col}` 不在 {path}（实际前几列: {cols[:6]}）")
        for row in reader:
            sid = short(row.get(id_col))
            if not sid:
                continue
            all_ids.add(sid)
            if flag_col and (row.get(flag_col, "") or "").strip() == flag_val:
                flag_ids.add(sid)
    return all_ids, flag_ids


def pct(n: int, d: int) -> str:
    return f"{(n / d * 100):.1f}%" if d else "—"


def main() -> int:
    ap = argparse.ArgumentParser(description="探查患者花名册 + 病案首页 GT 覆盖")
    ap.add_argument("--limit", type=int, default=0, help="额外打印前 N 行 roster 到 stdout")
    ap.add_argument("--no-write", action="store_true", help="只打印不落盘")
    ap.add_argument("--out-dir", default=str(Path(__file__).parent / "out"), help="产物输出目录")
    args = ap.parse_args()

    paths = {k: resolve(k) for k in _DEFAULTS}
    print("📄 数据源（复用引擎本地 CSV）:")
    missing = []
    for k, p in paths.items():
        ok = p.exists()
        print(f"   {k:6s} {'✅' if ok else '❌缺失'}  {p}")
        if not ok:
            missing.append(p)
    if missing:
        print(f"\n❌ 缺 {len(missing)} 个文件。用 BFF_ROSTER_DATA_ROOT 或各 *_CSV env 指定正确路径。")
        return 2
    print()

    notes, _ = load_ids(paths["notes"], "住院号")
    fee, _ = load_ids(paths["fee"], "bah")
    zd_all, zd_main = load_ids(paths["zd"], "ba_id", "maindiag_flag", "1")
    ss_all, ss_main = load_ids(paths["ss"], "ba_id", "main_oprn_flag", "1")

    # master = 两引擎最低门槛（都需要文书 + 费用）
    master = notes & fee
    # 能力维度（数据层面，不含引擎在线判断）
    runnable_javert = master                       # Javert 需 fee + notes
    runnable_reconfirm = master & zd_main          # reconfirm 还需主诊断拼 current_filing；主手术可空
    no_surgery = master - ss_main                  # 无主手术 = 内科/保守，surgeries:[] 合法

    lines: list[str] = []

    def emit(s: str = "") -> None:
        print(s)
        lines.append(s)

    emit("=" * 64)
    emit("患者花名册 / 病案首页 GT 覆盖")
    emit("=" * 64)
    emit(f"文书 roster（case_notes 住院号）   : {len(notes)}")
    emit(f"费用 fee（shi_fee bah→短码）        : {len(fee)}")
    emit(f"诊断表患者                          : {len(zd_all)}   有主诊断 maindiag=1: {len(zd_main)}")
    emit(f"手术表患者                          : {len(ss_all)}   有主手术 main_oprn=1: {len(ss_main)}")
    emit("-" * 64)
    emit(f"★ master 可跑全集（文书∩费用）      : {len(master)}")
    emit(f"  ├ 可跑 Javert（=master）           : {len(runnable_javert)}")
    emit(f"  ├ 可跑 reconfirm（master∩主诊断）  : {len(runnable_reconfirm)}  ({pct(len(runnable_reconfirm), len(master))})")
    emit(f"  ├ 有主诊断                          : {len(master & zd_main)}  ({pct(len(master & zd_main), len(master))})")
    emit(f"  ├ 有主手术                          : {len(master & ss_main)}  ({pct(len(master & ss_main), len(master))})")
    emit(f"  └ 无主手术（内科/保守，合法空手术） : {len(no_surgery)}  ({pct(len(no_surgery), len(master))})")
    emit("-" * 64)
    emit(f"有费用无文书（跑不了，缺 notes）     : {len(fee - notes)}")
    emit(f"有文书无费用（跑不了，缺 fee）       : {len(notes - fee)}")
    emit("")

    # demo 锚点校验
    emit("演示锚点患者校验:")
    sanity_ok = True
    for p in SANITY_PATIENTS:
        in_master = p in master
        emit(f"  [{p}] master={in_master} 主诊断={p in zd_main} 主手术={p in ss_main}")
        if not in_master:
            sanity_ok = False
    emit("")

    # 落盘 roster + summary
    if not args.no_write:
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        roster_csv = out_dir / "patient_roster.csv"
        summary_md = out_dir / "roster_summary.md"
        no_surgery_txt = out_dir / "no_surgery_patients.txt"

        # roster = 全集（任一来源出现即列出），逐患者打能力标记
        universe = sorted(notes | fee | zd_main | ss_main)
        with open(roster_csv, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow([
                "patient_id", "has_notes", "has_fee", "has_main_diagnosis",
                "has_main_surgery", "runnable_javert", "runnable_reconfirm",
            ])
            for pid in universe:
                hn, hf = pid in notes, pid in fee
                hd, hs = pid in zd_main, pid in ss_main
                w.writerow([
                    pid, int(hn), int(hf), int(hd), int(hs),
                    int(hn and hf), int(hn and hf and hd),
                ])

        with open(no_surgery_txt, "w", encoding="utf-8") as f:
            f.write("\n".join(sorted(no_surgery)) + ("\n" if no_surgery else ""))

        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(summary_md, "w", encoding="utf-8") as f:
            f.write(f"# 患者花名册探查报告\n\n_生成于 {stamp}_\n\n")
            f.write("数据源（引擎本地 CSV）:\n\n")
            for k, p in paths.items():
                f.write(f"- `{k}`: `{p}`\n")
            f.write("\n```\n" + "\n".join(lines) + "\n```\n\n")
            f.write(f"- 全集 roster 行数: **{len(universe)}** → `patient_roster.csv`\n")
            f.write(f"- 无主手术名单: **{len(no_surgery)}** → `no_surgery_patients.txt`\n")

        emit(f"📦 已写出:")
        emit(f"   {roster_csv}   （{len(universe)} 行）")
        emit(f"   {no_surgery_txt}  （{len(no_surgery)} 个无手术患者）")
        emit(f"   {summary_md}")
        emit("")

    if args.limit > 0:
        emit(f"roster 前 {args.limit} 行预览:")
        for pid in sorted(master)[: args.limit]:
            emit(f"  {pid}  fee={int(pid in fee)} 主诊断={int(pid in zd_main)} 主手术={int(pid in ss_main)}")

    # 退出码：数据健全断言
    if not sanity_ok:
        print("\n❌ 演示锚点患者不在 master，疑似数据源选错。", file=sys.stderr)
        return 3
    diag_cov = len(master & zd_main) / len(master) if master else 0
    if diag_cov < 1.0:
        print(f"\n⚠️ 主诊断覆盖 {pct(len(master & zd_main), len(master))} < 100%，reconfirm 部分患者拼不出 current_filing。", file=sys.stderr)
        return 4
    print("✅ 数据健全：master 全集主诊断 100% 覆盖；主手术非全有（合法）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
