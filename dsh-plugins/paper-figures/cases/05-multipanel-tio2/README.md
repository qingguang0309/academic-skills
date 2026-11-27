# 案例 5：TiO₂ 退火系列组图——(a) XRD、(b) 拉曼、(c) 锐钛矿含量随温度

**研究场景。** 论文正文里最常见的“表征总览”组图：同一组样品的 XRD 和拉曼并排，再加一个由 XRD 定量得到的相含量趋势。
常见错误：三个分图字号、配色各不相同；同一个样品在 (a)(b) 里颜色不一致；(c) 的数字说不清从哪几张谱算来；分图标号不符合期刊习惯。

**数据（合成，非实测）。** 由 `../make_case_data.py` 生成：
- `data/xrd/TiO2_{400,500,600,700,800}C.xy`：Cu Kα₁，10–80°，步长 0.02°，峰位由 ICDD 21-1272/21-1276 晶格常数算出（同案例 2），
  设定的锐钛矿质量分数 1.00 / 0.93 / 0.70 / 0.32 / 0.00，泊松计数噪声；
- `data/raman/TiO2_{400,600,800}C_raman.txt`：同案例 4（锐钛矿 144/197/399/516/639 cm⁻¹，Ohsaka 1978；金红石 143/447/612 cm⁻¹ 及约 240 cm⁻¹ 二级峰，Porto 1967）；
- `data/phase_content.csv`：由 `analysis/phase_fraction.py` 从 5 个原始 XRD 文件算出的锐钛矿含量（Spurr–Myers，K = 1.26，
  A(101) 24.2–26.4°、R(110) 26.6–28.3° 线性背景上积分），误差只含计数统计。csv 头部写着每个来源文件的 sha256。

**图。**
- `figures/fig_tio2_annealing_overview.pdf/.png`：Wiley 双栏 175 × 62 mm，一个规格三个分图，标号 (a)(b)(c)（Wiley 习惯；Nature 为 a、Science 为 A，
  `panel_labels` 可改）。同一温度在 (a)(b) 里颜色相同（插件按图例名统一分配）。(a)(b) 底部两行竖线：A = 锐钛矿、R = 金红石。
  (c) 黑色点线带误差棒（误差 0.1–0.2 wt%，小于点的大小——插件会因此拦截导出，规格里用 `yerr_note` 写明后才放行，图注也要写）。
- `figures/figS_raman_shared_x.pdf/.png`：SI 用的上下两分图，`share_x: true`，上图不重复横轴刻度与标签。

一份 `provenance.json` 记录全部分图：`panels[*]` 有标号、类型、坐标轴、来源文件清单、参考线、峰标；`series[*]` 每条曲线有 `panel` 与 `key`（如 `a:T400`）。
回溯核对逐条曲线重读原始文件，(c) 还核对误差棒。

**核对了什么（`../verify_cases.py`）。**
- csv 里的锐钛矿含量与 `verify_cases.py` 用自己的解析器从原始 XRD 独立重算一致（差 ≤ 0.3 wt%）：100.00 / 94.77 / 71.39 / 32.46 / 0.00 wt%，与设定值差 ≤ 3 wt%；
- 拉曼模式位置偏差 ≤ 3 cm⁻¹；组图标号为 (a)(b)(c)、各分图来源文件数正确（3/3/1）、同一样品在 (a)(b) 颜色一致；
- 回溯：总览图 61/61、SI 图 26/26 项通过，每个分图都有逐点比对。

**图注示例。** (a) XRD patterns (Cu Kα₁) and (b) Raman spectra (532 nm) of TiO₂ annealed at 400, 600 and 800 °C; minimum-subtracted, normalised to the
strongest peak and offset vertically. Ticks: anatase (A; ICDD 21-1272 / Ohsaka 1978) and rutile (R; ICDD 21-1276 / Porto 1967). (c) Anatase content
from the XRD patterns (Spurr–Myers, K = 1.26, integrated A(101) and R(110)); error bars: counting statistics only. *(Synthetic example data.)*

**复现。** `python analysis/phase_fraction.py`，然后 `python ../../dsh-plugin-paper-figures/python/figtool.py render specs/fig_tio2_annealing_overview.json` 与 `trace fig_tio2_annealing_overview`。
