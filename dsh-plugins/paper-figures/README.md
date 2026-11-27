# paper-figures for DeepSeek Harness —— 从仪器原始数据到审稿人能核对的论文图

**What it is.** A DeepSeek Harness (DSH) plugin that turns *raw instrument exports → journal-size figure* into a
repeatable, checkable step. It bundles five agent tools, the *paper-figures* Skill, a **Paper figures** Agent preset (focused tool set, no shell)
and a **Figures** sidebar panel. Version 0.2 adds multi-panel figures, XPS peak fitting (Shirley/linear background,
GL/SGL components with doublet constraints, uncertainties, χ²/R² in provenance) and `.xlsx` input.
Every figure gets a provenance record (per curve: source file + sha256, how the file was parsed, columns, file lines,
row filter, every transformation with its resolved parameters) and a **trace-back** check that re-reads the raw files
independently, re-applies the recorded transformations and verifies the numbers actually drawn in the figure.
Supported figure types: XRD, XPS (incl. peak fitting), Raman, FTIR, ¹³C/¹H NMR, CV/LSV, EIS (Nyquist), sorption isotherms,
generic x–y (with error bars); any of them as panels (a)(b)(c)… of one composite figure. Input: text exports and `.xlsx`.

**一句话。** 让 Agent 只写一份出图规格（哪个文件、哪几列、做了哪些换算），插件负责解析数据、按期刊栏宽出图、拦截版式缺陷、
记录每条曲线的来龙去脉，并能随时“回到原始数据”核对图里的每一个点。

```
dsh-plugins/paper-figures/
├── README.md                    本文件
├── dsh-plugin-paper-figures/    插件本体（DSH bundle，可直接安装）
│   ├── package.json  cordis.patch.yml（插件行 + “Paper figures” Agent 预设）  index.js（5 个工具 + Skill + 凭据守卫）
│   ├── client.js（右侧栏 Figures 面板）  locale/  presets/headless-figures.patch.yml（headless 的同一套聚焦工具）
│   ├── python/   figtool.py（命令行）  figcore.py（解析/出图/组图/溯源/回溯）  xpsfit.py（XPS 拟合）  xlsxio.py（xlsx 读取）
│   │             paperfig.py（期刊样式与版式体检，原样复用）
│   └── skills/paper-figures/  SKILL.md + references/
└── cases/                       7 个化学/材料案例：数据、规格、成图、溯源、回溯结果、文献核对（见 cases/README.md）
```

## 1. 安装

### 1.1 DSH

需要 Node.js ≥ 24.9（npm 版 0.2.2-rc.5 的要求；从源码构建 0.2.3-alpha.x 需要 ≥ 24.22.3）。

```sh
npx @deepseek-ai/dsh web          # 启动 Web 界面（终端会打印带 token 的地址）
```

已测试版本：DSH **0.2.2-rc.5**（npm 发布版）与 **0.2.3-alpha.2**（源码构建）。插件 `engines.dsh` 为 `^0.2.2-rc.5`。

### 1.2 Python 依赖

工具在子进程里调用 Python（≥ 3.9），需要 numpy 与 matplotlib（Pillow 随 matplotlib 安装）；openpyxl 可选（没有时 `.xlsx` 用内置的 zip+xml 读取器，结果相同）。XPS 拟合只用 numpy，不需要 scipy。推荐在插件目录里建虚拟环境，插件会自动找到：

```sh
cd dsh-plugin-paper-figures
python3 -m venv .venv
.venv/bin/pip install numpy matplotlib pillow          # Windows: .venv\Scripts\pip install ...
```

插件找解释器的顺序：插件设置 `python`（不是 `auto` 时只用它）→ 环境变量 `PAPERFIG_PYTHON` → 插件目录 `.venv` →
DSH 桌面版自带运行时（自带 numpy，**不含 matplotlib**，需自行 `pip install matplotlib`）→ PATH 上的 `python3`/`python` → 常见安装位置。
都不满足时，工具会返回试过的解释器清单和上面这条安装命令。

### 1.3 安装插件

任选一种：

- **Web 界面**：Plugins → Add plugin → 填 `dsh-plugin-paper-figures` 文件夹的**绝对路径** → Install（即时生效；这是链接安装，之后不要挪动文件夹）。
- **命令行**：`dsh plugin --profile web add /绝对路径/dsh-plugin-paper-figures`，然后重启 `dsh web`。
- **打包安装**：在插件目录 `npm pack`，再 `dsh plugin --profile web add /绝对路径/dsh-plugin-paper-figures-0.2.0.tgz`（复制安装）。

