# 案例 2：TiO₂ 退火系列的 XRD——锐钛矿/金红石物相与标准卡对照

**研究场景。** 光催化/电池材料里最常见的一张图：不同温度退火的 TiO₂ 粉末 XRD 堆叠，底部放标准卡竖线，说明锐钛矿 → 金红石相变。常见错误：标准峰位凭记忆敲、用 Cu Kα 平均波长和 Kα₁ 混用、各曲线偏移不一致、相含量随手估。

**数据（合成，非实测）。** `data/TiO2_400C.xy`、`TiO2_600C.xy`、`TiO2_800C.xy`，由 `../make_case_data.py` 生成：10–80°，步长 0.02°，Cu Kα₁（λ = 1.540598 Å，Kα₂ 已扣除），伪 Voigt 峰形，泊松计数噪声。
- 峰位：由标准卡晶格常数按布拉格公式算出——锐钛矿 ICDD PDF 21-1272（a = 3.7852 Å，c = 9.5139 Å），金红石 ICDD PDF 21-1276（a = 4.5933 Å，c = 2.9592 Å）；相对强度取卡片值。
- 组成：400 °C 纯锐钛矿；600 °C 锐钛矿质量分数 0.70（金红石 (110) 与锐钛矿 (101) 的强度比按 Spurr–Myers 公式设定）；800 °C 纯金红石。峰半高宽依次 0.45°、0.30°、0.18°（晶粒长大）。

| 晶面 | 2θ / °（Cu Kα₁） | 卡片相对强度 |
|---|---|---|
| 锐钛矿 (101) | 25.30 | 100 |
| 锐钛矿 (004) | 37.79 | 20 |
| 锐钛矿 (200) | 48.03 | 35 |
| 锐钛矿 (105)/(211) | 53.89 / 55.06 | 20 / 20 |
| 金红石 (110) | 27.44 | 100 |
| 金红石 (101) | 36.08 | 50 |
| 金红石 (111) | 41.24 | 25 |
| 金红石 (211) | 54.32 | 60 |

（全部 14 条锐钛矿线和 11 条金红石线见 `specs/fig_xrd_tio2_annealing.json`。）

**图。** `figures/fig_xrd_tio2_annealing.pdf/.png`（Wiley 单栏 85 mm）。每条谱先扣最小值基线再按最大值归一，堆叠偏移由插件自动加上并**作为变换记录在 provenance 里**（0、1.35、2.70）。底部两行竖线：锐钛矿（深灰）、金红石（浅灰），竖线高度与卡片强度成正比，最低画到 30% 以免弱线看不见（provenance 的 `drawn_as` 写明了这一点）。A(101)、R(110) 两个标注都必须落在实测峰顶上，否则导出被拦截。

**核对了什么（`../verify_cases.py`）。**
- 由晶格常数算出的 A(101) = 25.303°、R(110) = 27.438°，与常用卡片值 25.28–25.31° / 27.43–27.46° 一致；
- 各样品实测峰顶：A(101) 25.30 / 25.32°，R(110) 27.44 / 27.44°（步长 0.02°，容差 0.04°）；
- 用 Spurr–Myers 公式 x_A = 1 / (1 + 1.26 I_R(110)/I_A(101))（Spurr & Myers, *Anal. Chem.* **1957**, 29, 760）从**原始计数**积分算相含量：400 °C 1.000，600 °C 0.712（设定 0.70），800 °C 0.000；
- 图：导出成功，体检 0 error 0 warning，回溯核对 `pass`（29/29）。

**图注示例。** XRD patterns (Cu Kα₁) of TiO₂ annealed at 400, 600 and 800 °C. Background (minimum) subtracted, each pattern normalised to its strongest reflection and offset vertically. Ticks: anatase (ICDD 21-1272) and rutile (ICDD 21-1276). *(Synthetic example data.)*

**怎么复现。**

```sh
cd cases/02-xrd-tio2-anatase-rutile
python ../../dsh-plugin-paper-figures/python/figtool.py render specs/fig_xrd_tio2_annealing.json
python ../../dsh-plugin-paper-figures/python/figtool.py trace fig_xrd_tio2_annealing
```

**换成自己的数据。** 把衍射仪导出的 `.xy/.txt/.csv` 放进 `data/`，先 `figure_inspect` 看列名；标准卡的峰位和强度请从你实际使用的卡片（PDF 卡号写进 `source`）抄入，不要凭记忆填。
