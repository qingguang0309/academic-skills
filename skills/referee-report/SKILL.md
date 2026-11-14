---
name: "referee-report"
description: "写同行评审意见（referee report / 审稿意见 / peer review comments），按 \"Comments:\" 模板排版，A4 纸 1–2 页，去 AI 味，默认全英文，输出 .docx。用户要求写审稿意见、审稿报告、referee report 或 peer review 时使用。"
---

# Referee report（审稿意见）写作

产出一份 .docx 审稿意见，要求如下：
- 版式：沿用用户提供的 "Comments:" 模板，即粗体 "Comments:"、一段总评、一串编号意见。
- 篇幅：A4 纸 1–2 页。
- 文风：读起来像一位认真读过稿件的同行写的，不像模型生成的。
- 语言：默认全英文。用户明确要求中文时才用中文。

模板没有页眉页脚、标题、表格、小标题，也没有"结论"栏，生成时不要额外添加。不要对输出运行 paper-word 的 `apply_style.py`，它会加页眉 logo、改字体，破坏模板。审稿结论（minor / major revision / reject）通常在投稿系统里单独勾选，所以写在总评段最后一句里，并在回复中告诉用户。

## 一、流程

1. **通读稿件。** 正文、SI、每一张图和表都要看。PDF 里的图要逐页渲染成图片亲眼看（`pdftoppm -r 130`），不能只读图注。边读边记下：
   - 核心主张；
   - 关键数字（剂量、帧数、百分比、误差、样本量）；
   - 作者自己的前期工作。
2. **按第二节的清单找问题，按重要性排序。**
3. **先定结论，再动笔。** 投顶刊（Nature 系列、Science、Nano Letters、JACS 等）时，除了"对不对"，还要问"重要性够不够这本刊"。
4. **写内容。** 结构见第三节，文风见第四节。
5. **生成 docx，渲染后检查页数（必须 1–2 页），亲眼看一遍。** 见第五节。
6. **交付。** 文件名用 `Referee report_<期刊名> <稿件号>.docx`。在回复里写明审稿结论，以及自己估算出来、需要用户核对的数字。

## 二、审查清单（按优先级）

1. **新颖性。** 对照参考文献，尤其是作者自己的前作。方法能否归结为已知技术？提升来自新思想，还是来自实现细节？
2. **验证是否覆盖真正的主张。** 标题和摘要声称的应用场景，有没有在那个场景下做过有真值的验证？只在理想体系上验证、却在复杂体系上下结论，是最常见的硬伤。
3. **内部一致性。** 逐条核对正文、图、表、SI 中的同一个量。能自己算的就自己算一遍（单位换算、剂量、百分比×总数、帧数×帧时间），算出矛盾就写出具体数字。
4. **对照和基线。** 对比是否公平、是否齐全，有没有漏掉领域内公认的基线方法，速度或性能对比是否依赖具体实现。
5. **统计与误差。** 样本量、重复次数、误差来源；单个样本或少数事件能否支撑结论。
6. **替代解释。** 仪器或实验条件本身能否产生同样的现象（伪影、束流损伤、污染、测量偏差）？
7. **可复现性。** 方法细节、参数、代码和数据是否公开。
8. **写作与格式。** 图注与图是否一致、公式排版、前后参数是否一致、拼写、化学式下标、参考文献格式。

## 三、内容结构（对应模板）

1. **`Comments:`**：粗体，单独一行。
2. **总评段**（80–170 词），依次写：
   - 稿件题目，用引号括起：`The manuscript titled “…”`；
   - 作者做了什么；
   - 最关键的结果，要带数字；
   - 价值所在，一句；
   - 主要不足；
   - 结论，一句，例如 `In its present form I do not think the work meets the bar for <journal>.` 或 `I recommend minor revision.`。

   不要复述摘要。