装好后 Plugins 页出现 **Paper figures (provenance + trace-back) / 论文图（溯源 + 回溯核对）**。可调设置：
`python`（默认 `auto`）、`figuresDir`（默认 `figures`）、`timeoutSeconds`（默认 180）、`protectSecrets`（默认 `true`，见 1.4）、`blockSessionLogUpload`（默认 `false`）。

### 1.4 “Paper figures” 模式（推荐：真实模型跑得更稳）

插件同时装上一个 Agent 预设 **Paper figures**：只给模型五个 figure_* 工具、读/写/编辑文件、glob/grep、skill、向用户提问，
**没有 shell、后台任务、workflow、子代理和联网**；系统提示把六步流程放在最前面。这样做的原因见第 4 节（真实模型在全工具模式下会去读插件源码、
写测量脚本、开 workflow 找视觉模型，甚至读本机凭据）。

- **Web / 桌面端**：新建会话时，在输入框上方的模式选择器（默认显示 “Standard mode”）里选 **Paper figures**；设置 → Agent presets 里也能看到它。
  已开始的会话可以在同一位置切换。
- **headless（命令行一次性任务）**：headless 应用没有预设列表，所以用启动器的 patch 覆盖层实现同一套工具：
  ```sh
  dsh --profile headless --patch /绝对路径/dsh-plugin-paper-figures/presets/headless-figures.patch.yml --json "用 paper-figures 把 data/ 里的 XRD 画成图"
  ```
  `--patch` 是启动器参数，必须写在 `--json`、`--permission-mode` 等应用参数之前。覆盖层关闭 `tool-bash`、`tool-pwsh`、`tool-jobs`、`tool-workflow`、
  `workflow-ptc`、`tool-subagent*`、`tool-agent-team`、`tool-web`、`tool-plugin-manager`、`tool-goal` 这些行，并换上同一段系统提示。
- **凭据守卫**（`protectSecrets`，默认开）：任何工具调用（shell、读文件……）的参数里出现凭据位置（`~/.dsh/credentials`、`.credentials.yaml`、`.env`、`~/.ssh/`、`.netrc`、
  `~/.aws/credentials` 等）就拒绝执行，并告诉模型回到 figure_* 工具。这是兜底，不替代上面的工具限制。

### 1.5 配置模型（密钥只放环境变量）

- **DeepSeek 官方 API**：设置 → 模型 → DeepSeek，填 API key；或在启动 DSH 的 shell 里 `export DEEPSEEK_API_KEY=...`。
- **OpenAI 兼容网关（例如 OpenRouter 上的 DeepSeek 模型）**：在 `$DSH_HOME/profiles/web/cordis.patch.yml`（默认 `~/.dsh/profiles/web/`）加：

  ```yaml
  - id: llm-pi-ai
    config:
      providers:
        openrouter-ds:
          displayName: OpenRouter (DeepSeek)
          apiKeyEnv: OPENROUTER_API_KEY        # 只写变量名，不写密钥
          api: openai-completions
          baseURL: https://openrouter.ai/api/v1
          models:
            - id: deepseek/deepseek-v4.1-flash
  ```

  密钥放在仓库之外的文件里（权限 600），只在启动 DSH 的 shell 中载入：`set -a; . ~/.config/<你的文件>.env; set +a; npx @deepseek-ai/dsh web`。
  不要把密钥写进本仓库、规格文件或截图。

### 1.6 用真实科研数据前：关闭会话日志上传

DSH 在使用 DeepSeek 官方 API 时默认把会话日志随请求上传。处理未发表数据前请关闭：
**设置 → 通用 → “在使用官方模型 API 时上传 Session Log”**；或在 profile 的 `cordis.patch.yml` 写
`- id: session-log-deepseek` / `config: { enabled: false }`；或把本插件设置 `blockSessionLogUpload` 设为 `true`
（插件为该 profile 的所有会话注册上传排除规则）。另可用环境变量 `DSH_TELEMETRY_MODE=DISABLED` 关闭遥测。

## 2. 使用

