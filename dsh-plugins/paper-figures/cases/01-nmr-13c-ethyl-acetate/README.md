# 案例 1：乙酸乙酯的 ¹³C NMR（CDCl₃）——谱图与文献位移逐峰对照

**研究场景。** 合成或购买的化合物要放进 SI，或者要拿实测 ¹³C 谱去检验一个化学位移预测模型（对应本轮“¹³C NMR 化学位移预测”赛题）。最容易出错的地方：化学位移轴方向画反、溶剂峰当成样品峰、峰标数字是手敲的而不是从谱上读的、参比没写。

**数据（合成，非实测）。** `data/ethyl_acetate_13C_CDCl3.txt`，由 `../make_case_data.py` 生成：100.6 MHz（400 MHz 谱仪的 ¹³C 频率），32 768 点，230 → −10 ppm，洛伦兹线宽 2 Hz，噪声 σ = 0.004。谱线位置取自文献，强度是示意值（季碳 C=O 弱，符合 ¹³C{¹H} 去偶谱的常见情况）。

| 信号 | δ / ppm（CDCl₃） | 来源 |
|---|---|---|
| C=O | 171.36 | Fulmer et al., *Organometallics* **2010**, 29, 2176, Table 2 |
| OCH₂ | 60.49 | 同上 |
| CH₃C(O) | 21.04 | 同上 |
| OCH₂**C**H₃ | 14.19 | 同上 |
| CDCl₃ | 77.16，1:1:1 三重峰，¹J(C,D) = 32 Hz → 76.84 / 77.16 / 77.48 | 同上（溶剂参比值） |
| TMS | 0.00 | 定义 |

**图。** `figures/fig_13C_ethyl_acetate.pdf/.png`（ACS 单栏 84.6 mm）。规格 `specs/fig_13C_ethyl_acetate.json` 的要点：
- `"type": "nmr"`：横轴自动从高到低，轴标 δ_C (ppm)，强度轴不标数字；
- `"reference"`：一行“Literature”竖线，位置就是上表的文献值，来源写在规格里并进入 provenance；
- `"peak_labels"`：每个标注都**落在实测谱的局部极大值上**；如果标注位置附近没有峰，导出会被 `annotation/not-a-peak` 拦截。图上的数字（171.4、60.5、21.0、14.2）是文献值四舍五入，与实测极大值的差 ≤ 0.003 ppm。

**核对了什么（`../verify_cases.py`，用独立解析器读原始文件）。**
- 4 个样品峰的极大值与 Fulmer 2010 的差 ≤ 0.01 ppm（实测 171.361 / 60.490 / 21.041 / 14.193）；
- CDCl₃ 三重峰三条线在 76.84 / 77.16 / 77.48 ± 0.01 ppm（实测 76.839 / 77.161 / 77.476）；TMS 在 0.00 ± 0.01 ppm；
- 其他区域没有超过噪声的信号；
- 图：导出成功，版式与规范体检 0 error 0 warning，回溯核对 `pass`（19/19：原始文件哈希、按记录重读、变换重放、图中数组逐点一致、6 个峰标都在原始数据的局部极大值上、干净重渲染 PNG 逐字节一致）。

**图注示例。** ¹³C{¹H} NMR spectrum of ethyl acetate (100.6 MHz, CDCl₃), referenced to TMS (δ 0.00). Intensities normalised to the most intense line. Grey ticks: literature shifts (Fulmer et al., 2010). *(Synthetic example data.)*

**怎么复现。** 在 `cases/` 下 `python run_cases.py`（全部案例），或只做这一张：

```sh
cd cases/01-nmr-13c-ethyl-acetate
python ../../dsh-plugin-paper-figures/python/figtool.py render specs/fig_13C_ethyl_acetate.json
python ../../dsh-plugin-paper-figures/python/figtool.py trace fig_13C_ethyl_acetate
python figures/fig_13C_ethyl_acetate.py      # 不依赖插件和 DSH 的复现脚本（会重写本图的记录，之后再跑一次上面的 trace）
```

在 DSH 里：工作区选本文件夹，对 Agent 说“用 paper-figures 检查 data/ 并按 specs/ 出图，再做回溯核对”。

**换成自己的数据 / 预测结果。** 把谱仪导出的文本（化学位移 + 强度两列）放进 `data/`，改 `series[0].file` 与列名；
要和预测模型比较，在 `reference` 里再加一行 `{"label": "Predicted", "positions": [...], "source": "<模型名与版本>"}`，预测值与实测峰并排、来源可追溯。
