# 案例（cases）

七个化学/材料研究里最典型的数据图，每个都从原始文件一路做到可投稿的 PDF，并附溯源记录与回溯核对结果。
第 1 个直接对应本轮科学骑士化学专场的 ¹³C NMR 赛题；2–4 是材料表征最常见的 XRD、电化学、拉曼；5–7 演示 0.2 版新增的组图、XPS 分峰拟合与 xlsx 输入。

| 案例 | 图 | 和文献/理论核对的内容 |
|---|---|---|
| [01-nmr-13c-ethyl-acetate](01-nmr-13c-ethyl-acetate/) | 乙酸乙酯 ¹³C NMR（CDCl₃，100.6 MHz），化学位移轴从高到低，峰标落在实测峰顶，底部为文献位移 | 4 个碳的位移与 Fulmer 2010 差 ≤ 0.01 ppm；CDCl₃ 三重峰 76.84/77.16/77.48；TMS 0.00 |
| [02-xrd-tio2-anatase-rutile](02-xrd-tio2-anatase-rutile/) | TiO₂ 400/600/800 °C 退火 XRD 堆叠，锐钛矿/金红石标准卡竖线 | 由晶格常数算出 A(101) 25.30°、R(110) 27.44°；Spurr–Myers 相含量 1.000 / 0.712 / 0.000（设定 1 / 0.70 / 0） |
| [03-cv-ferrocene-scan-rates](03-cv-ferrocene-scan-rates/) | 二茂铁 25–400 mV s⁻¹ CV，电位 vs Fc/Fc⁺，电流 µA | ΔE_p 62–73 mV，E₁/₂ 0.090 V，i_pc/i_pa ≈ 1.03，i_p ∝ √v（R² = 0.99999），反算 D = 2.32 × 10⁻⁵ cm² s⁻¹ |
| [04-raman-tio2](04-raman-tio2/) | 同一组 TiO₂ 的拉曼谱堆叠，模式竖线与对称符号标注 | 锐钛矿 144/399/516/639、金红石 447/612 cm⁻¹，偏差 ≤ 1.5 cm⁻¹ |
| [05-multipanel-tio2](05-multipanel-tio2/) | 组图 (a) XRD、(b) 拉曼、(c) 锐钛矿含量–退火温度（误差棒）；SI 上下两图共享横轴 | csv 相含量与从原始 XRD 独立重算一致（≤ 0.3 wt%），与设定值差 ≤ 3 wt%；标号 (a)(b)(c)、同一样品同色、每个分图回溯 |
| [06-xps-tio2-fit](06-xps-tio2-fit/) | Ti 2p（Ti⁴⁺ 双峰，Δ 5.7 eV、面积 1:2 约束）与 O 1s（晶格 O + 表面 OH）分峰，Shirley + GL(30)，残差 | 拟合回收设定位置（≤ 0.03 eV）、FWHM（≤ 4 %）、面积（≤ 3 %），χ²red 1.13 / 1.01；去约束重拟 Δ = 5.702 eV、面积比 0.500；回溯重跑拟合 |
| [07-xlsx-n2-isotherm](07-xlsx-n2-isotherm/) | 仪器式 xlsx（合并单元格、单独单位行、表内空行、三张工作表）的 N₂ 吸脱附等温线 | 两种读取器结果一致；BET 119.9 m² g⁻¹（设定 120）；回滞环 0.42 闭合；provenance 记录工作表与单元格范围 |

**所有数据都是合成的**（每个文件第一行写着 SYNTHETIC），生成参数写在 `make_case_data.py` 和各案例 README 里；
峰位、晶格常数、电化学常数取自所引文献，强度、峰宽、噪声是模拟值。它们用来演示和检验插件，不是研究结果。

每个案例文件夹：

```
data/        原始文件（仪器文本导出格式）
specs/       出图规格（JSON，Agent 或人写）
figures/     <名>.pdf/.png（成图）  .py（独立复现脚本）  .spec.json  .provenance.json（溯源）
             .check.json（体检）  .trace.json（回溯核对）  .plotted.json（图中实际绘制的数组）  _lib/（复现脚本用的库）
README.md    研究场景、数据来源与参数、核对结果、图注示例、复现命令
```

## 一键复现与核对

需要 Python ≥ 3.9 与 numpy、matplotlib：

```sh
cd cases
python run_cases.py          # 重新生成数据 → 8 张图 → 8 次回溯核对 → 152 项核对（129 项文献/理论/引擎 + 23 项插件回归测试）
```

预期输出末尾为 `152/152 checks passed` 和 `ALL CASES OK`（本次运行的完整输出见 `verify_output.txt`）。
`verify_cases.py` 用自己的简易解析器读原始文件，不调用插件代码，所以它和插件是两条独立的核对路径。

## 在 DSH 里用这些案例

1. 按仓库根目录 README 安装插件、配置模型；模式选 **Paper figures**。
2. 新建会话，工作区选某个案例文件夹（例如 `cases/03-cv-ferrocene-scan-rates`）。
3. 对 Agent 说：“用 paper-figures 检查 data/，按 specs/ 里的规格出图，做体检和回溯核对，再告诉我图注里数据处理怎么写。”
   想测试 Agent 自己写规格，就先把 `specs/` 和 `figures/` 移走，只留 `data/`，再描述你要的图。
4. 右侧栏打开 **Figures / 论文图**，核对预览、来源文件、变换与回溯状态。
