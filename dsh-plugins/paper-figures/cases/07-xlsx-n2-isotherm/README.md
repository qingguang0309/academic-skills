# 案例 7：仪器导出的 .xlsx——介孔 TiO₂ 的 N₂ 吸脱附等温线

**研究场景。** 比表面与孔径分析仪（如 Micromeritics、Quantachrome）常把等温线导出成 Excel：前几行是合并单元格的标题和样品信息，
表头和单位可能分两行，吸附、脱附分在不同工作表，表中间还有分页留下的空行。手工复制到 Origin 时最容易选错行、漏掉一段或把两支弄反，
事后也说不清图里的点来自哪个单元格。

**数据（合成，非实测）。** `data/TiO2_N2_77K.xlsx`，由 `../make_case_data.py` 用标准库写出（共享字符串、合并单元格，结果逐字节可复现）：
- `Summary` 表：标题（A1:C1 合并）与样品说明，没有数据表；
- `Adsorption` 表：标题合并单元格、元数据行、空行、表头行 `Relative Pressure | Quantity Adsorbed`、**单独的单位行** `(P/P0) | (cm³/g STP)`、30 个数据点；
- `Desorption` 表：表头里带单位，25 个数据点中间夹着 **2 个空行**（第 18、28 行）。
- 模型：0.35 P/P₀ 以下严格按 BET 方程（S = 120 m² g⁻¹，C = 100；N₂ 截面积 0.162 nm²，Thommes et al. 2015），
  之上加多层吸附与毛细凝聚台阶（吸附支约 0.70、脱附支约 0.53），0.3 % 相对噪声。

**插件做了什么。** `figure_inspect` 对工作簿逐表报告（`Summary` 没有数据表；另两表给出表头行、单位行、跳过的空行、单元格范围），
draft_specs 里自动带 `"sheet"`，脱附支（P/P₀ 递减）自动设 `"branch": "desorption"`（空心点）。
provenance 每条曲线记录 `sheet` 与 `cell_range`（`Adsorption!A10:B39`、`Desorption!A9:B35`）、表头/单位行和跳过的空行；
回溯核对用**另一个读取器**重读同一张表、同一范围（出图用 openpyxl 时回溯用标准库 zip+xml 解析，反之亦然），并核对空行仍为空。
没有安装 openpyxl 时插件自动用标准库读取器，成图逐字节相同（已测）。

**核对了什么（`../verify_cases.py`）。**
- 标准库读取器与 openpyxl 在三个工作表读到的单元格完全相同；表头 + 单位行、两个空行均被识别；
- 用吸附支 0.05–0.30 P/P₀ 做 BET 线性拟合：S_BET = 119.9 m² g⁻¹（设定 120，±2 %），C = 100 > 0；
- 回滞环在 P/P₀ ≈ 0.42 闭合（N₂ 77 K 下限约 0.42，Thommes et al. 2015）；
- 图：体检 0 error 0 warning，回溯 20/20 通过（openpyxl → stdlib）。

**图注示例。** N₂ adsorption (filled) and desorption (open) isotherms at 77 K of mesoporous TiO₂ (type IV with hysteresis).
Data: `TiO2_N2_77K.xlsx`, sheets Adsorption (A10:B39) and Desorption (A9:B35). *(Synthetic example data.)*

**参考。** M. Thommes et al., *Pure Appl. Chem.* **2015**, 87, 1051（IUPAC 物理吸附报告：N₂ 截面积 0.162 nm²、BET 适用范围、回滞环下限）。