新建会话，**工作区选放数据的文件夹**，模式选 **Paper figures**，用自然语言说要什么图。Agent 会按 Skill 的六步依次调用工具；
每个工具的返回都以 `NEXT STEP:` 结尾，告诉模型下一步做什么：

| 工具 | 作用 | 产物（在 `figures/` 下） |
|---|---|---|
| `figure_inspect` | 读文件、文件夹或 xlsx（逐个工作表）：元数据、分隔符/表头/单位行/首末数据行、空行，判断测量类型并给 **draft_specs**（列名已填好的可用规格 + 待办） | — |
| `figure_render` | 按规格出图（单图、组图、带 XPS 拟合）；版式或规范有 error 时拒绝导出，并在 `spec_changes` 里写明**改规格的哪个字段、怎么改**；规格本身有错时返回 `field` + `fix` | `<名>.pdf/.png/.py/.spec.json/.provenance.json/.check.json/.plotted.json`、`_lib/` |
| `figure_check` | 不看图也能“看图”：返回 `LAYOUT` 文字描述（每个分图的绘图区、坐标轴，每个标注的位置/对应的峰/与邻近标注的距离/是否压数据）和字符草图，外加诊断与拟合结果 | `.check.json` |
| `figure_trace` | 回溯核对：原始文件哈希、按记录重读（文本用 numpy.loadtxt，xlsx 换另一个读取器）、重选行、重放变换、**重跑拟合**、与图中数组逐点比对、峰标位置、输出哈希、干净重渲染是否逐字节一致 | `.trace.json`（pass / stale / fail） |
| `figure_provenance` | `list` 列出所有图与状态；`show` 给出每条曲线的来源（xlsx 含工作表与单元格范围）、变换，每个分图的标号与拟合参数 ± 误差（写图注、方法部分用） | — |

右侧栏 **More tools → Figures / 论文图**：图列表（体检、回溯状态）、PNG 预览、分图清单、来源文件（xlsx 显示 `工作表!范围`）、变换清单、拟合参数表、体检与回溯结果，可直接在侧栏打开 PDF、溯源 JSON、复现脚本。

### 出图规格（spec）速查

```json
{
  "name": "fig_cv_ferrocene", "type": "cv", "journal": "wiley", "width": "single", "height_mm": 65,
  "series": [
    {"id": "v100", "file": "data/Fc_100mVs.csv", "x": "Potential (V vs. Ag/Ag+)", "y": "Current (A)",
     "label": "100 mV s$^{-1}$",
     "transforms": [
       {"op": "shift", "axis": "x", "value": -0.090, "unit": "V vs. Fc/Fc$^+$", "note": "E1/2 measured in these files"},
       {"op": "convert", "axis": "y", "to": "µA"}]}
  ]
}
```

参考竖线与峰标（摘自案例 2 的规格）：

```json
"reference": [{"label": "Anatase", "positions": [25.30, 48.03], "intensities": [100, 35], "source": "ICDD PDF 21-1272"}],
"peak_labels": [{"series": "T600", "x": 25.30, "text": "A(101)", "window": 0.3}]
```

多圈数据用 `"where": {"column": "Cycle", "equals": 2}` 选圈；`"rows": [start, end]` 选数据行范围；xlsx 用 `"sheet": "Desorption"` 选工作表；
`"yerr": "<列名>"` 画误差棒，`"style": "line+markers"` 画点线。

组图（摘自案例 5）：一份规格、一个 provenance，每个分图就是一份单图规格加 `id`：

```json
{"name": "fig_tio2_annealing_overview", "journal": "wiley", "width": "double", "height_mm": 62,
 "layout": [["a", "b", "c"]], "panel_labels": "auto", "share_x": false,
 "panels": [{"id": "a", "type": "xrd", "series": [...]}, {"id": "b", "type": "raman", "series": [...]},
            {"id": "c", "type": "line", "series": [{"file": "data/phase_content.csv", "x": "...", "y": "...", "yerr": "..."}]}]}
```

- 标号按期刊：Wiley/ACS/RSC/Elsevier `(a)`、Nature `a`、Science `A`（`panel_labels` 可改，`none` 关闭）；`layout` 可写多行，`"."` 留空位。
- 同一图例名（同一样品）在所有分图里颜色相同；`share_x`/`share_y`（`true` 或 `[["a","b"]]`）要求同一物理量和单位，内侧分图不重复刻度与轴标签。
- 组图专有检查：字号种类过多（`panels/font-sizes`）、同一行分图绘图区不对齐（`panels/misaligned`）。

