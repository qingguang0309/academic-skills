---
name: "referee-report"
description: "按《稿件审阅表》模板写同行评审意见（referee report / 审稿意见），A4 纸 1–2 页，去 AI 味，输出 .docx。用户要求写审稿意见、审稿报告、referee report、peer review 或填审阅表时使用。"
---

# 审稿意见（referee report）写作

产出一份按《稿件审阅表》模板排版的 .docx，篇幅 A4 纸 1–2 页，读起来像一位认真读过稿件的同行写的，而不是模型生成的。

本 skill 的版式就是审阅表本身。不要再对生成的审阅表运行 paper-word 的 `apply_style.py`：它会把表格改成三线表、加页眉 logo，破坏表单。

## 一、流程

1. **通读稿件。** 正文、SI、每一张图和表都要看。PDF 里的图要逐页渲染成图片亲眼看（`pdftoppm -r 130`），不能只读图注。边读边记下：核心主张、关键数字（剂量、帧数、百分比、误差、样本量）、作者自己的前期工作。
2. **按下面的清单找问题，并按重要性排序。**
3. **先定结论，再动笔。** 结论只有三档：a 修改后发表、b 修改后再审、c 退稿。投稿期刊的档次决定标准：投顶刊（Nature 系列、Science、Nano Letters、JACS 等）时，还要问"重要性够不够这本刊"，不只是"对不对"。
4. **写内容。** 按第三节的结构和第四节的去 AI 味规则。
5. **生成 docx，渲染检查页数（必须 1–2 页），亲眼看一遍。** 见第五节。
6. **交付。** 审稿人的电话、邮箱、单位、签名一律留空，除非用户本次明确提供。日期填当天。

## 二、审查清单（按优先级）

1. **新颖性。** 对照参考文献，尤其是作者自己的前作。方法能否归结为已知技术（换个名字的经典方法）？提升来自新思想，还是来自实现细节？
2. **验证是否覆盖真正的主张。** 标题和摘要声称的应用场景，作者有没有在那个场景下做过有真值的验证？只在理想体系上验证、却在复杂体系上下结论，是最常见的硬伤。
3. **内部一致性。** 逐条核对正文、图、表、SI 里的同一个量。能自己算的就自己算一遍（单位换算、剂量、百分比×总数、帧数×帧时间），算出矛盾就写出具体数字。
4. **对照和基线。** 对比对象是否公平、是否齐全，有没有遗漏该领域公认的基线方法，速度/性能对比是否依赖实现。
5. **统计与误差。** 样本量、重复次数、误差来源；单个样本、少数事件能否支撑结论。
6. **替代解释。** 仪器或实验条件本身能否产生同样的现象（伪影、束流损伤、污染、测量偏差）？
7. **可复现性。** 方法细节、参数、代码和数据是否公开。
8. **写作。** 图注与图是否一致、标注错误、公式排版、前后参数不一致、拼写。

## 三、内容结构（对应审阅表的意见栏）

意见栏依次写：

1. **总评段**（不加标题，约 150–300 字）：一句话说明研究的问题，一句话说明作者做了什么、最关键的结果（带数字），一句话说明价值，然后直接给出主要不足和判断。不要复述摘要。
2. **稿件的学术质量**
   - 优点段（2–4 句）：只写真实存在、具体的优点，指出在哪张图或哪一节。
   - "不足与建议："后面是编号条目 `1.` `2.` ……，4–7 条，按重要性排序。
3. **论文写作水平**
   - 优点段（1–2 句）。
   - "不足与建议："后面是 2–4 条编号条目：图表标注、公式、前后不一致、拼写语法。

每一条"不足与建议"都按三步写：

- **观察**：哪里、什么问题，给出图号、式号、页码和具体数字。
- **为什么重要**：它影响哪个结论。
- **具体要求**：作者该补什么实验、分析或说明。

条目开头可以用 2–6 字的短语点题（如"新颖性。""APSNR 的细节。"），后面直接写内容。

**篇幅预算：** 意见栏正文合计约 1500–2300 个汉字（英文约 700–1100 词），渲染后 1–2 页。超出时先删优先级最低的条目、合并同类项，不要缩小字号。

**语言：** 默认用中文写意见（与模板一致）。用户要求英文时，意见正文用英文，表单标签保持中文，除非用户另有要求。

## 四、去 AI 味

写完逐句检查，命中下面任何一条就改。

**禁用词句：**
- 套话：值得注意的是、需要指出的是、众所周知、毋庸置疑、总而言之、综上所述、具有重要意义、具有广阔的应用前景、为……提供了新思路、深入探讨、全面系统、显著提升（没有数字时）、赋能、抓手、闭环。
- 模板式连接：首先/其次/最后/此外/另外，不要每段都用。
- 空泛的客套：本文工作很有意义、作者做了大量工作。

