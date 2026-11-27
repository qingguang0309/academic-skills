# 真实模型运行记录

- 模型：deepseek/deepseek-v4.1-flash（经 OpenRouter），DSH 0.2.3-alpha.2 headless，“Paper figures” 模式（无 shell），2026-11-27
- 工具调用 13 次：{'skill': 1, 'figure_inspect': 1, 'read': 2, 'figure_render': 5, 'figure_check': 2, 'figure_trace': 1, 'figure_provenance': 1}
- 结果：完成；版面检查 0 error / 0 warning；回溯核对 pass

## 给模型的任务

data/ 里是 TiO2 的 Ti 2p 和 O 1s 高分辨 XPS（计数）。用 paper-figures 做分峰拟合：Shirley 背景、GL(30) 线形；Ti 2p 是一组 Ti4+ 双峰，自旋轨道分裂固定 5.7 eV、2p1/2 与 2p3/2 面积比 1:2，2p1/2 半峰宽单独拟合；O 1s 拟合晶格氧和表面羟基两个峰。出一张 Wiley 双栏两分图，带残差。告诉我拟合参数（含误差）、χ² 和 R²，并做回溯核对。

## 模型的最终回复（原文）

图已出好并通过全部核对。

## 交付物

| 文件 | 说明 |
|---|---|
| `figures/fig_tio2_xps.pdf` / `.png` | Wiley 双栏 175 × 100 mm，两分图 + 残差条 |
| `figures/fig_tio2_xps.py` | 可独立复现（`python figures/fig_tio2_xps.py`） |
| `.spec.json` / `.plotted.json` / `.provenance.json` / `.check.json` / `.trace.json` | 规格、绘图数组、溯源、体检、回溯记录 |

体检：`passed`，0 error / 0 warning（两个图例均在左上、不压数据；峰与数据点都不在边框上）。回溯：`pass`，26/26 项通过，含 `rerender_identical_png`（临时目录重渲染与交付 PNG 逐字节一致）、两路原始文件 sha256 与数组 max|dy| = 0。

## 数据与处理

- **(a) Ti 2p**：`data/TiO2_Ti2p.txt`（文件第 9–409 行，401 点），列 `Binding Energy (eV)` / `Intensity (counts)`；transform 仅一步 `crop 455–468 eV`（保留 261 点，索引 80–340）。
- **(b) O 1s**：`data/TiO2_O1s.txt`（第 9–289 行，281 点），同列名；transform `crop 526–536 eV`（保留 201 点，索引 40–240）。
- 原始文件头注明：Al Kα (1486.6 eV)，荷电校准 C 1s 284.8 eV，步长 0.05 eV。结合能轴按惯例高→低。

## 拟合参数（误差为 1σ，来自拟合协方差）

**共同设置**：Shirley 背景（各 15 个端点，迭代 6 次收敛）、GL(30) 乘积线形、Poisson 加权（σ² = max(counts, 1)）。

**(a) Ti 2p —— 一组 Ti⁴⁺ 双峰**

| 组分 | 中心 (eV) | FWHM (eV) | 面积 (counts·eV) | 占比 |
|---|---|---|---|---|
| Ti⁴⁺ 2p₃/₂ | 458.749 ± 0.001 | 0.998 ± 0.001 | 40004 ± 41 | 66.67 % |
| Ti⁴⁺ 2p₁/₂ | 464.449 ± 0.001 | 1.946 ± 0.004 | 20002 ± 21 | 33.33 % |

约束：`2p₁/₂ 中心 = 2p₃/₂ + 5.7 eV`（自旋轨道分裂固定）、`2p₁/₂ 面积 = 2p₃/₂ × 0.5`（1:2 固定）；2p₁/₂ 的 FWHM 独立自由拟合，得 1.946 eV，明显宽于 2p₃/₂ 的 0.998 eV，符合 Coster–Kronig 增宽。观测到的分裂 5.700 eV，与设定值一致。
**χ² = 286.49，χ²_red = 1.115（n = 261，自由参数 4），R² = 0.99990。**

**(b) O 1s —— 晶格氧 + 表面羟基**

| 组分 | 中心 (eV) | FWHM (eV) | 面积 (counts·eV) | 占比 |
|---|---|---|---|---|
| Ti–O–Ti（晶格 O） | 530.000 ± 0.001 | 1.149 ± 0.002 | 59931 ± 94 | 82.14 % |
| Ti–OH（表面 OH） | 531.550 ± 0.005 | 1.609 ± 0.009 | 13033 ± 83 | 17.86 % |

两个峰的中心与 FWHM 全部自由，无约束。
**χ² = 194.63，χ²_red = 0.998（n = 201，自由参数 6），R² = 0.99994。**

两面板（按原始计量为 counts，图内 y 轴不标刻度数字）下方各有一条残差条，纵轴为 (data − fit)/σ。

## 图注（中文）

**图 1.** TiO₂（锐钛矿）粉末的 Ti 2p (a) 与 O 1s (b) 高分辨 XPS 谱及分峰拟合。Al Kα 激发（1486.6 eV），结合能经 C 1s 284.8 eV 校准。空心圆为原始数据（步长 0.05 eV），实线为拟合包络，填充区为各分量，灰虚线为 Shirley 背景；每面板下方为加权残差 (data − fit)/σ。(a) Ti⁴⁺ 2p 双峰：自旋轨道分裂固定为 5.7 eV、2p₁/₂ : 2p₃/₂ 面积比固定为 1:2，2p₁/₂ 半峰宽独立拟合；2p₃/₂ = 458.75 ± 0.00 eV（FWHM 1.00 eV），2p₁/₂ = 464.45 ± 0.00 eV（FWHM 1.95 eV）；χ²_red = 1.115，R² = 0.9999。(b) O 1s 分为晶格氧（Ti–O–Ti，530.00 ± 0.00 eV，FWHM 1.15 eV，82.1 %）与表面羟基（Ti–OH，531.55 ± 0.01 eV，FWHM 1.61 eV，17.9 %）；χ²_red = 0.998，R² = 0.9999。全部组分用 GL(30) 线形、Shirley 背景，误差为拟合 1σ。

## Caption (English, for submission)

**Figure 1.** High-resolution Ti 2p (a) and O 1s (b) XPS spectra of TiO2 (anatase) powder with peak fitting. Al Kα excitation (1486.6 eV); binding energies referenced to C 1s at 284.8 eV. Open circles, raw data (0.05 eV step); solid line, fitted envelope; shaded areas, individual components; grey dashed line, Shirley background; the strip beneath each panel shows the weighted residual (data − fit)/σ. (a) The Ti4+ 2p doublet was fitted with the spin–orbit splitting constrained to 5.7 eV and the 2p1/2 : 2p3/2 area ratio constrained to 1:2, with the 2p1/2 width left free: 2p3/2 at 458.75 ± 0.00 eV (FWHM 1.00 eV) and 2p1/2 at 464.45 ± 0.00 eV (FWHM 1.95 eV); χ²red = 1.115, R² = 0.9999. (b) The O 1s region is described by lattice oxygen (Ti–O–Ti, 530.00 ± 0.00 eV, FWHM 1.15 eV, 82.1 %) and surface hydroxyl (Ti–OH, 531.55 ± 0.01 eV, FWHM 1.61 eV, 17.9 %); χ²red = 0.998, R² = 0.9999. GL(30) line shape and Shirley background throughout; uncertainties are 1σ from the fit.

一点提示：O 1s 的 Ti–OH 占比（17.9 %）直接由 531.55 eV 组分面积给出；若论文里要引用表面羟基的相对含量，建议在正文说明该值以 O 1s 总峰面积为基准。
