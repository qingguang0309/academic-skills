# 案例 4：TiO₂ 退火系列的拉曼光谱——与 XRD 互证物相

**研究场景。** 与案例 2 同一组样品：拉曼对表面和少量物相更敏感，常与 XRD 一起给出。常见错误：模式归属写错（锐钛矿 144 cm⁻¹ 与金红石 143 cm⁻¹ 混淆）、对称符号排版不规范、归一化后不说明。

**数据（合成，非实测）。** `data/TiO2_400C_raman.txt`、`TiO2_600C_raman.txt`、`TiO2_800C_raman.txt`，由 `../make_case_data.py` 生成：100–900 cm⁻¹，步长 0.5 cm⁻¹，激发 532 nm，洛伦兹峰，加缓坡背景与噪声。600 °C 样品是锐钛矿与金红石谱按 0.55 : 0.45 的混合（只作示意，拉曼强度比**不能**直接换算成相含量，所以本案例不做定量）。

| 相 | 模式 / cm⁻¹ | 来源 |
|---|---|---|
| 锐钛矿 | 144 (E_g)、197 (E_g)、399 (B_1g)、516 (A_1g + B_1g，513/519 重叠)、639 (E_g) | Ohsaka, Izumi, Fujiki, *J. Raman Spectrosc.* **1978**, 7, 321 |
| 金红石 | 143 (B_1g，弱)、447 (E_g)、612 (A_1g)；约 240 为二级（多声子）散射宽峰 | Porto, Fleury, Damen, *Phys. Rev.* **1967**, 154, 522 |

**图。** `figures/fig_raman_tio2_annealing.pdf/.png`（Wiley 单栏）。扣最小值基线、按最大值归一、自动堆叠（偏移记录在 provenance）；底部两行竖线为锐钛矿与金红石模式位置；标注 E_g（144，锐钛矿）、E_g（447）与 A_1g（612，金红石），对称符号用正体（IUPAC 绿皮书约定），都落在实测峰顶上。

**核对了什么（`../verify_cases.py`）。**
- 400 °C：144.0、399.5、514.5、638.0 cm⁻¹（文献 144、399、516、639，容差 ±3 cm⁻¹；516 处是两个模式的重叠峰）；
- 800 °C：445.5、612.0 cm⁻¹（文献 447、612）；
- 图：导出成功，体检 0 error 0 warning，回溯核对 `pass`（30/30）。

**图注示例。** Raman spectra (λ_exc = 532 nm) of TiO₂ annealed at 400, 600 and 800 °C, background subtracted, normalised to the strongest band and offset. Ticks: anatase (Ohsaka et al., 1978) and rutile (Porto et al., 1967) Raman-active modes; the band near 240 cm⁻¹ is the second-order feature of rutile. *(Synthetic example data.)*

**怎么复现。**

```sh
cd cases/04-raman-tio2
python ../../dsh-plugin-paper-figures/python/figtool.py render specs/fig_raman_tio2_annealing.json
python ../../dsh-plugin-paper-figures/python/figtool.py trace fig_raman_tio2_annealing
```