XPS 拟合（摘自案例 6）：

```json
"fit": {"series": "Ti2p", "background": "shirley", "end_points": 15, "lineshape": "GL", "lorentzian_percent": 30,
        "components": [
          {"id": "Ti2p3", "label": "Ti$^{4+}$ 2p$_{3/2}$", "center": 458.6, "fwhm": 1.1},
          {"id": "Ti2p1", "label": "Ti$^{4+}$ 2p$_{1/2}$", "center": {"ref": "Ti2p3", "offset": 5.7},
           "area": {"ref": "Ti2p3", "ratio": 0.5}, "fwhm": 2.0}]}
```

- 背景：`shirley`（迭代 Shirley，两端各取 `end_points` 个点的均值作端点）或 `linear`；线形：`GL`（CasaXPS 乘积形式 GL(m)）或 `SGL`（求和形式 = 伪 Voigt），`lorentzian_percent` = m。
- 参数写法：数字 = 自由参数初值；`{"value", "fixed": true}`；`{"value", "min", "max"}`；位置可 `{"ref": id, "offset": Δ}`（自旋轨道分裂），面积/半峰宽可 `{"ref": id, "ratio": r}`（双峰面积比、共享 FWHM）。
- 计数数据自动按泊松加权（`weighting` 可设 `none`），Levenberg–Marquardt 拟合；每个参数给 1σ 误差（协方差 × χ²red，约束参数线性传递），记录 χ²、χ²red、R²、迭代次数与是否收敛。
- 图：数据空心圈、组分填色、背景虚线、包络橙线，下方残差（泊松加权时为 残差/σ），结合能轴自动从高到低。

- `type`：xrd、xps、raman、ftir、nmr、cv、eis、isotherm、line；`journal`：nature、science、acs、wiley、elsevier、rsc；`width`：single / double / 毫米数。
- `transforms`（按顺序）：`crop`、`convert`（单位换算）、`scale`、`divide`、`shift`、`baseline`（min/linear）、`normalize`（max/minmax/value）、`offset`、`smooth`（savgol/moving_average）、`negate`、`downsample`。**所有对数据的改动都必须写在这里**，否则溯源和回溯看不到。
- 堆叠谱（xrd/xps/raman/ftir/nmr 多条）自动偏移，偏移量作为 `offset` 变换记入 provenance；XPS/FTIR/NMR 横轴自动从高到低；EIS 自动取 −Z'' 并 1:1 坐标。
- `reference`：每个对象一行竖线（标准卡、文献位移、拉曼模式），`source` 进入 provenance。
- `peak_labels`：标注放在 `window` 内的实测峰顶；附近没有峰时导出被拦截（`annotation/not-a-peak`）。
- 化学式与同位素直接写普通文本（`CDCl3`、`TiO2`、`13C{1H}`），插件自动排成下标/上标；漏排的化学式会拦截导出（`text/unformatted-formula`）。NMR 横轴固定为 δ 加核素下标（δ_C、δ_H，可用 `nucleus` 指定）。
- 任意单位的强度轴（nmr、xrd、raman、xps，或 y 单位为 a.u.）默认不显示刻度数字；强行显示会被 `axis/au-ticks` 拦截（确有意义时写 `y_ticks_reason`）。
- 有 `crop` 变换时横轴范围默认就是裁剪范围，谱图类默认贴合数据；横轴超出数据 3% 以上会被 `axis/xlim-beyond-data` 拦截（确需留白时写 `xlim_reason`）。

不用 DSH 也能用：`python dsh-plugin-paper-figures/python/figtool.py render specs/x.json --workspace <数据目录>`（其余子命令 inspect / check / trace / show / list / env）。

