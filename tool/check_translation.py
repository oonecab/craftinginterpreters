"""Read-only checks of translation sources, generated pages, and known errors."""

import csv
import json
import re
from pathlib import Path

from generate_language_data import PREFIX, ROOT, Structure, install_resources, mirror_document, snapshot
from translation import code_fragments, render, translate_page


# These are diagnostic pairs, not automatic replacements. Polysemous words
# such as assign/case/union require a human to check the surrounding sentence.
ERRORS = [
    (r"\bcheck\b", r"支票", "check should mean a check here"),
    (r"\btable\b", r"桌子", "table should mean a data table here"),
    (r"\bdivision\b", r"部门", "division should mean arithmetic division"),
    (r"\bDouble\b", r"双人间", "Double is the Java type"),
    (r"\bref(?:erence)?\s+count", r"裁判计数", "reference counting"),
    (r"\bpasses?\b", r"通行证", "an analysis/compiler pass"),
    (r"\bcaller\b", r"来电者", "caller means the calling code"),
    (r"\bcasting\b", r"选角", "casting means type conversion"),
    (r"\bnative\s+functions?\b", r"本机函数|本地函数", "use the agreed native-function term"),
    (r"\bload\s+factor\b", r"负载系数", "load factor"),
    (r"\blive\s+(?:memory|objects?|set)\b", r"实时内存|活动内存|实时集|活动对象", "live means still reachable"),
    (r"\bstack\s+effects?\b", r"栈效果", "stack effect"),
    (r"\bsingle.pass\b", r"单通道编译器|单通编译器", "single-pass compiler"),
    (r"\bgrammar\b", r"文法文法", "syntactic grammar"),
    (r"\bAppendix\b", r"附录一|附录二", "use Roman appendix numbering"),
    (r".*", r"在(?:运行|编译)时(?:处(?!理|于)|时(?!间))|语句.?State|字节码块代码|字节码块的字节码", "wording or untranslated fragment"),
]


def check(root=ROOT):
    errors = []
    records = sorted((root / "translation" / "zh-CN").glob("*.json"))
    site = root / "site"
    expected_pages = {path.stem for path in records}
    if expected_pages != {path.stem for path in site.glob("*.html")}:
        errors.append("HTML pages and translation sources differ")
    if expected_pages != {path.stem for path in (site / "language-data").glob("*.js")}:
        errors.append("Language data and translation sources differ")
    with (root / "translation" / "glossary.csv").open(encoding="utf-8", newline="") as source:
        glossary = list(csv.DictReader(source))
    if not glossary or any(not row["English"] or not row["Chinese"] or not row["Context"] for row in glossary):
        errors.append("Invalid glossary")
    total_units = total_code = 0
    for path in records:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if record["version"] != 1 or record["page"] != path.stem + ".html":
                raise ValueError("Invalid page identity/schema")
            page = site / record["page"]
            source = page.read_text(encoding="utf-8")
            data_source = (site / "language-data" / (path.stem + ".js")).read_text(encoding="utf-8")
            if not data_source.startswith(PREFIX):
                raise ValueError("Invalid language-data prefix")
            versions = json.loads(data_source[len(PREFIX):].rstrip().removesuffix(";"))
            for index, unit in enumerate(record["units"]):
                render(unit["placeholders"], unit["source"])
                render(unit["placeholders"], unit["translation"])
                english = re.sub(r"§\d+§", "", unit["source"])
                for en, zh, reason in ERRORS:
                    if re.search(en, english, re.I | re.S) and re.search(zh, unit["translation"]):
                        errors.append(f"{path.name} unit {index}: {reason}")
            expected = translate_page(page.name, mirror_document(versions["en"]), source, record, False)
            expected = install_resources(expected, page)
            if source != expected:
                errors.append(f"{page.name}: generated HTML is stale")
            if snapshot(source) != versions["zh"]:
                errors.append(f"{page.name}: Chinese language data is stale")
            if Structure(versions["en"]["body"]).tags != Structure(versions["zh"]["body"]).tags:
                errors.append(f"{page.name}: the language structures differ")
            total_units += len(record["units"])
            total_code += len(code_fragments(source))
        except (ValueError, KeyError, OSError) as error:
            errors.append(f"{path.name}: {error}")
    if errors:
        raise ValueError("\n".join(errors))
    print(f"Checked {len(records)} pages, {total_units} prose units, "
          f"{total_code} protected code fragments, and {len(glossary)} glossary entries.")


if __name__ == "__main__":
    check()