**写法：**
- 结论先行，每段第一句就是判断。
- 具体：用数字、图号、式号代替形容词。写"图 5l 中 Ti-only 是一段约 0.5 s 的连续区间"，不写"部分数据存在不一致"。
- 句子长短交错，允许短句。一段不超过 4 句。
- 不过度对冲："可能""或许""一定程度上"每条最多用一次。
- 不堆叠排比，不三连形容词。
- 不在正文里加粗或用破折号串句。
- 用审稿人的口吻：可以直接提问（"那么剩余电流用于生成什么？"），可以说"请""建议""需要说明"，不要写"作者可以考虑是否可能进一步……"。
- 评价要有分寸：优点就说优点，问题就说问题，不要每条批评前先夸一句。

**对照示例：**
- AI 味：该研究具有重要的科学意义，作者进行了深入系统的探讨，但仍存在一些值得进一步完善的地方。
- 改后：方法实现简单、速度快，对批量处理高速成像数据有实用价值；但验证只覆盖了完美晶格，没有覆盖文章真正关心的孤立单原子。

## 五、生成 docx

1. 把下面的脚本原样写入工作目录的 `build_review_form.py`（依赖 python-docx）。
2. 按下方格式写 `spec.json`，运行：

   ```bash
   python3 build_review_form.py spec.json "<期刊名> 稿件审阅表_<稿件号>.docx"
   ```

3. 渲染检查：

   ```bash
   soffice --headless --convert-to pdf "<文件名>.docx"
   pdfinfo "<文件名>.pdf" | grep Pages
   pdftoppm -jpeg -r 80 "<文件名>.pdf" pg
   ```

   页数必须是 1 或 2。然后用 Read 打开每页图片亲眼检查：表格列宽、标签对齐、有无溢出。超过 2 页就按篇幅预算删减后重建。

### spec.json 字段

```json
{
  "journal": "期刊名，用于标题“<期刊名>稿件审阅表”和问候语",
  "form_title": "可选，覆盖默认标题",
  "addressee": "可选，问候语中的审稿人姓名；留空则为下划线",
  "greeting": "可选，覆盖默认问候语（紧跟在姓名后）",
  "title": "稿件题目（可附稿件号）",
  "authors": "作者，名字多时用缩写",
  "affiliation": "单位",
  "overall": "总评段",
  "sections": [
    {"heading": "稿件的学术质量", "assessment": "优点段", "issues": ["条目1", "条目2"]},
    {"heading": "论文写作水平", "assessment": "优点段", "issues": ["条目1"]}
  ],
  "decision": "a | b | c",
  "reviewer": {"phone": "", "unit": "", "email": "", "name": "", "date": "YYYY年M月D日"},
  "footer_lines": ["可选，表格下方的编辑部信息等，每行一项"]
}
```

`issues` 里的条目不要自己加序号，脚本会加 `1.` `2.`。

### 脚本 build_review_form.py

