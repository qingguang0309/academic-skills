# paper-figures for DeepSeek Harness —— 从仪器原始数据到审稿人能核对的论文图

**What it is.** A DeepSeek Harness (DSH) plugin that turns *raw instrument exports → journal-size figure* into a
repeatable, checkable step. It bundles five agent tools, the *paper-figures* Skill and a **Figures** sidebar panel.
Every figure gets a provenance record (per curve: source file + sha256, how the file was parsed, columns, file lines,
row filter, every transformation with its resolved parameters) and a **trace-back** check that re-reads the raw files
independently, re-applies the recorded transformations and verifies the numbers actually drawn in the figure.
Supported figure types: XRD, XPS, Raman, FTIR, ¹³C/¹H NMR, CV/LSV, EIS (Nyquist), sorption isotherms, generic x–y.

**一句话。** 让 Agent 只写一份出图规格（哪个文件、哪几列、做了哪些换算），插件负责解析数据、按期刊栏宽出图、拦截版式缺陷、
记录每条曲线的来龙去脉，并能随时“回到原始数据”核对图里的每一个点。

```
dsh-plugins/paper-figures/
├── README.md                    本文件
├── dsh-plugin-paper-figures/    插件本体（DSH bundle，可直接安装）
│   ├── package.json  cordis.patch.yml  index.js（5 个工具 + Skill）  client.js（右侧栏 Figures 面板）  locale/
│   ├── python/   figtool.py（命令行）  figcore.py（解析/出图/溯源/回溯）  paperfig.py（期刊样式与版式体检）
│   └── skills/paper-figures/  SKILL.md + references/
└── cases/                       4 个化学/材料案例：数据、规格、成图、溯源、回溯结果、文献核对（见 cases/README.md）
```

## 1. 安装

### 1.1 DSH

需要 Node.js ≥ 24.9（npm 版 0.2.2-rc.5 的要求；从源码构建 0.2.3-alpha.x 需要 ≥ 24.22.3）。

```sh
npx @deepseek-ai/dsh web          # 启动 Web 界面（终端会打印带 token 的地址）
```

已测试版本：DSH **0.2.2-rc.5**（npm 发布版）与 **0.2.3-alpha.2**（源码构建）。插件 `engines.dsh` 为 `^0.2.2-rc.5`。

### 1.2 Python 依赖

工具在子进程里调用 Python（≥ 3.9），需要 numpy 与 matplotlib（Pillow 随 matplotlib 安装）。推荐在插件目录里建虚拟环境，插件会自动找到：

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
- **打包安装**：在插件目录 `npm pack`，再 `dsh plugin --profile web add /绝对路径/dsh-plugin-paper-figures-0.1.0.tgz`（复制安装）。

装好后 Plugins 页出现 **Paper figures (provenance + trace-back) / 论文图（溯源 + 回溯核对）**。可调设置：
`python`（默认 `auto`）、`figuresDir`（默认 `figures`）、`timeoutSeconds`（默认 180）、`blockSessionLogUpload`（默认 `false`）。

### 1.4 配置模型（密钥只放环境变量）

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

### 1.5 用真实科研数据前：关闭会话日志上传

DSH 在使用 DeepSeek 官方 API 时默认把会话日志随请求上传。处理未发表数据前请关闭：
**设置 → 通用 → “在使用官方模型 API 时上传 Session Log”**；或在 profile 的 `cordis.patch.yml` 写
`- id: session-log-deepseek` / `config: { enabled: false }`；或把本插件设置 `blockSessionLogUpload` 设为 `true`
（插件为该 profile 的所有会话注册上传排除规则）。另可用环境变量 `DSH_TELEMETRY_MODE=DISABLED` 关闭遥测。

## 2. 使用

新建会话，**工作区选放数据的文件夹**，用自然语言说要什么图。Agent 会按 Skill 依次调用工具：

| 工具 | 作用 | 产物（在 `figures/` 下） |
|---|---|---|
| `figure_inspect` | 读文件或文件夹：跳过元数据行、识别分隔符/表头/单位/首末数据行，判断测量类型（xrd/xps/raman/ftir/nmr/cv/eis/isotherm/line）并给理由和建议列 | — |
| `figure_render` | 按规格出图；版式或规范有 error 时拒绝导出 | `<名>.pdf/.png/.py/.spec.json/.provenance.json/.check.json/.plotted.json`、`_lib/` |
| `figure_check` | 只体检不导出：文字互撞/压数据/出界、缺字、字号过小、缺单位、轴方向、单位混用、峰标不在峰上等，返回结构化诊断 | `.check.json` |
| `figure_trace` | 回溯核对：原始文件哈希、按记录重读、重选行、重放变换、与图中数组逐点比对、峰标位置、输出哈希、干净重渲染是否逐字节一致 | `.trace.json`（pass / stale / fail） |
| `figure_provenance` | `list` 列出所有图与状态；`show` 给出每条曲线的来源和变换（写图注、方法部分用） | — |

右侧栏引导页点 **Figures / 论文图**：图列表（体检、回溯状态）、PNG 预览、来源文件、变换清单、体检与回溯结果，可直接在侧栏打开 PDF、溯源 JSON、复现脚本。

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

多圈数据用 `"where": {"column": "Cycle", "equals": 2}` 选圈；`"rows": [start, end]` 选数据行范围。