3. **编号意见**（8–12 条），按重要性排序：前面是科学问题，后面是写作、格式问题。
   - 不分 major / minor 小标题，不加粗体点题词。
   - 每条一段，40–110 词，按"观察 → 为什么重要 → 具体要求"三步写：
     - 观察：哪里、什么问题，给出图号、式号、页码和具体数字；
     - 为什么重要：它影响哪个结论；
     - 具体要求：作者该补什么实验、分析或说明。
   - 同类小问题（排版、拼写、标注）合并成一条，放在最后。

**篇幅预算：** 总计约 600–850 英文词，渲染后 1–2 页（模板为 Calibri 10.5 pt、1.5 倍行距，每页约 450 词）。超出时先删优先级最低的条目、合并同类项，不缩小字号、不改行距。

## 四、去 AI 味

写完逐句检查，命中下面任何一条就改。

**英文禁用词句：**
- 套话：delve, notably, it is worth noting that, it should be noted, crucial, pivotal, comprehensive, robust（没有证据时）, novel（没有论证时）, leverage, showcase, underscore, shed light on, pave the way, a testament to, in the realm of, plays a vital role, holistic, seamless, groundbreaking。
- 连接词：Furthermore / Moreover / Additionally / In conclusion / Overall 不要成串使用。
- 空洞评价：this is an interesting and important work, the authors have done a lot of work。

**中文禁用词句**（用户要求中文时）：值得注意的是、需要指出的是、众所周知、毋庸置疑、总而言之、综上所述、具有重要意义、具有广阔的应用前景、为……提供了新思路、深入探讨、全面系统、显著提升（没有数字时）、赋能、抓手、闭环；不要每段都用"首先/其次/最后/此外/另外"。

**写法：**
- 结论先行：每段第一句就是判断。
- 具体：用数字、图号、式号代替形容词。写 "Fig. 5l seems to show a single Ti-only interval of ~0.5 s"，不写 "some data appear inconsistent"。
- 句子长短交错，允许短句。每条最多 4–5 句。
- 不过度对冲：may / might / could / somewhat（中文为"可能""或许""一定程度上"）每条最多出现一次。
- 不堆叠排比，不连用三个形容词，不用破折号（em dash）串句，正文不加粗。
- 审稿人口吻：直接提问（"Is the frame being denoised part of the reference?"），或用 "Please …"；不写 "The authors may wish to consider whether it might be possible to …"。
- 评价有分寸：优点就说优点，问题就说问题，不要每条批评前先夸一句。
- 化学式下标、上标用标记写：`TiO_{2}`、`10^{5}`，脚本会转成真正的下标、上标。不要写成 TiO2。

**对照示例：**
- AI 味：This work presents a novel and comprehensive approach that sheds light on single-atom dynamics, although several aspects could be further improved.
- 改后：The approach is simple and fast and would be useful for large high-speed datasets. However, it is validated only on a perfect lattice rather than on isolated atoms.

## 五、生成 docx

1. 把下面的脚本原样写入工作目录的 `build_comments.py`（依赖 python-docx）。
2. 写 `spec.json`：

   ```json
   {
     "heading": "Comments:",
     "opening": "总评段",
     "comments": ["意见1", "意见2"]
   }
   ```

   `comments` 中的条目不要自己加序号，编号由 Word 列表自动生成。可以使用 `_{…}` 下标和 `^{…}` 上标标记。
3. 运行：

   ```bash
   python3 build_comments.py spec.json "Referee report_<期刊> <稿件号>.docx"
   ```

   如果用户提供了 "Comments:" 模板 .docx，加上 `--template <模板路径>`，直接沿用模板自身的段落和编号格式。脚本会清掉模板里的作者等元数据。
4. 渲染检查：

   ```bash
   soffice --headless --convert-to pdf "<文件名>.docx"
   pdfinfo "<文件名>.pdf" | grep Pages
   pdftoppm -jpeg -r 80 "<文件名>.pdf" pg
   ```

   页数必须是 1 或 2。用 Read 打开每页图片亲眼检查：编号、缩进、两端对齐、下标是否正常。超过 2 页就按篇幅预算删减后重建。

