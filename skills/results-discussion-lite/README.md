# results-discussion-lite：使用与方法说明

## 用途
把已有的数据表、统计输出、图注或图片、文献笔记写成可投稿的"结果"与"讨论"章节，并交付三样东西：可编辑正文、逐数值的来源映射、版本与边界说明（相对作者稿的删改、待确认、材料缺口）。本版是"说明为主 + 一个标准库自检脚本"的精简版，在任何容器里都不会因为环境原因失败：不需要安装，不依赖 pandoc/LibreOffice/TeX，没有长时间运行的步骤。

快速模型直接写这类章节时常见的问题：误差含义写错（SE/SD 混用）、照抄图注上的"显著"、把不显著写成"提高"、把细胞或同一单位的多个部位当独立样本、只拿一个分层去对照文献、把实际检验的 A×B 交互当成另一组因子的交互、转述没有全文的文献、照搬作者草稿的强结论、正文里留下内部编号或空位、result.json 字段错位或留 TODO、在还有待确认项时报 complete。SKILL.md 把这些写成 20 条可逐条核对的陷阱清单。

## 什么时候用 / 不用
- 用：材料里有数据（csv/xlsx/表格）、统计输出（p、CI、t/F、r）、图注或图片、文献笔记，要写或改"结果""讨论""结果与讨论"。
- 不用：引言、方法、摘要；纯语言润色；需要补做新实验或新分析才能得出的结论（可以复算材料里的数据，并标"复算"）。

## 文件
| 路径 | 作用 |
|---|---|
| `SKILL.md` | 智能体执行说明：路径、8 步计划（目标 ≤ 25 次调用）、陷阱清单、写作规则、交付物、result.json 规则与 status 语义、自检清单 |
| `scripts/check_result.py` | 标准库自检脚本（见"自检方法"） |
| `examples/README.md` | 最小调用示例：虚构输入、调用步骤、示意输出（均标明为示例） |
| `benchmark/EVALUATION.md` | 内部合成案例上的对照记录：无 Skill 漏掉什么、本版规则如何覆盖、调用次数、仍做不到的事 |
| `README.md` | 本说明 |

## 调用方式
- 默认路径：输入 `/input/case.json` 与 `/input/materials/`，工作目录 `/app/work`，交付目录 `/app/output`，Skill 安装在 `/skills/weekly-skill`。
- 路径不同（例如本地测试）时，先执行一次：
  `export CASE_JSON=<case.json> WORK_DIR=<工作目录> OUT_DIR=<输出目录> S=<Skill 目录>`
- 智能体加载 SKILL.md 后按步骤执行；最后运行 `python3 $S/scripts/check_result.py`（也可用 `--case` / `--out` 指定路径）。
- 完整示例见 `examples/README.md`。

## 输入与输出
- 输入：case.json（任务、受众、output contract；case_id 键可为 case_id/caseId/id；contract 键可为 output_contract/outputContract/deliverables/中文键，字段可为 snake_case、camelCase、中文或嵌套 properties/required、`[{field, desc}]`）和材料文件（csv、txt、md、json；docx/pdf/图片由智能体自行读取）。
- 输出（`/app/output`）：
  - `results_discussion.md`：可编辑正文（主产物）；任务要求时转换为 docx/PDF；
  - `source_map.md`：正文数值/引文/论断 → 文件:行、表的行列或复算方法，附原文短引和与图注是否一致；
  - `boundary.md`：相对作者稿的删改表（原句、出处、判定、改写、理由、证据）、待确认、缺口、冲突、复算说明；
  - `result.json`：case_id、全部 contract 字段、status（一个词）、status_reasons、needs_human_confirmation、material_gaps、source_map、change_log、artifacts、run_notes。