```python
#!/usr/bin/env python3
"""Build a reviewer form (稿件审阅表) .docx from a JSON spec.

Layout follows the 北京大学学报（自然科学版）稿件审阅表 template:
title line, greeting line, one bordered table
(题目 / 作者+单位 / prompt / comments / 结论 / 审稿人信息), optional footer lines.

Usage: python3 build_review_form.py spec.json out.docx
Needs: python-docx
"""
import json
import sys

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

GRID = [809, 100, 2538, 352, 532, 4967]          # template column grid (twips), sum 9298
BODY_PT = 10.5                                    # comment text size (五号)
KAI, SONG, HEI, LATIN = "KaiTi", "SimSun", "SimHei", "Times New Roman"
PROMPT = [
    ("请就以下方面提出具体意见：", None),
    ("稿件的学术质量", "  创新性表现在哪里？实验设计(或案例选择)是否恰当？概念阐述是否正确、清楚？"
     "数据和资料是否可靠？论证是否严谨？是否遗漏重要文献？……"),
    ("论文写作水平", "  摘要是否概括了研究目的、方法、结果和结论？正文结构是否合理？"
     "图表设计有无缺漏或冗余？文字是否通顺、简练？英文是否存在语法错误？……"),
]
DECISIONS = [("a", "修改后发表"), ("b", "修改后再审"), ("c", "退稿")]


def font(run, size, east=KAI, latin=LATIN, bold=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = latin
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs"):
        rfonts.set(qn(attr), latin)
    rfonts.set(qn("w:eastAsia"), east)


def para(container, text="", size=BODY_PT, east=KAI, bold=False, after=6, align=None, first=False):
    p = container.paragraphs[0] if first and container.paragraphs else container.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(after)
    pf.line_spacing = 1.15
    if align is not None:
        p.alignment = align
    if text:
        font(p.add_run(text), size, east, bold=bold)
    return p


def set_width(cell, twips):
    tcpr = cell._tc.get_or_add_tcPr()
    w = tcpr.find(qn("w:tcW"))
    if w is None:
        w = OxmlElement("w:tcW")
        tcpr.append(w)
    w.set(qn("w:w"), str(twips))
    w.set(qn("w:type"), "dxa")


def borders(table):
    tblpr = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{side}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "6")
        e.set(qn("w:color"), "000000")
        b.append(e)
    tblpr.append(b)


def merge(table, r, c0, c1):
    cell = table.cell(r, c0).merge(table.cell(r, c1)) if c1 > c0 else table.cell(r, c0)
    set_width(cell, sum(GRID[c0:c1 + 1]))
    return cell


def label(cell, text, size=10.5, east=SONG, bold=False, align=None):
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    para(cell, text, size=size, east=east, bold=bold, after=0, first=True, align=align)


def build(spec, out):
    journal = spec.get("journal", "")
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.3)
    sec.top_margin, sec.bottom_margin = Cm(2.5), Cm(2.0)

    para(doc, spec.get("form_title") or f"{journal}稿件审阅表", size=15, east=HEI, bold=True,
         after=12, align=WD_ALIGN_PARAGRAPH.CENTER, first=True)
    name = spec.get("addressee") or "__________"
    greet = spec.get("greeting") or (
        f"教授：您好！送上本刊来稿，请您审阅。若因故无法及时审阅，请尽快告知编辑部。感谢您对{journal}的大力支持。")
    para(doc, f"{name}{greet}", size=9, east=SONG, after=6)

    t = doc.add_table(rows=7, cols=6)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    borders(t)
    tblpr = t._tbl.tblPr
    tw = OxmlElement("w:tblW")
    tw.set(qn("w:w"), str(sum(GRID)))
    tw.set(qn("w:type"), "dxa")
    old = tblpr.find(qn("w:tblW"))
    if old is not None:
        tblpr.remove(old)
    tblpr.append(tw)
    order = ["tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize", "tblStyleColBandSize",
             "tblW", "jc", "tblCellSpacing", "tblInd", "tblBorders", "shd", "tblLayout", "tblCellMar", "tblLook"]
    kids = sorted(tblpr, key=lambda e: order.index(e.tag.split("}")[1]) if e.tag.split("}")[1] in order else 99)
    for e in kids:
        tblpr.remove(e)
        tblpr.append(e)
    for gc, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), GRID):
        gc.set(qn("w:w"), str(w))
    for i, w in enumerate(GRID):
        for row in t.rows:
            set_width(row.cells[i], w)

    label(merge(t, 0, 0, 1), "题目")
    c = merge(t, 0, 2, 5)
    c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    para(c, spec["title"], size=12, east=SONG, after=0, align=WD_ALIGN_PARAGRAPH.CENTER, first=True)

    label(merge(t, 1, 0, 1), "作者")
    label(merge(t, 1, 2, 2), spec.get("authors", ""), size=9)
    label(merge(t, 1, 3, 4), "单位")
    label(merge(t, 1, 5, 5), spec.get("affiliation", ""), size=9)

    c = merge(t, 2, 0, 5)
    for i, (head, tail) in enumerate(PROMPT):
        p = para(c, size=9, after=0, first=(i == 0))
        font(p.add_run(head), 9, KAI, bold=True)
        if tail:
            font(p.add_run(tail), 9, KAI)

    c = merge(t, 3, 0, 5)
    para(c, spec["overall"], first=True)
    for s in spec["sections"]:
        para(c, s["heading"], size=11, bold=True)
        if s.get("assessment"):
            para(c, s["assessment"])
        if s.get("issues"):
            para(c, s.get("issues_label", "不足与建议："))
            for k, issue in enumerate(s["issues"], 1):
                para(c, f"{k}.{issue}")

    label(merge(t, 4, 0, 0), "结论", size=12, east=HEI, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    pick = spec.get("decision", "").lower()
    opts = "        ".join(f"{k}. {v}" + (" √" if k == pick else "") for k, v in DECISIONS)
    label(merge(t, 4, 1, 5), opts, size=10.5)

    rv = spec.get("reviewer", {})
    info = t.cell(5, 0).merge(t.cell(6, 0))
    set_width(info, GRID[0])
    label(info, "审稿人信息", size=10.5, align=WD_ALIGN_PARAGRAPH.CENTER)
    label(merge(t, 5, 1, 3), f"电话：{rv.get('phone', '')}")
    label(merge(t, 5, 4, 5), f"单位：{rv.get('unit', '')}")
    label(merge(t, 6, 1, 3), f"E-mail：{rv.get('email', '')}")
    label(merge(t, 6, 4, 5), f"审稿人签名：{rv.get('name') or '            '}    {rv.get('date', '')}")

    for line in spec.get("footer_lines", []):
        para(doc, line, size=9, east=SONG, after=0)
    zoom = doc.settings.element.find(qn("w:zoom"))
    if zoom is not None and zoom.get(qn("w:percent")) is None:
        zoom.set(qn("w:percent"), "100")
    doc.save(out)


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        build(json.load(f), sys.argv[2])
    print("OK:", sys.argv[2])
```

## 六、交付前自查

1. 每条意见都有图号、式号、页码或具体数字吗？自己算过的数字，与原文核对过吗？
2. 优先级最高的问题排在最前面吗？
3. 结论档位与总评段的语气一致吗？
4. 去 AI 味：禁用词全部清掉了吗？有没有"首先/其次/最后"模板？
5. 渲染后是 1–2 页吗？表格列宽正常吗？
6. 审稿人个人信息是否留空（用户未提供时）？