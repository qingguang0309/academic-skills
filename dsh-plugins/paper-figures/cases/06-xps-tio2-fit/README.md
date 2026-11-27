# 案例 6：TiO₂ 的 Ti 2p 与 O 1s XPS 分峰拟合

**研究场景。** 氧化物光催化/电极材料论文里几乎必有的 XPS 分峰图。常见问题：背景和线形不交代；双峰不加约束导致自旋轨道分裂、面积比偏离物理值；
只给峰位不给误差和拟合优度；别人拿到原始数据也复现不出同样的拟合。

**数据（合成，非实测）。** `data/TiO2_Ti2p.txt`（452–472 eV）与 `data/TiO2_O1s.txt`（524–538 eV），步长 0.05 eV，计数（泊松噪声），
由 `../make_case_data.py` 按 GL(30) 线形 + Shirley 型背景生成。设定值与依据：

| 组分 | 设定位置 / eV | FWHM / eV | 面积 | 依据 |
|---|---|---|---|---|
| Ti⁴⁺ 2p3/2 | 458.75 | 1.00 | 40000 | TiO₂ 的 Ti 2p3/2：Thermo Fisher XPS 参考表 458.5 eV；Krishnan et al. 2017 汇总文献 458.6–459.5 eV |
| Ti⁴⁺ 2p1/2 | 464.45（Δ = 5.70） | 1.95 | 20000（1 : 2） | Δ = 5.7 eV（Thermo Fisher；Cardiff XPS Access 参考页）；面积比由 2j+1 简并度得 1 : 2；2p1/2 更宽来自 Coster–Kronig 效应（两处参考均有说明），宽度比是模拟取值 |
| 晶格 O（Ti–O–Ti） | 530.00 | 1.15 | 60000 | 金属氧化物 O 1s 529–530 eV（Thermo Fisher）；TiO₂ 文献 529.7–530.7 eV（Krishnan 2017） |
| 表面羟基（Ti–OH） | 531.55 | 1.60 | 13000 | 羟基 531.5–532.4 eV，桥式 OH 比晶格 O 高 1.1–1.3 eV（Krishnan 2017） |

**拟合（插件 `fit` 块）。** Shirley 背景（两端各取 15 点均值，迭代至收敛）；GL(30)（CasaXPS 乘积形式）；
Ti 2p：2p1/2 的位置 = 2p3/2 + 5.7 eV、面积 = 2p3/2 × 0.5（约束），两峰 FWHM 各自拟合（因 Coster–Kronig 展宽，**不共享**）；
O 1s：两个组分全部自由。泊松加权 Levenberg–Marquardt，1σ 误差 = (JᵀWJ)⁻¹ × χ²red，约束参数的误差线性传递。
结果、约束、χ²red、R²、背景端点与迭代次数都写进 provenance 的 `panels[*].fit`；回溯核对从原始文件重跑拟合并比对参数、包络线与绘制数组。

**图。** `figures/fig_xps_tio2_fit.pdf/.png`：Wiley 双栏两分图，结合能轴从高到低，空心圈 = 数据，彩色填充 = 组分，虚线 = Shirley 背景，橙线 = 包络，
下方小图 = 残差/σ。

**核对了什么（`../verify_cases.py`）。**
- 拟合值与设定值：位置差 ≤ 0.03 eV、FWHM ≤ 4 %、面积 ≤ 3 %（实测：458.749、464.449、530.000、531.550 eV；FWHM 0.999 / 1.955 / 1.149 / 1.603 eV）；
- χ²red 1.13（Ti 2p）、1.01（O 1s），R² > 0.9999；表面 OH 占 O 1s 面积 17.8 %（设定 17.8 %）；
- 去掉全部约束重新拟合 Ti 2p：Δ = 5.702 eV、面积比 0.500、2p1/2 宽于 2p3/2 → 所加约束与数据一致；
- 引擎测试：一组宽度相同的通用合成双峰用 `{"ref": …, "ratio": 1}` 共享 FWHM，恢复 0.907 eV（设定 0.90）；
- 回溯 26/26 通过，其中 `fit_parameters`、`fit_envelope`、`fit_arrays_hash` 各 2 项。

注意：表中 ± 只是统计误差（计数很高时可小到 0.001 eV）；实际测量的结合能还受荷电校正（C 1s 284.8 eV）和能量标定影响，通常按 ±0.1–0.2 eV 报告。

**图注示例。** High-resolution XPS of TiO₂: (a) Ti 2p and (b) O 1s with Shirley background and GL(30) components. Ti 2p: one Ti⁴⁺ doublet,
2p1/2 constrained to 2p3/2 + 5.7 eV with 1 : 2 area ratio; fitted 2p3/2 at 458.75 eV (FWHM 1.00 eV). O 1s: lattice O 530.00 eV (82 %) and
surface OH 531.55 eV (18 %). χ²red = 1.13 / 1.01. Lower panels: residuals normalised to the Poisson error. *(Synthetic example data.)*

**参考来源。** Thermo Fisher Scientific XPS reference table, Titanium（Ti 2p3/2 TiO₂ 458.5 eV，Δ 5.7 eV，2p1/2 因 Coster–Kronig 变宽）、Oxygen（金属氧化物 529–530 eV，C 1s 284.8 eV 校正）；
Cardiff University XPS Access, Titanium reference（Δ 5.7 eV，Coster–Kronig）；P. Krishnan et al., *Sci. Rep.* **2017**, 7, 43298（doi:10.1038/srep43298）。
