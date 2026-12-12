#!/usr/bin/env python3
"""zh_audit — 中文文档表达体检(.docx / .md / .txt,纯 Python 标准库)。

把 SKILL.md "文风要求"里的规定变成能跑出结果的检查:套话开头与空洞收尾、空词与黑话、无出处引用、
生成残留、动词与宾语配不上(增加……率、提高……数量、缩短……误差率)、全称与否定的范围、句式杂糅、
修饰叠加、长定语、模板化的"首先/其次/最后"、句长雷同、满篇列表,以及技术文档的参考文献编号是否对得上。

它不是 AI 检测器,不打分。每条诊断给出段落号、原文片段、原因和修法,由人决定改不改。
判据:删掉它或换成具体说法之后,句子丢不丢信息、读者会不会读错。

    python3 zh_audit.py 报告.docx
    python3 zh_audit.py 报告.docx --json          # 机器可读
    python3 zh_audit.py notes.md --no-refs        # 非技术文档,不查参考文献

退出码:0 无 error;1 有 error(生成残留、占位符、无出处引用、引用编号超出文献表);2 用法错误。
词表在 ../data/zh_lexicon.json(补词改数据,不改代码)。方法见 ../references/zh-expression.md。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import zipfile
from collections import Counter
from xml.etree import ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
SEV_RANK = {"error": 0, "warning": 1, "info": 2}
REF_HEAD = re.compile(r"^\s*(?:参考文献|参考资料|References|Bibliography)\s*$", re.I)
CITE = re.compile(r"\[(\d+(?:\s*[-–,，]\s*\d+)*)\]")
SENT_END = re.compile(r"(?<=[。！？!?；;])")


def _lexicon():
    for p in (os.path.join(HERE, "..", "data", "zh_lexicon.json"), os.path.join(HERE, "zh_lexicon.json")):
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f)
    sys.exit("[zh_audit] 找不到 data/zh_lexicon.json(脚本复制出去时把它放在同一目录)")


# ------------------------------------------------------------------ 读入:统一成段落列表
class Para(dict):
    """text, kind(heading/list/body), bold_ratio, idx(从 1 起的段落号)"""


def read_docx(path):
    with zipfile.ZipFile(path) as z:
        body = ET.fromstring(z.read("word/document.xml")).find(W + "body")
        names = {}
        if "word/styles.xml" in z.namelist():
            for st in ET.fromstring(z.read("word/styles.xml")).iter(W + "style"):
                n = st.find(W + "name")
                names[st.get(W + "styleId")] = (n.get(W + "val") if n is not None else "") or ""
    out = []
    for p in body.iter(W + "p"):
        ppr = p.find(W + "pPr")
        sid = ""
        numbered = False
        if ppr is not None:
            ps = ppr.find(W + "pStyle")
            sid = ps.get(W + "val") if ps is not None else ""
            numbered = ppr.find(W + "numPr") is not None
        sname = (names.get(sid, sid) or "").lower()
        runs = [(r, "".join(t.text or "" for t in r.iter(W + "t"))) for r in p.iter(W + "r")]
        text = "".join(t for _, t in runs)
        if not text.strip():
            continue
        bold = 0
        for r, t in runs:
            b = r.find(f"{W}rPr/{W}b")
            if b is not None and b.get(W + "val", "true") not in ("0", "false"):
                bold += len(t)
        heading = sname.startswith(("heading", "title", "subtitle", "标题", "副标题")) or sid.lower().startswith("heading")
        kind = "heading" if heading else ("list" if numbered or "list" in sname or "列表" in sname else "body")
        out.append(Para(text=text.strip(), kind=kind, bold_ratio=bold / max(len(text), 1)))
    return out


def read_text(path):
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    out, buf = [], []

    def flush():
        if buf:
            out.append(Para(text="".join(buf).strip(), kind="body", bold_ratio=0.0))
            buf.clear()

    in_refs = False
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("```"):
            flush()
            continue
        m = re.match(r"^(#{1,6})\s+(.*)", s)
        if m:
            flush()
            out.append(Para(text=m.group(2), kind="heading", bold_ratio=0.0))
            in_refs = bool(REF_HEAD.match(m.group(2)))
        elif in_refs:                       # 参考文献一行一条,不并段
            out.append(Para(text=re.sub(r"^(?:[-*+]|\[?\d+[.)\]、]?)\s*", "", s), kind="body", bold_ratio=0.0))
        elif re.match(r"^(?:[-*+]|\d+[.)、])\s+", s):
            flush()
            t = re.sub(r"^(?:[-*+]|\d+[.)、])\s+", "", s)
            out.append(Para(text=t, kind="list", bold_ratio=len("".join(re.findall(r"\*\*(.+?)\*\*", t))) / max(len(t), 1)))
        else:
            buf.append(s)
    flush()
    return out


def load(path):
    paras = read_docx(path) if path.lower().endswith(".docx") else read_text(path)
    for i, p in enumerate(paras, 1):
        p["idx"] = i
    return paras


# ------------------------------------------------------------------ 检查
class Auditor:
    def __init__(self, paras, lex, check_refs=True):
        self.paras, self.lex, self.check_refs = paras, lex, check_refs
        self.issues = []
        self.wl = sorted(lex.get("whitelist", []), key=len, reverse=True)

    def add(self, code, sev, msg, p=None, snip=None, fix=None):
        self.issues.append({"code": code, "severity": sev, "message": msg, "para": p["idx"] if p else None,
                            "text": snip, "fix": fix})

    def _mask(self, t):
        for w in self.wl:
            t = t.replace(w, "□" * len(w))
        return t

    @staticmethod
    def _snip(t, a, b, pad=18):
        s = t[max(0, a - pad):min(len(t), b + pad)]
        return ("…" if a > pad else "") + s + ("…" if b + pad < len(t) else "")

    def run(self):
        refs_at = next((i for i, p in enumerate(self.paras) if p["kind"] == "heading" and REF_HEAD.match(p["text"])), None)
        prose = [p for i, p in enumerate(self.paras) if refs_at is None or i < refs_at]
        for p in prose:
            if p["kind"] == "heading":
                continue
            t = self._mask(p["text"])
            self.words(p, t)
            self.rules(p, t)
            self.sentences(p, t)
        self.doc_level(prose)
        if self.check_refs:
            self.references(prose, refs_at)
        self.issues = self._aggregate(self.issues)
        self.issues.sort(key=lambda i: (SEV_RANK[i["severity"]], i["para"] or 0))
        return self.issues

    @staticmethod
    def _aggregate(issues):
        """同一条诊断(规则与说明都相同,非 error)超过 3 处合并成一条,附段落号清单,免得淹没其他诊断。"""
        groups, out = {}, []
        for i in issues:
            key = (i["code"], i["message"])
            (groups.setdefault(key, []) if i["severity"] != "error" and i["para"] else out).append(i)
        for items in groups.values():
            if len(items) <= 3:
                out += items
                continue
            first = dict(items[0])
            paras = "、".join(f"P{i['para']}" for i in items[:12]) + ("…" if len(items) > 12 else "")
            first["message"] += f"——全文 {len(items)} 处:{paras}"
            first["paras"] = [i["para"] for i in items]
            out.append(first)
        return out

    def words(self, p, t):
        dens = []
        for w in self.lex["words"]:
            pat = re.escape(w["word"]).replace(r"……", ".{1,12}?")
            for m in re.finditer(pat, t):
                if w["tier"] == "density":
                    dens.append((w, m))
                    continue
                sev = "error" if w["tier"] == "error" else "warning"
                code = "cite/unsourced" if w["tier"] == "error" else "phrase/empty"
                self.add(code, sev, f"「{m.group(0)}」:{w['why']}", p, self._snip(p["text"], m.start(), m.end()), w["fix"])
        if len(dens) >= 2:
            ws = "、".join(sorted({m.group(0) for _, m in dens}))
            self.add("phrase/density", "info", f"本段宣传腔词偏多:{ws}", p,
                     self._snip(p["text"], dens[0][1].start(), dens[0][1].end()), "逐个问:删掉它丢不丢信息;能给数就给数")

    def rules(self, p, t):
        for r in self.lex["rules"]:
            for m in re.finditer(r["re"], t, re.M):
                self.add(r["code"], r["severity"], r["why"], p, self._snip(p["text"], m.start(), m.end()), r["fix"])

    def sentences(self, p, t):
        sents = [s for s in SENT_END.split(t) if s.strip()]
        for s in sents:
            if "显著" in s and not re.search(r"[pP]\s*[<＜=≤]|[pP]\s*值|置信|标准差|标准误|±|检验|方差分析|ANOVA|统计", s):
                i = t.find(s)
                self.add("claim/significance", "info", "用了“显著”,但本句没有统计检验、误差或置信区间", p,
                         self._snip(p["text"], i, i + min(len(s), 40), 0), "做过检验就补 p 值或置信区间;没做就改“明显”,或直接给数值差")
            for seg in re.split(r"[，,；;：:。！？]", s):
                if seg.count("的") >= 3 and len(seg) <= 32:
                    i = t.find(seg)
                    self.add("struct/long-modifier", "info", f"一个分句里有 {seg.count('的')} 个“的”,定语太长,读者要倒回去找中心语", p,
                             self._snip(p["text"], i, i + len(seg), 0), "拆成两句,或把一部分定语改成谓语:A 的 B 的 C → A 中,B 的 C……")
        if len(sents) >= 5:
            lens = [len(s) for s in sents]
            cv = statistics.pstdev(lens) / max(statistics.mean(lens), 1)
            if cv < 0.2:
                self.add("struct/uniform-length", "info", f"本段 {len(sents)} 句长度几乎一样(变异系数 {cv:.2f}),读起来像模板", p,
                         self._snip(p["text"], 0, 30, 0), "拆一个长句、并一个短句;删掉只做过渡的分句")

    def doc_level(self, prose):
        body = [p for p in prose if p["kind"] != "heading"]
        tmpl = [p for p in body if "首先" in p["text"] and "其次" in p["text"]]
        if tmpl:
            self.add("struct/template-order", "warning" if len(tmpl) >= 2 else "info",
                     f"{len(tmpl)} 段用了“首先……其次……(最后)”的模板", tmpl[0], tmpl[0]["text"][:40] + "…",
                     "真有先后顺序才编号;并列的几点直接写,靠内容衔接")
        nob = sum(len(re.findall(r"不仅[^。；]{1,40}?(?:而且|还|更|也)", p["text"])) for p in body)
        if nob >= 3:
            self.add("struct/not-only", "info", f"全文 {nob} 处“不仅……而且/更……”,对仗腔", None, None, "拆成两个陈述句,或只留一处")
        lists = [p for p in body if p["kind"] == "list"]
        if len(body) >= 10 and len(lists) / len(body) > 0.5:
            self.add("struct/list-heavy", "warning", f"正文 {len(body)} 段里 {len(lists)} 段是列表项,满篇 bullet", None, None,
                     "以段落叙述为主,只在真正并列的枚举处用列表")
        bolded = [p for p in body if p["bold_ratio"] > 0.3]
        if len(body) >= 8 and len(bolded) / len(body) > 0.3:
            self.add("struct/bold-heavy", "info", f"{len(bolded)} 段正文大面积加粗", bolded[0], bolded[0]["text"][:30] + "…",
                     "加粗只留给全文最关键的一两句;靠结论先行而不是靠粗体突出重点")
        firsts = Counter(re.sub(r"^[\W_]+", "", p["text"])[:2] for p in body if len(p["text"]) > 20)
        for k, n in firsts.items():
            if n >= 4 and k not in ("图 ", "表 "):
                self.add("struct/para-openers", "info", f"{n} 段都以“{k}”开头", None, None, "从本段的具体对象或结论说起")

    def references(self, prose, refs_at):
        cited = set()
        for p in prose:
            for g in CITE.findall(p["text"]):
                for part in re.split(r"[,，]", g):
                    a, _, b = part.replace("–", "-").partition("-")
                    if a.strip().isdigit():
                        lo, hi = int(a), int(b) if b.strip().isdigit() else int(a)
                        cited.update(range(lo, min(hi, lo + 50) + 1))
        pending = sum(p["text"].count("待补充来源") for p in prose)
        if pending:
            self.add("cite/pending", "info", f"正文有 {pending} 处“待补充来源”,交付前要么补上要么删去相应论断", None, None, None)
        if refs_at is None:
            if cited:
                self.add("cite/no-list", "error", f"正文有引用编号 {self._ranges(cited)},但找不到“参考文献/参考资料”一节", None, None,
                         "文末加“参考文献”标题(样式用标题),逐条列出")
            elif sum(len(p["text"]) for p in prose) > 1500:
                self.add("cite/missing", "info", "没有“参考文献/参考资料”一节;技术文档必须有,纯事务性文档可忽略", None, None,
                         "加参考文献;非技术文档用 --no-refs 关闭此项")
            return
        entries = []
        for p in self.paras[refs_at + 1:]:
            if p["kind"] == "heading":
                break
            entries.append(p)
        n = len(entries)
        over = sorted(i for i in cited if i > n)
        if over:
            self.add("cite/out-of-range", "error", f"引用编号 {self._ranges(over)} 超出参考文献条数({n} 条)", None, None,
                     "核对编号;找不到出处的论断删掉或标“待补充来源”,不要编文献")
        unused = [i for i in range(1, n + 1) if i not in cited]
        if cited and unused:
            self.add("cite/unused", "info", f"参考文献第 {self._ranges(unused)} 条正文没有引用", None, None, "补上引用处,或删去该条")

    @staticmethod
    def _ranges(nums):
        nums, out = sorted(set(nums)), []
        for x in nums:
            if out and x == out[-1][1] + 1:
                out[-1][1] = x
            else:
                out.append([x, x])
        return "、".join(f"[{a}]" if a == b else f"[{a}–{b}]" for a, b in out)


def audit(path, check_refs=True):
    paras = load(path)
    issues = Auditor(paras, _lexicon(), check_refs).run()
    chars = sum(len(p["text"]) for p in paras)
    return {"file": path, "paragraphs": len(paras), "chars": chars, "issues": issues,
            "counts": dict(Counter(i["severity"] for i in issues))}


def main(argv=None):
    ap = argparse.ArgumentParser(description="中文文档表达体检")
    ap.add_argument("file")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-refs", action="store_true", help="非技术文档:不检查参考文献")
    a = ap.parse_args(argv)
    if not os.path.exists(a.file):
        print(f"[zh_audit] 找不到 {a.file}", file=sys.stderr)
        return 2
    res = audit(a.file, not a.no_refs)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        c = res["counts"]
        print(f"[zh_audit] {os.path.basename(a.file)}:{res['paragraphs']} 段,{res['chars']} 字 —— "
              f"error {c.get('error', 0)} / warning {c.get('warning', 0)} / info {c.get('info', 0)}")
        for i in res["issues"]:
            loc = f"P{i['para']} " if i["para"] else ""
            print(f"  [{i['severity']:7s} {i['code']}] {loc}{i['message']}")
            if i["text"]:
                print(f"      “{i['text']}”")
            if i["fix"]:
                print(f"      修法: {i['fix']}")
        if res["issues"]:
            print("先删生成残留、占位符和无出处引用,再改搭配与句式,最后处理套话和节奏。只改点名的句子,"
                  "改完逐句对回原文:主体、动作、对象、否定、程度、条件不变。")
    return 1 if res["counts"].get("error") else 0


if __name__ == "__main__":
    sys.exit(main())
