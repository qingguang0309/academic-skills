# 句级审查:搭配、修饰范围与句间关系

词表和套话清单只能找到"哪个词显眼"。还有一类问题词本身都没毛病,毛病出在**词和词之间的关系**:
动词配不上宾语,否定落错了范围,This 指不清前文,两句之间缺了一个前提。审稿人读到这类句子会停下来,
有时会读出与作者相反的意思。本文给出逐句审查的办法,`deai_lint.py` 的 `scope/`、`colloc/` 诊断
和 `guard.py` 的 `meaning/` 对照都以它为依据。

> 方法来源:受 [ditingdapeng/ThinkingLearning](https://github.com/ditingdapeng/ThinkingLearning) 中
> chinese-pos-expression-audit 的启发(按词性圈出成分、把修饰语接回被修饰成分、给出保留原意的最小改法)。
> 该项目许可为"个人学习使用",本文没有复制它的文本与课程材料,步骤与例子都针对学术论文重写。

## 目录

- [什么时候做](#什么时候做)
- [六步审一句话](#六步审一句话)
- [记录格式](#记录格式)
- [学术英语常见病例](#学术英语常见病例)
- [中文论文常见病例](#中文论文常见病例)
- [不要改的东西](#不要改的东西)

## 什么时候做

- 第 4 步语言润色时,对诊断点名的句子、断言—证据表里的句子逐句做。`scope/` 和 `colloc/` 诊断每条都要过。
- 摘要、结论、每段首句和含 not / only / all / respectively 的句子优先:这些位置一旦读反,损失最大。
- 用户只问"这句话怎么改",也按这六步想一遍,只是不必写全格式。

## 六步审一句话

**1. 先复述。** 用一句平实的话写出作者想让读者明白什么。复述不出来,说明问题不在措辞,列为编辑提问。

**2. 圈出主体、动作、对象。** 从谓语往两边找:谁做这个动作(或处于这个状态),作用到什么上。
- 补回省略的主体。`Using DFT, the barrier was found to be 0.8 eV` 里 using 的主体是谁?句子的语法主语是 barrier。
- 并列宾语逐个配回动词。`shortens the screening time and the prediction error`:shortens → time 成立,shortens → error 不成立。
- 被动句的主语是受体,Methods 里的被动语态正常,不用改成主动(见 patterns.md 第七节)。

**3. 把每个修饰语接回它修饰的成分,标出作用范围。**
- 否定与全称的次序:`All samples did not show the peak` 有两种读法,一个都没有,或者不是全部都有。
  要表达前者写 `None of the samples showed the peak`,后者写 `Not all samples showed the peak`,最好直接给数:`3 of 8 samples`。
- only 的位置:`We only measured the activity at 300 K`(只测了活性,没测别的)和
  `We measured the activity only at 300 K`(只在 300 K 测过)限制的东西不同。
- 程度副词修饰谁:`a highly stable and active catalyst` 里 highly 管不管 active?
- 名词串:`adsorption energy prediction error distribution` 要能拆成一个说得通的短语,拆不开就改写成带介词的结构。

**4. 按字面试读。** 主体能不能做这个动作,中心语能不能有这个性质。
- `The data prove`、`Table 2 discusses`、`the model understands`:数据不会证明,表格不会讨论,模型不会理解。
  换成作者做了什么或可观测的行为:`Table 2 lists`、`the model assigns higher scores to`。
- improve / enhance 接越低越好的量(过电位、误差、能垒、成本),方向不明;直接写 lower / reduce 和幅度。
- 惯用义、术语、修辞先用平实话复述一遍,复述能保住原意再决定留不留。

**5. 沿着疑点读前后句。** 局部搭配解释不了的问题,多半出在句子之间:
- **前提 → 结论。** 把推导还原成"由什么事实,在什么条件下,推出什么"。一个体系的结果只支持这个体系;相关只支持相关。
- **先立现象,再解释。** `This is because …` 之前,要解释的现象有没有先陈述?
- **问题与方案对应。** 引言提出的困难和后文的做法逐项对上:哪项做法回应哪个困难。对不上就是 gap statement 的问题。
- **并列项在同一维度上。** `faster, cheaper, and more interpretable` 三项都测过吗?比较对象是同一个基线吗?
- **递进与转折。** Moreover 后面是否真的多走了一步;However 打破的是哪一个预期。
- **This / These 指代。** 句首 This 后面直接接动词,读者要猜指的是数据、现象还是方法;补上名词。
- **类比只借一项属性。** 说清借的是哪一项;越过这一项的推论需要研究对象本身的证据。
- **引述不扩大范围。** 转述文献时保留原文的条件(in alkaline media、for 3d metals、on random splits)。

**6. 给最小改法,然后回读。**
- 能换一个动词解决就只换这个动词;不为"更顺"重写整句。
- 改后逐项比较主体、动作、对象、否定、程度、条件、结论强度。改稿里新出现的动作、意图、数量、因果,
  每一项都要在原文里找到依据。`guard.py` 的 `meaning/negation`、`meaning/scope`、`meaning/condition` 帮你查前三项。
- 要补事实才能改的,写 `[请确认: …]`;有两种实质不同的读法,给出两种改法并写明各自成立的条件。
- 删修饰语前确认没丢掉时间、程度、对比或条件。

## 记录格式

每条写成一个可直接用的条目,编号用 S(sentence):

```
**S2** [Results, para 1, sentence 3] 搭配 · 可确定
> 原文:… the workflow shortens both the screening time and the prediction error.
> 关系:shortens (v.) → prediction error(并列宾语之二)
> 读者会读到:误差像时长一样能"缩短";作者要说的是误差降低了。
> 修改:… the workflow shortens the screening time and lowers the prediction error.
> 改动范围:只给第二个宾语换了动词;主体、对象、结论强度不变。
```

- **类型**:搭配 / 修饰范围 / 指代 / 句间关系 / 比喻 / 引述范围。
- **把握**:可确定 / 较可能 / 待上下文。标"待上下文"时写出哪条信息能决定(例如"需要知道 8 个样品里有几个出峰")。
- 同一个动词在多处统摄配不上的宾语,合并成一条说明。
- 有代表性、读者不会误解的写法可以列为"建议保留",让作者知道哪些不用动。
- 这些条目放在报告第五节,与 Major / Moderate / Minor 并列,问题严重到影响结论的同时升为 Major。

## 学术英语常见病例

| 病例 | 原文 | 问题 | 改法 |
|---|---|---|---|
| 全称 + 否定 | All catalysts did not survive 100 cycles. | none 还是 not all? | None of the catalysts … / Only 2 of 6 catalysts survived … |
| only 错位 | We only observed the shift in Ni-doped samples. | 限制的是 observed 还是 Ni-doped samples | We observed the shift only in Ni-doped samples. |
| 一个动词管多个宾语 | reduces the cost and the reaction time and the selectivity | 降低选择性?作者多半想说提高 | reduces the cost and reaction time and raises the selectivity |
| 方向不明 | improves the overpotential | 过电位越低越好,improve 没交代方向 | lowers the overpotential by 40 mV |
| 无生命主语 + 人的动作 | The results prove / The model believes | 数据不会证明,模型没有信念 | The results show (Fig. 2) / The model assigns a higher probability to |
| 悬垂修饰 | Using DFT+U, the band gap was found to be 2.1 eV. | Using 的主体不在句中 | With DFT+U, we obtained a band gap of 2.1 eV. |
| 指代不明 | … increases. This suggests … | This 指哪件事 | This increase in the Tafel slope suggests … |
| respectively 对不上 | A and B gave 1.2, 1.5 and 1.9 eV, respectively. | 两项对三个数 | 补齐项目或拆成两句 |
| 比较缺参照 | The model is more accurate. | 比谁更准、准多少 | more accurate than CGCNN (MAE 0.04 vs 0.07 eV/atom) |
| 并列不同维度 | fast, accurate, and DFT-based | 前两项是性能,第三项是方法 | fast and accurate (Table 3); it is trained on DFT data |
| 引述扩大范围 | Ni sites are known to be active [12]. | [12] 只研究了碱性介质 | Ni sites are active in alkaline media [12]. |
| 比喻越界 | a double-edged sword | 借了印象,没说两面各是什么 | improves conductivity but accelerates dissolution |

## 中文论文常见病例

中文稿的词表检查用同仓库 paper-word 的 `zh_audit.py`(若已安装),句级审查同样按上面六步。

| 病例 | 原文 | 改法 |
|---|---|---|
| 动宾不配 | 缩短了测试时间和误差率 | 缩短了测试时间,也降低了误差率 |
| 量词与动词 | 提高了样品数量 / 增加了检测精度 | 增加了样品数量 / 提高了检测精度(率、精度、水平配提高/降低;数量、次数配增加/减少) |
| 否定范围 | 所有样品均未出现该峰 / 样品并未全部出现该峰 | 两句意思不同:前者一个都没有,后者有的有有的没有;按数据选,最好直接给"8 个样品中 3 个出峰" |
| 句式杂糅 | 由于掺杂浓度过高导致活性下降 | 由于掺杂浓度过高,活性下降 / 掺杂浓度过高导致活性下降 |
| 介词吞主语 | 通过引入氧空位,使催化活性显著提高 | 引入氧空位后,催化活性提高了 2.3 倍(主语别被"通过……使"吞掉) |
| 修饰叠加 | 非常显著地大幅提高 | 只留一层,最好换成数字 |
| 长定语 | 基于密度泛函理论计算的吸附能预测的误差的分布 | 拆成两句,或改成"……的误差分布" |
| 之所以未立现象 | 之所以活性高,是因为…… | 先给"活性为 X,是对照的 Y 倍",再解释 |

## 不要改的东西

- 已经是术语的搭配:improve the resolution(越高越好,方向明确)、enhanced sampling、reduce the overpotential。
- 有出处的固定说法与引文原话。
- Discussion 或展望里有意保留的比喻,只要上下文交代了借的是哪一项属性。
- 句子本身成立,只是不合你的语感:不改。判据是读者会不会读错或读不出,不是改了更顺。