- `type`：xrd、xps、raman、ftir、nmr、cv、eis、isotherm、line；`journal`：nature、science、acs、wiley、elsevier、rsc；`width`：single / double / 毫米数。
- `transforms`（按顺序）：`crop`、`convert`（单位换算）、`scale`、`divide`、`shift`、`baseline`（min/linear）、`normalize`（max/minmax/value）、`offset`、`smooth`（savgol/moving_average）、`negate`、`downsample`。**所有对数据的改动都必须写在这里**，否则溯源和回溯看不到。
- 堆叠谱（xrd/xps/raman/ftir/nmr 多条）自动偏移，偏移量作为 `offset` 变换记入 provenance；XPS/FTIR/NMR 横轴自动从高到低；EIS 自动取 −Z'' 并 1:1 坐标。
- `reference`：每个对象一行竖线（标准卡、文献位移、拉曼模式），`source` 进入 provenance。
- `peak_labels`：标注放在 `window` 内的实测峰顶；附近没有峰时导出被拦截（`annotation/not-a-peak`）。
- 化学式与同位素直接写普通文本（`CDCl3`、`TiO2`、`13C{1H}`），插件自动排成下标/上标；漏排的化学式会拦截导出（`text/unformatted-formula`）。NMR 横轴固定为 δ 加核素下标（δ_C、δ_H，可用 `nucleus` 指定）。
- 任意单位的强度轴（nmr、xrd、raman、xps，或 y 单位为 a.u.）默认不显示刻度数字；强行显示会被 `axis/au-ticks` 拦截（确有意义时写 `y_ticks_reason`）。
- 有 `crop` 变换时横轴范围默认就是裁剪范围，谱图类默认贴合数据；横轴超出数据 3% 以上会被 `axis/xlim-beyond-data` 拦截（确需留白时写 `xlim_reason`）。

不用 DSH 也能用：`python dsh-plugin-paper-figures/python/figtool.py render specs/x.json --workspace <数据目录>`（其余子命令 inspect / check / trace / show / list / env）。

## 3. 案例

| 案例 | 内容 |
|---|---|
| `cases/01-nmr-13c-ethyl-acetate` | 乙酸乙酯 ¹³C NMR（CDCl₃），峰标与 Fulmer 2010 文献位移逐峰对照——对应 ¹³C NMR 预测赛题 |
| `cases/02-xrd-tio2-anatase-rutile` | TiO₂ 退火系列 XRD，锐钛矿/金红石标准卡竖线，Spurr–Myers 相含量核对 |
| `cases/03-cv-ferrocene-scan-rates` | 二茂铁变扫速 CV，换算到 Fc/Fc⁺，ΔE_p、i_p ∝ √v、扩散系数核对 |
| `cases/04-raman-tio2` | 同组 TiO₂ 拉曼，模式位置与对称符号核对 |

一键复现：`cd cases && python run_cases.py`（重新生成数据、出 4 张图、4 次回溯核对、57 项文献/理论核对，末尾应为 `ALL CASES OK`）。
每个案例的 README 写了研究场景、数据参数与来源、核对结果、图注示例和单独复现命令。案例数据均为**合成数据**，已在文件和 README 中标明。

## 4. 测试状态

- DSH 0.2.3-alpha.2（源码）与 0.2.2-rc.5（npm）：插件安装（目录与 tgz）、Skill 加载、五个工具经 Agent 循环调用（DSH 自带的 mock 模型驱动）、Web 右侧栏面板均实测通过。
- 4 个案例：`run_cases.py` 全部通过（57/57），图均为体检 0 error 0 warning、回溯 `pass`。
- 真实模型：deepseek/deepseek-v4.1-flash（经 OpenRouter，DSH headless，2026-11-27）在 ¹³C NMR 案例上跑了两次：
  - 第一次 19 次工具调用跑完全流程，体检与回溯均通过，但成图暴露了三个规范问题（化学式没有下标、a.u. 轴带刻度和负值、横轴比数据宽）。这三项已改为插件自动处理，并加了拦截规则（`text/unformatted-formula`、`axis/au-ticks`、`axis/xlim-beyond-data`）。
  - 修复后第二次：成图三项均正确，回溯 19/19 通过；但模型额外用了大量 shell 命令，91 次调用后在 900 s 时限处中断。已知问题：真实模型的流程稳定性还需改进（让模型直接调用插件工具、少绕路）。
  - 仓库里的 4 个案例是用插件工具确定性生成并逐项核对过的，不是模型的原始输出。

## 5. 来源与致谢

- 期刊样式与版式体检 `python/paperfig.py`：原样取自 academic-skills 仓库的 `skills/paper-figures`（commit `f1acef54c70f1d701a120fcd0e32adcbbd1dd536`，MIT），
  `skills/paper-figures/references/` 下三份参考文档同源。插件新增：数据解析与类型识别、声明式出图、作图规范检查、峰标核对、溯源记录、回溯核对、DSH 工具与面板。
- DeepSeek Harness：https://github.com/deepseek-ai/deepseek-harness
- 案例所引文献：Fulmer et al., *Organometallics* 2010, 29, 2176；ICDD PDF 21-1272 / 21-1276；Spurr & Myers, *Anal. Chem.* 1957, 29, 760；
  Nicholson, *Anal. Chem.* 1966, 38, 1406；Bard & Faulkner, *Electrochemical Methods*（Randles–Ševčík 方程）；
  Ohsaka et al., *J. Raman Spectrosc.* 1978, 7, 321；Porto et al., *Phys. Rev.* 1967, 154, 522。
- 许可：MIT（见 `dsh-plugin-paper-figures/LICENSE`）。
