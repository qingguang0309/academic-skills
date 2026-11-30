#!/usr/bin/env python3
"""Check result.json vs the output contract (stdlib, py3.8+). Env CASE_JSON/OUT_DIR or --case/--out; exit 1 on FAIL."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

CONTRACT_KEYS = {"outputcontract", "outputscontract", "outputschema", "requiredoutputs", "deliverables",
                 "expectedoutputs", "outputfields", "输出契约", "输出合同", "输出要求", "交付契约", "交付要求"}
ALIASES = {"complete", "completed", "success", "partial", "failed"}
PLACEHOLDER = re.compile(r"\[(?:待确认|文献待补|待补文献|CITATION NEEDED)[^\]]*\]", re.I)
OPEN_MARK = re.compile(r"\bTODO\b|\bTBC\b|\bTBD\b|待补充|待补(?!文献)|XXX|\?\?")


def norm(k):
    return re.sub(r"[_\-\s]", "", str(k).lower())


def fields_of(c):
    """-> list of (field, description)."""
    out = []
    if isinstance(c, dict):
        props, req = c.get("properties"), c.get("required")
        props, req = (props if isinstance(props, dict) else None), (req if isinstance(req, list) else None)
        out += [(k, json.dumps(v, ensure_ascii=False)) for k, v in (props or {}).items()]
        out += [(f, "") for f in (req or []) if f not in [x[0] for x in out]]
        if not props and not req:
            for k, v in c.items():
                if k in ("type", "description", "$schema", "title"):
                    continue
                if (isinstance(v, list) and v and all(isinstance(x, dict) and (x.get("field") or x.get("name")) for x in v)) or \
                        (isinstance(v, dict) and (isinstance(v.get("properties"), dict) or isinstance(v.get("required"), list))):
                    out += fields_of(v)
                else:
                    out.append((k, v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)))
    elif isinstance(c, list):
        out += [(x, "") for x in c if isinstance(x, str)]
        out += [(str(x.get("field") or x.get("name") or x.get("key")), str(x.get("desc") or x.get("description") or ""))
                for x in c if isinstance(x, dict) and (x.get("field") or x.get("name") or x.get("key"))]
    return out


def find_contracts(o):
    if isinstance(o, dict):
        return sum(([v] if norm(k) in CONTRACT_KEYS or k in CONTRACT_KEYS else find_contracts(v) for k, v in o.items()), [])
    if isinstance(o, list):
        return sum((find_contracts(v) for v in o), [])
    return []


def empty(v):
    return v is None or (isinstance(v, str) and (not v.strip() or v.strip().upper() == "TODO")) or \
        (isinstance(v, (list, dict)) and len(v) == 0)


def material_labels(case_path):
    """Labels such as P1 / L2 used in literature notes or other materials (internal ids, not citations)."""
    pat = re.compile(r"(?m)^\s*(?:[-*]\s*)?(?:\*\*)?\[?([A-Z]{1,2}\d{1,2})\]?(?=[\s:：.,，(（*\]])")
    return {m.group(1) for p in Path(case_path).parent.rglob("*") if p.is_file() and p.suffix.lower() in (".md", ".txt")
            and p.stat().st_size < 2_000_000 for m in pat.finditer(p.read_text(encoding="utf-8", errors="ignore"))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default=os.environ.get("CASE_JSON") or "/input/case.json")
    ap.add_argument("--out", default=os.environ.get("OUT_DIR") or "/app/output")
    a = ap.parse_args()
    out, fails, warns = Path(a.out), [], []
    try:
        case, res = json.loads(Path(a.case).read_text(encoding="utf-8")), json.loads((out / "result.json").read_text(encoding="utf-8"))
    except Exception as e:
        print(f"FAIL: cannot read case.json or result.json: {e}")
        return 1
    cid = case.get("case_id") or case.get("caseId") or case.get("id")
    if cid is not None and str(res.get("case_id")) != str(cid):
        fails.append(f"case_id is {res.get('case_id')!r}, case.json says {cid!r}")
    fields = []
    for c in find_contracts(case):
        fields += [f for f in fields_of(c) if f[0] not in [x[0] for x in fields]]
    allowed = set(ALIASES)
    for f, desc in fields:
        if f in ("case_id", "caseId"):
            continue
        v = res.get(f)
        if f not in res or empty(v):
            fails.append(f"contract field missing, empty or TODO: {f}")
        elif "TODO" in json.dumps(v, ensure_ascii=False):
            warns.append(f"field {f} still contains 'TODO' text")
        if norm(f) in ("status", "状态"):
            allowed |= {w.lower() for w in re.findall(r"[A-Za-z]+", desc) if w.lower() in
                        ALIASES | {"incomplete", "done", "finished", "blocked", "draft", "pending"}}
        if re.search(r"路径|path|文件|\bfile", desc, re.I) and isinstance(v, str) and not (out / v).exists() \
                and not Path(v).exists():
            warns.append(f"field {f} asks for a path; {v[:40]!r} is not an existing file in the output dir")
        if re.search(r"表|table|映射|对照|mapping", desc, re.I) and isinstance(v, str) and len(v) < 80 and "|" not in v:
            warns.append(f"field {f} asks for a table; give it inline (list of objects or markdown table), plus the path")
    warns += [f"standard block '{k}' missing or empty" for k in
              ("needs_human_confirmation", "material_gaps", "source_map", "change_log", "artifacts") if empty(res.get(k))]
    status = str(res.get("status", "")).strip()
    if status.lower() not in allowed:
        fails.append(f"status is {status!r}: write exactly one word ({' / '.join(sorted(allowed))}); reasons go to status_reasons")
    if status.lower() not in ("complete", "completed", "success", "done", "finished") and empty(res.get("status_reasons")):
        fails.append("status is not complete but status_reasons is empty")
    arts = res.get("artifacts") if isinstance(res.get("artifacts"), list) else []
    paths = [x.get("path") if isinstance(x, dict) else x for x in arts]
    for p in paths:
        if isinstance(p, str) and p and not (out / p).exists() and not Path(p).exists():
            fails.append(f"artifact listed but not found: {p}")
    texts = [out / p for p in paths if isinstance(p, str) and p.endswith((".md", ".tex", ".txt")) and (out / p).exists()] \
        or sorted(out.glob("*.md"))
    main_md = next((t for t in texts if re.search(r"result|discussion|结果|讨论|draft|section", t.name, re.I)), texts[0] if texts else None)
    if main_md is None:
        fails.append("no main text (.md) found in the output directory")
    else:
        text = main_md.read_text(encoding="utf-8", errors="ignore")
        nhc = json.dumps(res.get("needs_human_confirmation", ""), ensure_ascii=False)
        labels = material_labels(a.case)
        for n, line in enumerate(text.splitlines(), 1):
            plain = PLACEHOLDER.sub("", line)
            if re.search(r"\{\{|\}\}|(?<![A-Za-z0-9])M\d+:L\d+|[TG]\d+!R\d+|facts(?:\.md)?\s*(?:第|line|L)\s*\d|底账第?\s*\d+\s*行", line):
                fails.append(f"{main_md.name} line {n}: template residue / internal reference: {line.strip()[:60]}")
            hit = [m.group(1) for m in re.finditer(r"(?<![A-Za-z0-9/])([A-Z]{1,2}\d{1,2})(?![A-Za-z0-9/])", plain)
                   if m.group(1) in labels]
            if hit:
                fails.append(f"{main_md.name} line {n}: internal label(s) {sorted(set(hit))} -> write author–year instead")
            if re.search(r"(?<![A-Za-z0-9/])[FC][1-9]\d?(?![A-Za-z0-9/])", plain):
                warns.append(f"{main_md.name} line {n}: looks like an internal F#/C# id: {line.strip()[:50]}")
            for m in OPEN_MARK.finditer(plain):
                if m.group(0) not in nhc:
                    fails.append(f"{main_md.name} line {n}: open marker '{m.group(0)}' not listed in needs_human_confirmation")
            if re.search(r"[一-鿿] {2,}[一-鿿]|[一-鿿]\s+[，。；、）]|\S {3,}\S", line):
                warns.append(f"{main_md.name} line {n}: gap that may hide a missing number: {line.strip()[:60]}")
        ph = PLACEHOLDER.findall(text)
        if ph and status.lower() in ("complete", "completed", "success", "done", "finished"):
            fails.append(f"status {status} but the text has {len(ph)} placeholder(s) such as {ph[0]}")

        bodies = [(x, re.sub(r"^(?:待确认|文献待补|待补文献)[:：]?", "", x.strip("[]"))) for x in ph]
        missing = [x for x, b in bodies if len(b) >= 3 and not any(b[i:i + 3] in nhc for i in range(len(b) - 2))]
        if missing:
            warns.append(f"{len(missing)} placeholder(s) not listed in needs_human_confirmation, e.g. {missing[0]}")
    print("\n".join(["WARN: " + w for w in warns] + ["FAIL: " + f for f in fails]) or "no warnings")
    print(f"{'FAIL' if fails else 'PASS'}: {len(fields)} contract field(s), status={status or '?'}, "
          f"{len(fails)} fail / {len(warns)} warn")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