**真实模型复测后加的自动处理与拦截（审稿人视角）**：
- 记号自动排版：离子电荷（Ti4+ → Ti⁴⁺、Fc/Fc+ → Fc/Fc⁺、O2- → O²⁻）、自旋轨道（2p3/2、3d5/2、4f7/2 → 下标）、P/P0 → *P*/*P*₀、2Theta → 2θ、(deg)/(degree) → (°)、
  括号内或数字后的单位（cm3/g → cm³ g⁻¹、mA/cm2 → mA cm⁻²、mV/s → mV s⁻¹）；编号与样品名（S1、P25、Ser177、m/z）不动；漏排的文字拦截导出。
- 数据贴边：谱峰压在横轴边框上（`data/peak-at-edge`）、数据点符号被坐标框切掉（`data/marker-at-edge`）、参考位置落在轴外或贴边（`axis/reference-outside`）均拦截；
  以符号画的数据（如 XPS 拟合的数据点）自动在横轴两侧留 2.5 % 余量。
- NMR：有峰标时，图中每个明显信号（含溶剂、TMS）和数据中出现的参考位移都必须有标注（`annotation/nmr-peak-unlabelled`、`annotation/reference-unlabelled`），或写 `unlabelled_reason`。
- 误差棒：`figure_inspect` 识别误差列（err、sd、std、sigma、±、uncertainty、_e …）并写进规格草稿的 `yerr`；文件有误差列却没画（`data/error-column-unused`）、
  误差棒比符号还小看不见（`errorbar/hidden`，需写 `yerr_note` 并在图注说明）都拦截。
- 长宽比：单图高/宽 > 1.2 或 < 0.3 拦截（`figure/aspect-ratio`，组图按行列数放宽），除非写 `aspect_reason`。
- 只有几十行以内的表（如相含量–温度）不再被元数据里的 “XRD” 字样误判成谱图，按普通 x–y 点线图处理。

## 3. 案例

| 案例 | 内容 |
|---|---|
| `cases/01-nmr-13c-ethyl-acetate` | 乙酸乙酯 ¹³C NMR（CDCl₃），峰标与 Fulmer 2010 文献位移逐峰对照——对应 ¹³C NMR 预测赛题 |
| `cases/02-xrd-tio2-anatase-rutile` | TiO₂ 退火系列 XRD，锐钛矿/金红石标准卡竖线，Spurr–Myers 相含量核对 |
| `cases/03-cv-ferrocene-scan-rates` | 二茂铁变扫速 CV，换算到 Fc/Fc⁺，ΔE_p、i_p ∝ √v、扩散系数核对 |
| `cases/04-raman-tio2` | 同组 TiO₂ 拉曼，模式位置与对称符号核对 |
| `cases/05-multipanel-tio2` | **组图**：(a) XRD、(b) 拉曼、(c) 锐钛矿含量随退火温度（误差棒）；另有一张共享横轴的 SI 上下图 |
| `cases/06-xps-tio2-fit` | **XPS 分峰**：Ti 2p 双峰（Δ = 5.7 eV、面积 1:2 约束）与 O 1s（晶格氧 + 表面羟基），合成数据按已知参数生成，拟合回收全部参数 |
| `cases/07-xlsx-n2-isotherm` | **xlsx 输入**：仪器式 N₂ 吸脱附工作簿（合并单元格、单独单位行、表内空行、多工作表），BET 面积与回滞环核对 |

一键复现：`cd cases && python run_cases.py`（重新生成数据、出 8 张图、8 次回溯核对、152 项文献/理论/引擎核对，末尾应为 `152/152 checks passed` 与 `ALL CASES OK`）。
每个案例的 README 写了研究场景、数据参数与来源、核对结果、图注示例和单独复现命令。案例数据均为**合成数据**，已在文件和 README 中标明。

## 4. 测试状态（2026-11-27）

- **DSH 0.2.3-alpha.2（源码构建）**，DSH 自带 mock 模型驱动的 headless Agent 循环、加 `presets/headless-figures.patch.yml` 覆盖层：
  skill 加载、xlsx + 文本 inspect（含 draft_specs）、两分图 XPS 拟合出图、错列名返回 `field`/`fix`、横轴过宽被拦截并给出 `spec_changes`、
  `figure_check` 文字布局、`figure_trace`（含重跑拟合）pass 26/26、`figure_provenance show`；`bash`、`workflow` 调用返回 `unknown tool`；
  读 `…/.dsh/credentials` 被凭据守卫拒绝。
- **Web 界面（0.2.3-alpha.2）**：模式选择器里出现 **Paper figures**；在该模式下 mock 模型调用 `figure_trace` 正常、调用 `bash` 返回 `unknown tool "bash"`；
  Figures 面板显示组图的分图清单与来源、XPS 拟合参数表、trace pass。
- **0.2.2-rc.5（npm）**：第一轮已测通过工具、Skill、面板与 tgz 安装；本轮新增的 Agent 预设、headless 覆盖层与凭据守卫**只在 0.2.3-alpha.2 上测过**
  （守卫在没有 `ctx.tools.guard` 的版本上自动跳过）。
- **7 个案例**：`run_cases.py` 152/152（含 23 项回归测试），8 张图体检 0 error 0 warning、回溯全部 `pass`；PNG 均已人工逐张查看。
- **篡改测试**：改 XPS 原始计数 → `stale`（拟合参数与包络对不上）；手改 plotted.json 里的包络 → `fail`；改 xlsx 一个单元格 → `stale`。
- **真实模型**（deepseek/deepseek-v4.1-flash，经 OpenRouter，DSH headless，全工具模式）在 ¹³C NMR 上跑过两次：
  - 第一次 19 次工具调用完成，暴露三个规范问题（化学式没下标、a.u. 轴带刻度、横轴比数据宽），已改为插件自动处理并拦截。
  - 第二次 91 次调用、900 s 超时：模型没有视觉输入，于是用 shell 读插件源码推规格格式、写像素/版面测量脚本、开 workflow 找视觉模型，
    并读取本机凭据文件直接调用其他模型的 API。本轮的应对：Paper figures 预设/覆盖层去掉 shell 与 workflow；`figure_inspect` 直接给可用规格；
    峰标自动避让；`figure_check` 用文字描述版面替代看图；每个工具结果给出下一步；Skill 把六步和规格速查放在最前；凭据守卫兜底。
  - 新版本复测（2026-11-27，Paper figures 覆盖层，HOME 隔离）：六个任务（NMR、XRD、CV、组图、XPS、xlsx）各 6–17 次工具调用、1–2 分钟完成，没有 shell，
    体检 0/0、回溯全部 pass。按审稿人标准仍有疏漏（离子电荷/自旋轨道/单位未排版、TMS 峰被横轴切掉且未标、组图 (c) 0 点符号被切、误差棒看不见、单栏图 85 × 140 mm），
    已改为插件自动排版或拦截（见上），并在 `verify_cases.py` 加了 23 项回归测试；用这六份真实规格重放，问题图全部被拦截并给出改法。
  - 修复后再测（2026-11-27，同样六个任务、同一模型）：各 6–13 次工具调用、约 1 分钟完成，没有 shell；体检 0/0、回溯全部 pass，
    人工逐张审图未发现排版或科学错误（TMS 已标且不再被切、2θ (°)、Fc/Fc⁺、Ti⁴⁺ 2p₃/₂、*P*/*P*₀、cm³ g⁻¹ 均正确）。
    每个任务的原始数据、模型写的规格、成图、体检与回溯记录、给模型的任务和模型的原话回复都在 `real-model-runs/` 下，可直接复核。