## 方法
1. 读完 case.json 后的下一次调用就写出 result.json 骨架（status = partial），中途被打断也有诚实结果。
2. 先建数字底账 `facts.md`：每个要写的数值记录来源和原文短引；均值、差值、百分比、Welch p 用 Python 标准库复算（SKILL.md 附 p 值代码），复算值标"复算"。
3. 动笔前逐条过 20 条陷阱清单（数据与图表、统计与设计、措辞、文献与作者稿），结论和证据写进 facts.md。
4. 正文分节写：结果只写观察，讨论负责解释、文献对照（方向、幅度、显著性、方法差异）、推测性机制和具体局限。
5. result.json 字段按含义映射：路径型字段填路径，表格型字段内嵌表格；status 只写一个词，判定规则写在 SKILL.md。
6. 最后运行检查脚本并通读正文。

## 依赖与支持的格式
- 必需：Python 3.8+ 标准库。
- 可选：pandoc、LibreOffice（只在任务要求 docx/PDF 时使用，命令前加 `timeout 120`）。缺失或超时时不重试，保留 md 并在 run_notes 说明。
- 材料格式：csv/tsv/txt/md/json 由 Python 读取；xlsx/docx/pdf/png 由智能体用可用手段读取，读不出时如实记入 material_gaps。
- 正文语言：中文或英文；体裁：分节的结果与讨论，或合并的"结果与讨论"。

## 限制
- 没有逐数自动核对，数字准确性依赖复算和最后通读（完整版提供机器核对）。
- 读图依赖模型能否看图；纯文本模型只能使用数据表并在正文说明。
- 检查脚本只检查结构、残留和状态一致性，不判断科学内容。

## 失败处理
| 情况 | 处理 |
|---|---|
| 材料缺失或读不出 | 写入 material_gaps，不据此写数字 |
| 材料互相矛盾 | 正文写与原始数据一致的版本，冲突写入 boundary.md 和 needs_human_confirmation，status = partial |
| 作者要求的数值或结论数据不支持 | 删改表里判定降级/删除/缺数据/拒绝，正文按数据写 |
| 渲染失败 | 保留 md，run_notes 写明原因 |
| 时间或调用不够 | 交付当前正文，status = partial，status_reasons 写明缺什么 |
| 没有产出正文 | status = failed |

## 自检方法
`python3 $S/scripts/check_result.py` 检查：case_id；每个 contract 字段存在、非空、无 TODO；status 只有一个词（接受 contract 自己列的状态词及 complete/completed/success 等别名）且有原因；artifacts 文件存在；路径型/表格型字段的填法；正文无模板残留、无材料中的内部标签（如文献笔记的 P1/L2）、无 facts 行号、无未列入待确认的 TODO/TBC/待补充、无可疑空位；正文有 `[待确认]` 时不能报 complete。输出 PASS 才交付；WARN 逐条看一遍。然后按 SKILL.md 末尾的清单通读正文。

## 版本与维护
- 1.2（2026-11）：补充最小调用示例 `examples/README.md`、评估记录 `benchmark/EVALUATION.md` 和完整的使用与方法说明；运行流程不变。
- 1.1（2026-11）：status 只写一个词（优先用 contract 列出的状态词），原因放 status_reasons；检查脚本默认读 CASE_JSON/OUT_DIR，SKILL 给出 export 一行；检查脚本能抓材料里的内部标签（P1–P4 之类）、facts 行号、未列入待确认的 TODO/TBC/待补充；路径型字段填路径、表格型字段内嵌表格；禁止 `sed -i`，改文件用 python；新增"数据表看似对应图但未声明"与"书面模板对口头意见"两条规则；作者要求的数值与数据不符时"降级并改写"；骨架 result.json 最迟第 3 次调用写出。
- 1.0（2026-11）：由完整版 1.3 的检查规则和内部测试中发现的失败模式提炼而成。
- 维护：新发现的失败模式加到 SKILL.md 陷阱清单（保持通用、不写具体案例内容）；检查脚本保持标准库、≤ 150 行；修改后用 `python3 -m py_compile scripts/check_result.py` 和一份已知输出回归。
