# academic-skills

一套面向科研工作者的 Claude 学术技能（Agent Skills）合集：论文绘图、学术汇报 PPT、论文润色、Word 文档规范等，覆盖从数据到投稿、上台汇报再到成文交付的日常环节。目标领域以材料/化学为主（Nature、Science、JACS、Angew、Advanced Materials 等顶刊标准），多数规范对其他实验学科同样适用。

共同方法论：**把质量做成机制，而不是叮嘱**——绘图有五类几何体检 + strict 门拦截（示意图先实测文字再配框、箭头自动避障，文字溢出/箭头压字从构造上杜绝），PPT 有组件库与流式布局引擎（模型不手拍坐标），大图有锚点合成引擎，论文流水线有引用真实性核验门，润色与幻灯都有去 AI 味清单（论文查词汇、幻灯查结构：三项对称癖/导语对仗/每页同构由节拍审计拦下）；每个 skill 都交付可复现脚本/报告，返修只改声明重跑。

## Skill 列表

| Skill | 状态 | 说明 |
|---|---|---|
| [paper-figures](skills/paper-figures/) | ✅ 可用 | 顶刊标准论文绘图：Python/matplotlib 矢量出图，按期刊栏宽定尺寸，内置 XRD/XPS/Raman/电化学/吸附等温线等图型规范与色盲安全配色；方法示意图同样用 matplotlib（真实感合成 panel + 论文/汇报双风格）；流程图/技术路线图写声明式 JSON 规格，引擎按“泳道 × 列”网格排版并正交布线；导出前几何体检输出结构化诊断（code/证据/修法，含缺字与字体回退），按修复顺序修、两轮不降即停；示意图与流程图可另出可编辑 PPTX（框、文字、连线都是原生对象）；照参考图重画有坐标网格、描图底图与三联对比工具；实验装置/仪器结构示意图衔接本仓库的 [anatomy](skills/anatomy/) skill 画等轴测实体图，anatomy_export.py 注入加粗加深的幻灯配置后导出白底 PNG（附 CR2032 扣式电池夹具模板）。交付可复现脚本 + PDF + PNG |
| [paper-slides](skills/paper-slides/) | ✅ 可用 | 标准美观的学术汇报 PPT：pptxgenjs + slidekit.js 组件库，模型只组装组件不手拍坐标；中西文混排自动分字体，封面/目录/三线表/页码等中文学术惯例内建(章节不单独出过渡页)，5 套配色主题（含北大红 `pku` 主题：答辩版式——通栏红带封面、章节号页眉、红带结束页）、中英双语；页标题即章节名、结论写进正文首句（关键数据标红加粗）、真上下标、每页有图（缺图报警，文献图须注来源）、全文不用卡片、正文 16–17.5 pt；fetchimg 按题目拉取 CC 许可真实网络配图（格式嗅探/转码/压缩/署名清洗，且 build 时检查全篇是否有真实素材、0 张即报警），自绘流程图/技术路线图写声明式 JSON 规格、由 paper-figures 的 schemfig 自动排版与正交布线，formula 把 LaTeX 方程渲染进页面（自动降级 LaTeX→mathtext）、算法块排伪代码，chart 出原生可编辑图表（饼图守三条判据否则强制换水平条），wordlint 按四档判定扫 AI 词汇与口号（白名单保护正常术语），完成与计划用 status 标出【已实现】【拟开展】、图注用 evidence 分清实测与示意，标题过长、总结框重复、卡片套分类模板、大数字缺条件、答辩没讲困难与局限都在 build 时报警，填充率低于阈值即报警，aiimg 调 DashScope 出图模型生成概念示意图（目检回炉），组图先单张再 collage 确定性拼版，全部署名由 credits.json 机制自动落页；全片默认注入克制的放映切换效果。产出原生可编辑 pptx + 可复现脚本。示例见 [examples/bse-eds-report/slides](examples/bse-eds-report/slides/) |
| [paper-polish](skills/paper-polish/) | ✅ 可用 | 论文去 AI 味与润色（不是规避检测）。核心是去 AI 味：deai_lint.py 体检 LaTeX/Markdown 稿件——基于 Kobak et al. 2025 PubMed 超额词统计分档的词表、套话、无证据的强断言与无检验的 significant、生成残留与提示注入、引用键核对、节奏雷同，并按领域查专业细节（DFT+ML 期刊：泛函/U 值/k 点/数据划分/误差指标/基线/分布外测试；LLM agent 会议：拟人化、方差与种子、Limitations、模型版本）；只改被点名的句子，缺的细节写成 [请确认] 交给作者；句级审查（借鉴 chinese-pos-expression-audit 的方法）查动词与宾语配不配、全称与否定的范围、only 的位置、This 指代、improve 接“越低越好”的量，按六步给出最小改法并回读；guard.py 逐项对照改写前后的引用、公式、数字、结论力度，以及否定、限定范围和条件词（中英文都认），杜绝改着改着改错事实或把结论推广。辅助功能是编辑视角的语言与逻辑润色：Major/Moderate/Minor 分级意见，每条用中文讲清为什么，时态与 hedging 按证据等级校准，可疑科学表述单列"编辑提问"。附各期刊/会议 AI 使用披露要求与声明草稿；产出修改报告 + 修改后全文（.tex/.docx 原格式回填） |
| [paper-word](skills/paper-word/) | ✅ 可用 | 学术 Word 文档风格规范：python-docx 脚本一键套版——页眉左侧北大校徽 + 右侧文档标题 + 北大红分隔线，页脚"第X页/共X页"页码域，全文各级标题（Title/Subtitle/Heading 1–9，所有级别）统一北大红（样式级 + 段落级双重兜底），正文宋体 + Times New Roman、标题微软雅黑 + Arial；技术文档强制参考文献 + 脚注，写作强调去 AI 味、结论先行、直接简洁；套版前用 zh_audit.py（纯标准库，读 .docx/.md/.txt）体检中文表达：生成残留与无出处引用、套话与黑话、增加……率 / 提高……数量 / 缩短……误差率这类动宾不配、“由于……导致”杂糅、修饰叠加、长定语、满篇列表，并核对引用编号与参考文献表对得上，逐句审查按 references/zh-expression.md 的六步给最小改法。与 docx skill 配合：先生成内容，再体检，最后套版 |
| [anatomy](skills/anatomy/) | ✅ 可用 | 引自 [wheresryan22/anatomy](https://github.com/wheresryan22/anatomy)（MIT，来源与改动见 UPSTREAM.md）。把一个技术概念做成真实可动的实体装置来讲解：等轴测 SVG，几十到上百个小零件，四档明暗、正确遮挡顺序，卡片带图号/标题/操作提示/实时读数，缓动交互；可叠 WebGL 着色器（火焰、尾焰、水面、焦散、灯光），可选 3D 转动模式，可导出 A4 海报/工程图/讲义 PDF。几何审计证明管线不穿模、line 检查保证每条线都有落点。产出 Node 构建脚本 + 独立 HTML/SVG 或 React 组件。paper-figures 的装置示意图路线由它出图 |
| [referee-report](skills/referee-report/) | ✅ 可用 | 写同行评审意见（referee report），沿用 "Comments:" 模板（粗体 Comments: + 一段总评 + 编号意见，无标题、表格与结论栏），A4 纸 1–2 页，默认全英文，输出 .docx：先通读正文、SI 并逐页渲染看图，按八项清单找问题（新颖性对照作者前作、验证是否覆盖真正的主张、正文/图/表/SI 同一个量自己算一遍核对、对照与基线、统计与误差、替代解释、可复现性、写作与格式），先定结论再动笔（投顶刊另问重要性够不够），结论写进总评段末句；8–12 条意见按重要性排序，每条按观察→为什么重要→具体要求三步写，带图号、式号和具体数字，格式类小问题合并放最后；中英文去 AI 味禁用词与写法规则逐句自查；内置 build_comments.py（python-docx，Calibri 10.5 pt、1.5 倍行距、Word 自动编号，`_{}`/`^{}` 转真下标上标，可 `--template` 沿用用户模板格式并清除作者元数据），soffice 渲染核对必须 1–2 页 |
| [results-discussion-lite](skills/results-discussion-lite/) | ✅ 可用 | 把已有数据表、统计输出、图注/图片和文献笔记写成可投稿的「结果」与「讨论」章节（中文或英文，分节或合并）：先建数字底账，均值/差值/百分比/Welch p 都用 Python 标准库复算并标"复算"；动笔前逐条过 20 条陷阱清单（SD/SE 混用、照抄图注"显著"、伪重复、交互项张冠李戴、分层方向相反、文献"方向同幅度小"写成一致、转述无全文文献、作者稿强表述等）；措辞强度与检验结果相符，阴性/反向结果照写，机制标推测；交付正文 + 逐数值 source_map + 相对作者稿的删改与待确认 boundary + result.json，check_result.py（标准库）自检字段、残留内部编号、status 与 `[待确认]` 是否一致 |
| [chat-to-obsidian](skills/chat-to-obsidian/) | ✅ 可用 | 把和 Claude 的对话整理成 Obsidian 知识笔记，用 Filesystem 扩展（桌面版）或原生文件工具（Claude Code）直接写进本地 vault：先列出已有笔记查重、找双链对象、沿用标签，同主题合并更新而不另起一篇；提炼时只留结论、机制、判据、实测和命令，删掉来回追问和走错的路，后文的更正折进正文；格式固定为 frontmatter（tags/created/source）+ 导语（可选核心概念卡）+ 内容型小节 + `## 相关`（带联系说明的双链，并在旧笔记里补回链）+ `## 术语表`（大白话）；check_note.py 检查 frontmatter、一级标题、术语表格式、双链是否存在、对话痕迹词 |

此外,仓库内置 **[paperflow](paperflow/)** —— 基于 LangGraph 的论文生成流水线:大纲之后**文献链与图表链并行**(按主题现场生成 matplotlib 图),引用经 Crossref/Semantic Scholar 真实性核验(自动剔除编造 DOI),再渲染进**标准 LaTeX 模板**(SCI 单栏投稿格式 / 北京大学 pkuthss 学位论文)并用 tectonic 编译 PDF,QA 不过自动修订。LLM 后端默认走**本机 claude CLI 登录态**(不需要 API key),端到端演示见 [examples/paperflow-demo](examples/paperflow-demo/)。

多面板大图(架构图/技术路线图)另有 **[figflow](figflow/)** 分治出图工作流:面板由并行子代理生成自检,箭头/色带/徽标由确定性排版引擎按锚点合成(模型不手拍大图坐标,连接类缺陷从机制上消除),再经对抗性审图回炉;示例见 [examples/figflow-demo](examples/figflow-demo/)。

skill 改得好不好用数字说话:**[evals/paper-figures](evals/paper-figures/)** 固定 5 道出图题(XRD、CV+EIS、吸附等温线、技术路线图、TOC),模型第一次交付后立即冻结,按内容正确、独立体检零 error、人工看过三关打分,结果连同 skill 版本哈希记进 history.jsonl。

## 效果展示

**paper-slides**：一篇 Nature 论文的文献汇报，由 skill 一次生成，共 15 页，下面是其中 4 页（`pku` 主题）。

<table>
  <tr>
    <td width="50%"><img src="examples/autodna-slides/01-cover.png" alt="封面：北大红主题，标题、论文出处、汇报人与日期"></td>
    <td width="50%"><img src="examples/autodna-slides/03-background.png" alt="研究背景页：首句结论、架构对比图、三条要点"></td>
  </tr>
  <tr>
    <td width="50%"><img src="examples/autodna-slides/09-results.png" alt="实验结果页：首句关键数据标红，两组实测图并排"></td>
    <td width="50%"><img src="examples/autodna-slides/13-limitations.png" alt="局限与讨论页：左侧凝胶图，右侧四条局限"></td>
  </tr>
</table>

> 页面中的论文插图引自 Wu M. et al., *Nature* **659**, 1103 (2026)，[doi:10.1038/s41586-026-11228-6](https://doi.org/10.1038/s41586-026-11228-6)，版权归原作者及 Springer Nature 所有，仅用于展示排版效果，不在本仓库 MIT 许可范围内。

## 安装

### Claude Code（推荐）

复制 skill 到个人技能目录（全局可用）：

```bash
git clone https://github.com/qingguang0309/academic-skills.git
cp -r academic-skills/skills/paper-figures academic-skills/skills/paper-slides academic-skills/skills/paper-polish academic-skills/skills/paper-word academic-skills/skills/chat-to-obsidian academic-skills/skills/anatomy academic-skills/skills/referee-report academic-skills/skills/results-discussion-lite ~/.claude/skills/
```

或只装进某个项目：复制到项目的 `.claude/skills/` 下。

运行时依赖：paper-figures 需要 Python + matplotlib（导出可编辑 PPTX 另需 python-pptx）；paper-slides 需要 Node.js（生成时 `npm install pptxgenjs`），视觉检查用 LibreOffice + poppler（`soffice`/`pdftoppm`，可选）；paper-word 套版和 referee-report 需要 Python + python-docx（paper-word 的 zh_audit.py 只用标准库）（referee-report 的页数核对另用 LibreOffice + poppler）；anatomy 需要 Node.js 20.10+（kit 只用内置模块，无需 npm install）与 Chrome/Chromium（截图与检查），paper-figures 的装置示意图路线依赖它；paper-polish、results-discussion-lite 和 chat-to-obsidian 的脚本只用 Python 标准库（chat-to-obsidian 在桌面版对话里需开启 Filesystem 扩展并授权 vault 目录）。

也可以作为插件市场安装：

```
/plugin marketplace add qingguang0309/academic-skills
/plugin install academic-skills@academic-skills
```

### Claude.ai / Claude 桌面版

在 Settings → Capabilities 中上传 skill 文件夹（或打包的 `.skill` 文件）。

## 本地工作台（web/）

仓库自带一个 Claude 风格的本地工作台：概览统计、示例任务一键运行（实时日志与进度）、产物资源库（点击预览 PNG/PDF/PPTX）、技能管理（安装/更新到 `~/.claude/skills`、在线阅读技能文档）。

```bash
cd web && npm install && npm run dev   # → http://localhost:3620
```

详见 [web/README.md](web/README.md)。

## 设计理念

- **数据图一律 Python + matplotlib，矢量输出**——物理尺寸精确、字体可嵌入、完全可复现，这是发表级图片与"屏幕好看"图表的分水岭。
- **按最终印刷尺寸出图**，字号所见即所得，从根上消灭"图印出来字太小"。
- **版式交给组件库,模型只做内容决策**：paper-slides 的 slidekit（页型/字阶/中西文分字体/页码目录）与 paper-figures 的 paperfig/schemfig 同理——手拍坐标是排版粗糙的根源,组件化才能张张一致。
- **交付脚本而不只是成品**：返修改两行声明即可重跑，同一篇论文的图、同一份汇报的页风格天然一致。
- **中文讲解**：不只给结果，还讲清每个设计取舍，用一次学一次。

## 示例

| 示例 | 演示内容 |
|---|---|
| [paper-figures-demo](examples/paper-figures-demo/) | OER 电催化组图：paper-figures 按期刊栏宽出版级绘图 |
| [paperflow-demo](examples/paperflow-demo/) | paperflow 端到端：大纲 → 并行文献/图表链 → 引用核验 → LaTeX/PDF |
| [tcm-flavonoid-slides](examples/tcm-flavonoid-slides/) | paper-slides 原生图表（柱/环/条/折线）+ 填充率治理：陈皮黄酮答辩 17 页 |
| [diffusion-midterm-slides](examples/diffusion-midterm-slides/) | paper-slides 无色块版式 + LaTeX 公式/算法块：扩散模型少步采样中期考核 18 页 |
| [pm25-defense-slides](examples/pm25-defense-slides/) | paper-slides 北大模板：PM2.5 队列研究答辩 19 页（Graphviz 技术路线图 + CC 实景照片 + 数据图） |
| [autodna-slides](examples/autodna-slides/) | paper-slides 北大模板：Nature 论文文献汇报（15 页选 4 页截图） |
| [bse-eds-report](examples/bse-eds-report/) | 真实基金申请书再生成研究计划报告；[slides/](examples/bse-eds-report/slides/) 为 paper-slides 生成的 18 页汇报 PPT |
| [figflow-demo](examples/figflow-demo/) | figflow 分治出图：BSE–EDS 四阶段架构图（并行面板 + 锚点合成） |

## 目录结构

```
academic-skills/
├── paperflow/                    # LangGraph 论文生成流水线(引用核验/组装/QA)
├── figflow/                      # 分治出图工作流(并行面板+确定性排版引擎)
├── examples/                     # 端到端演示(paper-figures-demo、paperflow-demo…)
├── evals/paper-figures/          # 首次出图可用率评测(5 道固定题,冻结交付后三关打分)
├── web/                          # 本地工作台(Next.js:运行/资源预览/技能管理)
├── skills/
│   ├── paper-figures/
│   │   ├── SKILL.md              # 技能主文件（触发条件 + 工作流程）
│   │   ├── references/           # 按需加载的规范文档
│   │   │   ├── chart-types.md    # 各类表征图型规范（XRD/XPS/电化学/…）
│   │   │   ├── journal-specs.md  # 期刊栏宽/字号/DPI/TOC 规格速查
│   │   │   ├── color-and-style.md# 配色（Okabe-Ito/viridis）与风格细节
│   │   │   └── schematic-figures.md # 方法示意图/技术路线图技法
│   │   └── scripts/
│   │       ├── paperfig.py       # 数据图统一样式与导出工具（随交付复制给用户）
│   │       └── schemfig.py       # 示意图组件库（测字配框/避障箭头/声明式流程图引擎/双风格/可编辑 PPTX 导出）
│   ├── paper-slides/
│   │   ├── SKILL.md              # 触发条件 + 十条铁律 + 工作流程
│   │   ├── references/
│   │   │   ├── design-system.md  # 网格/字阶/主题（含 pku 北大主题）/中文排版规则
│   │   │   └── layouts.md        # 页型版式库与块 API
│   │   └── scripts/
│   │       ├── slidekit.js       # 学术幻灯组件库（随交付复制给用户）
│   │       ├── fetchimg.py       # 按题目拉取 CC 许可网络配图 + 自动署名
│   │       ├── aiimg.py          # DashScope 出图模型生成概念示意图
│   │       ├── collage.py        # 组图确定性拼版
│   │       └── assets/           # 北大校徽（pku-seal.png / pku-logo.png，pku 主题用）
│   ├── paper-polish/
│   │   ├── SKILL.md              # 去 AI 味（核心）+ 语言与逻辑润色（辅助）流程
│   │   ├── scripts/
│   │   │   ├── deai_lint.py      # LaTeX/Markdown 体检（词表、断言—证据、搭配与修饰范围、领域细节、节奏）
│   │   │   └── guard.py          # 改写前后对照（引用/公式/数字/结论力度/否定·限定·条件）
│   │   ├── data/lexicon.json     # 词表（Kobak et al. 2025 超额词分档）+ 模式
│   │   ├── references/
│   │   │   ├── patterns.md       # 去 AI 味病灶目录与改法
│   │   │   ├── sentence-audit.md # 句级审查：搭配、修饰范围、指代与句间关系
│   │   │   ├── profile-dft-ml.md / profile-agent-conf.md # 两套领域必查清单
│   │   │   ├── disclosure.md     # 各期刊/会议 AI 使用披露要求
│   │   │   ├── editor-checklist.md # 按 section 的审稿维度清单
│   │   │   └── phrasebank.md     # 顶刊句式库（按 section 组织）
│   │   └── examples/             # AI 初稿与改写后示例
│   ├── paper-word/
│       ├── SKILL.md              # Word 文档风格规范（版式 + 文风）
│       ├── scripts/
│       │   ├── apply_style.py    # python-docx 套版：页眉页脚 + 各级标题北大红
│       │   └── zh_audit.py       # 中文表达体检（.docx/.md/.txt，纯标准库）
│       ├── data/zh_lexicon.json  # 体检词表与搭配规则
│       ├── references/
│       │   └── zh-expression.md  # 逐句审查六步、改写示例
│       └── assets/
│           └── pku_logo.png      # 页眉北大校徽
│   ├── referee-report/
│   │   └── SKILL.md              # 审稿流程、八项清单、意见结构、去 AI 味规则 + 内置 Comments 版式生成脚本
│   ├── results-discussion-lite/
│   │   ├── SKILL.md              # 结果与讨论写作：8 步流程、20 条陷阱清单、写作规则、result.json 规则
│   │   ├── scripts/check_result.py # 标准库自检：contract 字段、内部编号残留、status 一致性
│   │   ├── examples/             # 最小调用示例（虚构输入/输出）
│   │   └── benchmark/            # 合成案例上的对照评估记录
│   └── anatomy/                  # 引自 wheresryan22/anatomy(MIT)
│       ├── SKILL.md              # 概念→实体装置、工作流程、工艺规则
│       ├── UPSTREAM.md           # 上游提交号、与上游的差别、同步命令
│       ├── kit/                  # iso-kit(相机/实体/渲染)、lathe/tube、audit、gl、3D turn
│       ├── scripts/              # capture/drive(无头 Chrome)、lines 检查、print 出 PDF
│       ├── references/           # craft/kit/motion/webgl/3d/print 等详解
│       └── examples/             # 8 个示例的构建脚本(页面运行 build.mjs 生成)
└── .claude-plugin/
    └── marketplace.json          # Claude Code 插件市场清单
```

## 规划中的方向

- cover-letter / response-letter：投稿信与审稿回复
- literature-survey：文献调研与综述表格

## License

MIT