### 脚本 build_comments.py

```python
#!/usr/bin/env python3
"""Build a referee report in the "Comments:" layout.

Layout (from the user's Comments.docx template):
  A4, 2.54 cm margins, Calibri 10.5 pt, justified, 1.5 line spacing
  "Comments:" (bold) -> one opening paragraph -> numbered list "1." "2." ...
  (list indent: left 720 twips, hanging 360). No header, footer, title or tables.

Usage:
  python3 build_comments.py spec.json out.docx [--template Comments.docx]
With --template, the template's own paragraph and numbering formats are reused.
Needs: python-docx
"""
import copy
import json
import re
import sys

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

FONT, SIZE = "Calibri", 10.5
MARKUP = re.compile(r"(_\{[^}]*\}|\^\{[^}]*\})")


def pieces(text):
    """Split 'TiO_{2} at 10^{5}' into (text, vertAlign) pieces; None = normal."""
    for part in MARKUP.split(text):
        if not part:
            continue
        if part.startswith("_{"):
            yield part[2:-1], "subscript"
        elif part.startswith("^{"):
            yield part[2:-1], "superscript"
        else:
            yield part, None


def _numbering(doc):
    """Add a decimal list (1. 2. ...) to the document and return its numId."""
    numbering = doc.part.numbering_part.element
    abs_ids = [int(a.get(qn("w:abstractNumId"))) for a in numbering.findall(qn("w:abstractNum"))]
    num_ids = [int(n.get(qn("w:numId"))) for n in numbering.findall(qn("w:num"))]
    aid, nid = max(abs_ids + [0]) + 1, max(num_ids + [0]) + 1
    absn = OxmlElement("w:abstractNum")
    absn.set(qn("w:abstractNumId"), str(aid))
    lvl = OxmlElement("w:lvl")
    lvl.set(qn("w:ilvl"), "0")
    for tag, val in (("w:start", "1"), ("w:numFmt", "decimal"), ("w:lvlText", "%1."), ("w:lvlJc", "left")):
        e = OxmlElement(tag)
        e.set(qn("w:val"), val)
        lvl.append(e)
    ppr = OxmlElement("w:pPr")
    ind = OxmlElement("w:ind")
    ind.set(qn("w:left"), "720")
    ind.set(qn("w:hanging"), "360")
    ppr.append(ind)
    lvl.append(ppr)
    absn.append(lvl)
    first_num = numbering.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(absn)
    else:
        numbering.append(absn)
    num = OxmlElement("w:num")
    num.set(qn("w:numId"), str(nid))
    ref = OxmlElement("w:abstractNumId")
    ref.set(qn("w:val"), str(aid))
    num.append(ref)
    numbering.append(num)
    return nid


def _fmt(p, before=0):
    pf = p.paragraph_format
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf.space_before = Pt(before)
    pf.space_after = Pt(0)
    pf.line_spacing = 1.5


def _run(p, text, bold=False):
    for piece, va in pieces(text):
        r = p.add_run(piece)
        r.font.name = FONT
        r.font.size = Pt(SIZE)
        r.font.bold = bold
        r.font.subscript = va == "subscript"
        r.font.superscript = va == "superscript"
        rfonts = r._element.get_or_add_rPr().get_or_add_rFonts()
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rfonts.set(qn(attr), FONT)


def _clear_meta(doc):
    """Drop author / editor metadata (a template may carry someone else's name)."""
    cp = doc.core_properties
    cp.author = cp.last_modified_by = cp.title = cp.subject = cp.keywords = cp.comments = ""
    cp.revision = 1


def build_plain(spec, out):
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Cm(2.54))
    nid = _numbering(doc)

    p = doc.paragraphs[0] if doc.paragraphs else doc.add_paragraph()
    _fmt(p, before=12)
    p.paragraph_format.space_after = Pt(8)
    _run(p, spec.get("heading", "Comments:"), bold=True)

    p = doc.add_paragraph()
    _fmt(p)
    _run(p, spec["opening"])

    for item in spec["comments"]:
        p = doc.add_paragraph()
        _fmt(p)
        ppr = p._p.get_or_add_pPr()
        numpr = OxmlElement("w:numPr")
        for tag, val in (("w:ilvl", "0"), ("w:numId", str(nid))):
            e = OxmlElement(tag)
            e.set(qn("w:val"), val)
            numpr.append(e)
        ppr.insert(0, numpr)
        _run(p, item)
    zoom = doc.settings.element.find(qn("w:zoom"))
    if zoom is not None and zoom.get(qn("w:percent")) is None:
        zoom.set(qn("w:percent"), "100")
    _clear_meta(doc)
    doc.save(out)


def build_from_template(spec, out, template):
    """Reuse the template's paragraph formats: heading, opening, list item."""
    doc = Document(template)
    paras = doc.paragraphs
    head = next(p for p in paras if p.text.strip())
    lists = [p for p in paras if p._p.pPr is not None and p._p.pPr.numPr is not None]
    if not lists:
        raise SystemExit("template has no numbered paragraph; run without --template")
    opening = next(p for p in paras if p.text.strip() and p is not head and p not in lists)
    protos = {k: copy.deepcopy(v._p) for k, v in (("head", head), ("open", opening), ("item", lists[0]))}
    body = doc.element.body
    for p in paras:
        body.remove(p._p)
    sectpr = body.find(qn("w:sectPr"))

    def add(kind, text):
        el = copy.deepcopy(protos[kind])
        runs = el.findall(qn("w:r"))
        rpr = copy.deepcopy(runs[0].find(qn("w:rPr"))) if runs and runs[0].find(qn("w:rPr")) is not None else None
        for child in list(el):
            if child.tag != qn("w:pPr"):
                el.remove(child)
        for piece, va in pieces(text):
            r = OxmlElement("w:r")
            rp = copy.deepcopy(rpr) if rpr is not None else OxmlElement("w:rPr")
            old = rp.find(qn("w:vertAlign"))
            if old is not None:
                rp.remove(old)
            if va:
                v = OxmlElement("w:vertAlign")
                v.set(qn("w:val"), va)
                anchor = None
                for tag in ("w:rtl", "w:cs", "w:em", "w:lang", "w:eastAsianLayout", "w:specVanish", "w:oMath"):
                    anchor = rp.find(qn(tag))
                    if anchor is not None:
                        break
                if anchor is not None:
                    anchor.addprevious(v)
                else:
                    rp.append(v)
            if len(rp):
                r.append(rp)
            t = OxmlElement("w:t")
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            t.text = piece
            r.append(t)
            el.append(r)
        sectpr.addprevious(el)

    add("head", spec.get("heading", "Comments:"))
    add("open", spec["opening"])
    for item in spec["comments"]:
        add("item", item)
    _clear_meta(doc)
    doc.save(out)


def main():
    args = sys.argv[1:]
    template = None
    if "--template" in args:
        i = args.index("--template")
        template = args[i + 1]
        del args[i:i + 2]
    with open(args[0], encoding="utf-8") as f:
        spec = json.load(f)
    if template:
        build_from_template(spec, args[1], template)
    else:
        build_plain(spec, args[1])
    print("OK:", args[1])


if __name__ == "__main__":
    main()
```

## 六、交付前自查

1. 每条意见都有图号、式号、页码或具体数字吗？自己算出的数字与原文核对过吗？
2. 最重要的问题排在最前面吗？写作、格式问题都在最后吗？
3. 总评段最后一句的结论，与意见的分量一致吗？
4. 禁用词全部清掉了吗？有没有成串的 Furthermore / Moreover？
5. 渲染后是 1–2 页吗？化学式下标正确吗？
6. 有没有多出模板里没有的东西（标题、页眉、小标题、表格、签名）？