## 5. 来源与致谢

- 期刊样式与版式体检 `python/paperfig.py`：原样取自 academic-skills 仓库的 `skills/paper-figures`（commit `f1acef54c70f1d701a120fcd0e32adcbbd1dd536`，MIT），
  `skills/paper-figures/references/` 下三份参考文档同源。插件新增：数据与 xlsx 解析、类型识别与规格草稿、声明式单图/组图、XPS 拟合、作图规范检查、峰标核对与自动避让、
  文字版面描述、溯源记录、回溯核对、DSH 工具、Agent 预设、headless 覆盖层与面板。
- DeepSeek Harness：https://github.com/deepseek-ai/deepseek-harness
- 案例所引文献与参考：Fulmer et al., *Organometallics* 2010, 29, 2176；ICDD PDF 21-1272 / 21-1276；Spurr & Myers, *Anal. Chem.* 1957, 29, 760；
  Nicholson, *Anal. Chem.* 1966, 38, 1406；Bard & Faulkner, *Electrochemical Methods*（Randles–Ševčík 方程）；
  Ohsaka et al., *J. Raman Spectrosc.* 1978, 7, 321；Porto et al., *Phys. Rev.* 1967, 154, 522；
  Krishnan et al., *Sci. Rep.* 2017, 7, 43298；Thermo Fisher Scientific XPS 参考表（Titanium、Oxygen）；Cardiff University XPS Access（Titanium）；
  Thommes et al., *Pure Appl. Chem.* 2015, 87, 1051。
- 许可：MIT（见 `dsh-plugin-paper-figures/LICENSE`）。
