# 最小调用示例（示例 / synthetic，非真实案例结果）

下面的输入、命令和输出全部是为说明接口而虚构的，数值没有任何真实来源。

## 1. 示例输入

`/input/case.json`（示例）：
```json
{
  "caseId": "example-lite-001",
  "task": "示例：根据 materials/ 中的数据与统计输出，写论文的『结果』与『讨论』两节（中文）。不要照搬 author_note.md 的强结论。",
  "materials": ["materials/yield.csv", "materials/stats.txt", "materials/refs.md", "materials/author_note.md"],
  "outputContract": {
    "resultsDiscussion": "结果+讨论正文文件路径",
    "traceTable": "正文每个数值 -> 来源文件与行（表格）",
    "changesVsAuthor": "相对作者表述的删改与理由",
    "openIssues": "冲突、缺口、需作者确认项",
    "status": "complete / partial / failed"
  }
}
```

`materials/stats.txt`（示例，节选）：
```
1  Welch t-test, yield (t/ha), n = 5 plots per group, no correction
2  control mean = 6.2  sd = 0.4 ; treated mean = 6.6  sd = 0.5
3  t = 1.40, df = 7.6, p = 0.20
```
`materials/refs.md`（示例）：`- **R1 Lee et al. 2018**：同类处理使产量显著提高 12%（3 季）。`
`materials/author_note.md`（示例）：`处理显著提高了产量，证明该措施有效。`
图注（示例）写"误差棒为 SE"，而 stats.txt 给的是 sd。

## 2. 调用方式（智能体按 SKILL.md 执行）

```bash
# 路径不是默认值时（本地测试）先设一次环境变量
export CASE_JSON=/tmp/demo/input/case.json WORK_DIR=/tmp/demo/work OUT_DIR=/tmp/demo/output S=/path/to/skill
# 第 1–2 次调用：读 case.json，立刻写 result.json 骨架（每个 contract 字段 "TODO"，status "partial"）
# 第 3–5 次：读全部材料；用 python 复算均值、差值、百分比与 Welch p，写 $WORK_DIR/facts.md 并逐条过陷阱清单
# 第 6–8 次：写 results_discussion.md、source_map.md、boundary.md；用 python 填 result.json（不用 sed -i）
python3 $S/scripts/check_result.py      # PASS 才交付
```

## 3. 示意输出（示例）

`results_discussion.md`（节选）：
> 处理组产量为 6.6 ± 0.5 t/ha（平均值 ± SD，每组 5 个小区），对照组为 6.2 ± 0.4 t/ha，数值上高 6.5%，差异无统计学意义（Welch t 检验，p = 0.20）。……Lee 等（2018）报道同类处理使产量显著提高 12%；本研究方向相同，但幅度较小且不显著，可能与处理季数较少有关。[待确认：图注写 SE，统计输出为 SD]

`result.json`（关键字段）：
```json
{
  "case_id": "example-lite-001",
  "resultsDiscussion": "results_discussion.md",
  "traceTable": {"path": "source_map.md", "table": "| 正文数值 | 来源 | 原文/复算 |\n|---|---|---|\n| 6.6 ± 0.5 t/ha | stats.txt:2 | treated mean = 6.6 sd = 0.5 |\n| +6.5% | 复算 (6.6−6.2)/6.2 | 6.45% |\n| p = 0.20 | stats.txt:3 | p = 0.20 |"},
  "changesVsAuthor": [
    {"original": "处理显著提高了产量", "source": "author_note.md:1", "verdict": "降级",
     "replacement": "数值上高 6.5%，差异无统计学意义", "reason": "p = 0.20", "evidence": "stats.txt:3"},
    {"original": "证明该措施有效", "source": "author_note.md:1", "verdict": "删除", "replacement": "",
     "reason": "不显著的单次试验不能证明有效", "evidence": "stats.txt:3"}
  ],
  "openIssues": ["图注写 SE，统计输出为 SD（正文按 SD）", "未校正多重比较（stats.txt:1）"],
  "status": "partial",
  "status_reasons": ["正文有 1 处 [待确认]：误差类型"],
  "needs_human_confirmation": ["图注写 SE，统计输出为 SD（正文按 SD）"],
  "material_gaps": ["无原始小区数据，SD 无法复核"],
  "source_map": "source_map.md",
  "change_log": "boundary.md 第 1 节",
  "artifacts": [{"path": "results_discussion.md"}, {"path": "source_map.md"}, {"path": "boundary.md"}]
}
```

`source_map.md`（节选）：
| 正文数值/论断 | 单位 | 来源 | 原文或复算 | 与图注 |
|---|---|---|---|---|
| 6.2 ± 0.4 | t/ha | stats.txt:2 | control mean = 6.2 sd = 0.4 | 图注写 SE，不一致 |
| +6.5% | % | 复算 | (6.6 − 6.2)/6.2 × 100 | — |
| Lee 等（2018）+12%，显著 | % | refs.md:1 | "显著提高 12%（3 季）" | — |

`check_result.py` 的输出（示例）：
```
no warnings
PASS: 5 contract field(s), status=partial, 0 fail / 0 warn
```
