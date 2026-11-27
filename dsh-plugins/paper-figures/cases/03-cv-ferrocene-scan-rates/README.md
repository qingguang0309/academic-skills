# 案例 3：二茂铁的变扫速循环伏安——电位换算到 Fc/Fc⁺ 并核对可逆性

**研究场景。** 有机/非水电化学里，电位要相对二茂铁内标（Fc/Fc⁺）报告；变扫速 CV 用来判断可逆性和扩散控制。常见错误：参比换算的数值来路不明、电流单位或正负号约定混乱、不同扫速的 E₁/₂ 不一致却没人发现。

**数据（合成，非实测）。** `data/Fc_025mVs.csv` … `Fc_400mVs.csv`（25、50、100、200、400 mV s⁻¹），由 `../make_case_data.py` 用显式有限差分数字模拟生成：可逆单电子反应、半无限线性扩散；1.0 mM 二茂铁，MeCN / 0.1 M Bu₄NPF₆，玻碳盘 d = 3 mm（A = 0.0707 cm²），D = 2.4 × 10⁻⁵ cm² s⁻¹（MeCN 中二茂铁的典型值），E°′ = +0.090 V vs Ag/Ag⁺（0.01 M AgNO₃，模拟时设定），未补偿电阻 R_u = 100 Ω，双层电容 20 µF cm⁻²，298.15 K，−0.25 → +0.55 → −0.25 V。电流按 IUPAC 约定（氧化为正）。

**图。** `figures/fig_cv_ferrocene.pdf/.png`（Wiley 单栏）。规格里每条曲线的变换都写明：
1. `shift x −0.090 V`，单位改为 V vs. Fc/Fc⁺，note 写明“E₁/₂ 由这些文件实测 = 0.090 V vs Ag/Ag⁺”；
2. `convert y A → µA`。
换算值不是凭空填的：它来自下面核对脚本对原始数据的测量。

**核对了什么（`../verify_cases.py`，峰位用峰顶抛物线拟合）。**

| v / mV s⁻¹ | ΔE_p / mV | E₁/₂ / V vs Ag/Ag⁺ | i_pc/i_pa（Nicholson） |
|---|---|---|---|
| 25 | 62 | 0.0901 | 1.027 |
| 50 | 64 | 0.0900 | 1.029 |
| 100 | 66 | 0.0901 | 1.029 |
| 200 | 69 | 0.0903 | 1.034 |
| 400 | 73 | 0.0904 | 1.037 |

- ΔE_p 接近可逆单电子的理论值 2.22RT/F ≈ 57 mV（25 °C），随扫速略增是 100 Ω 未补偿电阻的 iR 降——与真实实验一致；
- i_pc/i_pa 用 Nicholson 公式（*Anal. Chem.* **1966**, 38, 1406）从零电流基线计算，均在 1.00 ± 0.05；
- i_pa 对 √v 线性：R² = 0.99999，斜率 91.5 µA (V s⁻¹)^−½，截距 0.26 µA；
- 由 Randles–Ševčík 方程 i_p = 0.4463 nFAC (nFvD/RT)^½ 反算 D = 2.32 × 10⁻⁵ cm² s⁻¹（设定 2.4 × 10⁻⁵，偏低 3% 来自 iR 降）；
- 图：导出成功，体检 0 error 0 warning，回溯核对 `pass`（41/41）。

**图注示例。** Cyclic voltammograms of 1.0 mM ferrocene in MeCN / 0.1 M Bu₄NPF₆ at a glassy-carbon disc (d = 3 mm) at 25–400 mV s⁻¹; IUPAC current convention. Potentials were measured vs Ag/Ag⁺ (0.01 M AgNO₃) and are reported vs Fc/Fc⁺ using E₁/₂(Fc) = 0.090 V measured in the same experiment. *(Simulated example data.)*

**怎么复现。**

```sh
cd cases/03-cv-ferrocene-scan-rates
python ../../dsh-plugin-paper-figures/python/figtool.py render specs/fig_cv_ferrocene.json
python ../../dsh-plugin-paper-figures/python/figtool.py trace fig_cv_ferrocene
python ../verify_cases.py      # ΔEp、E1/2、ip–√v、D 的表就是这里算出来的
```

**换成自己的数据。** 电化学工作站导出的文本放进 `data/`；注意你的仪器电流正负号约定（部分软件默认还原电流为正），需要时加 `{"op": "negate", "axis": "y"}` 并写 note。参比换算用你自己测得的 E₁/₂，写进 shift 的 `note`。
