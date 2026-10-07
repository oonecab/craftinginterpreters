"""Lossless HTML prose extraction for the maintained Chinese translation.

Translation templates contain ordered §0§ placeholders. Markup, inline code,
numbering, images, and executable examples are supplied by the source HTML.
"""

import html
import hashlib
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser


SKIP = {"pre", "code", "script", "style", "kbd", "samp"}
BLOCK = {
    "html", "head", "body", "title", "article", "main", "header", "footer",
    "nav", "div", "section", "aside", "blockquote", "p", "h1", "h2", "h3",
    "h4", "h5", "h6", "ul", "ol", "li", "table", "thead", "tbody", "tfoot",
    "tr", "td", "th", "dl", "dt", "dd", "figure", "figcaption",
}
VOID = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr",
}
TAG = re.compile(r"<!--.*?-->|<![^>]*>|<(?:[^<>\"']|\"[^\"]*\"|'[^']*')*>", re.S)
ATTRIBUTE = re.compile(r"\b(title|alt)(\s*=\s*)([\"'])(.*?)\3", re.I | re.S)
MARKER = re.compile(r"§(\d+)§")
PROTECTED = re.compile(r"<(pre|code|script|style|kbd|samp)\b[^>]*>.*?</\1\s*>", re.I | re.S)
WHOLE = re.compile(
    r"<(?:code|kbd|samp)\b[^>]*>.*?</(?:code|kbd|samp)\s*>"
    r"|<small\b[^>]*>(?:[\dIVXLCDM\s.&;#xA-Fa-f]|&nbsp;|&thinsp;|&hairsp;)*</small>"
    r'|<span class="num">.*?</span>|<img\b[^>]*>|<span\b[^>]*>\s*</span>',
    re.I | re.S,
)


@dataclass
class Node:
    tag: str
    start: int
    openend: int
    endstart: int = 0
    end: int = 0
    children: list = field(default_factory=list)


class Tree(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.lines = [0]
        for line in source.splitlines(keepends=True):
            self.lines.append(self.lines[-1] + len(line))
        self.root = Node("root", 0, 0, len(source), len(source))
        self.stack = [self.root]
        self.feed(source)

    def position(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def add(self, node):
        self.stack[-1].children.append(node)

    def handle_starttag(self, tag, attrs):
        start = self.position()
        end = start + len(self.get_starttag_text())
        node = Node(tag, start, end, end, end)
        self.add(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        start = self.position()
        end = start + len(self.get_starttag_text())
        self.add(Node(tag, start, end, end, end))

    def handle_endtag(self, tag):
        start = self.position()
        end = self.source.index(">", start) + 1
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                node = self.stack[index]
                node.endstart, node.end = start, end
                del self.stack[index:]
                return

    def text(self, length, tag="#text"):
        start = self.position()
        self.add(Node(tag, start, start, start + length, start + length))

    def handle_data(self, data):
        self.text(len(data))

    def handle_entityref(self, name):
        start = self.position()
        suffix = int(self.source[start + len(name) + 1:start + len(name) + 2] == ";")
        self.text(len(name) + 1 + suffix)

    def handle_charref(self, name):
        start = self.position()
        suffix = int(self.source[start + len(name) + 2:start + len(name) + 3] == ";")
        self.text(len(name) + 2 + suffix)

    def handle_comment(self, data):
        self.text(len(data) + 7, "#comment")

    def handle_decl(self, declaration):
        self.text(len(declaration) + 3, "#comment")


def collect_units(source):
    """Return disjoint prose fragments with their exact offsets."""
    units = []

    def boundary(node):
        return (node.tag in BLOCK | {"pre", "script", "style", "#comment"}
                or any(boundary(child) for child in node.children))

    def walk(node):
        if node.tag in SKIP | {"#comment"}:
            return
        run = []

        def flush():
            if not run:
                return
            start, end = run[0].start, run[-1].end
            raw = source[start:end]
            start += len(raw) - len(raw.lstrip())
            end -= len(raw) - len(raw.rstrip())
            raw = source[start:end]
            visible = html.unescape(TAG.sub("", PROTECTED.sub("", raw))).strip()
            if re.search(r"[A-Za-z\u3400-\u9fff]", visible):
                units.append((start, end, raw))
            run.clear()

        for child in node.children:
            if boundary(child):
                flush()
                walk(child)
            else:
                run.append(child)
        flush()

    walk(Tree(source).root)
    return units


def collect_attributes(source):
    attributes = []

    def walk(node):
        if node.tag in SKIP | {"#comment"}:
            return
        if node.tag != "root":
            for match in ATTRIBUTE.finditer(source[node.start:node.openend]):
                attributes.append((node.start + match.start(4),
                                   node.start + match.end(4), node.tag,
                                   match[1].lower(), html.unescape(match[4])))
        for child in node.children:
            walk(child)

    walk(Tree(source).root)
    return attributes


def outline(fragment):
    tokens = []

    def marker(match):
        tokens.append(match[0])
        return f"§{len(tokens) - 1}§"

    template = re.sub(WHOLE.pattern + "|" + TAG.pattern, marker, fragment, flags=re.S | re.I)
    return html.unescape(re.sub(r"[\r\n\t]+", " ", template)), tokens


def normalized(value):
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def code_fragments(source):
    fragments = []

    def walk(node):
        if node.tag in {"pre", "code", "kbd", "samp"}:
            fragments.append((node.tag, source[node.start:node.end]))
        for child in node.children:
            walk(child)

    walk(Tree(source).root)
    return fragments


def code_digest(source):
    serialized = json.dumps(code_fragments(source), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def render(tokens, template):
    markers = [int(match[1]) for match in MARKER.finditer(template)]
    if markers != list(range(len(tokens))):
        raise ValueError(f"Placeholders must occur once in order: {markers}; expected {len(tokens)}")
    parts = MARKER.split(template)
    return "".join(tokens[int(part)] if index % 2 else html.escape(part, quote=False)
                   for index, part in enumerate(parts))


def export_translation(page, english, chinese, revision):
    if code_fragments(english) != code_fragments(chinese):
        raise ValueError(f"{page}: Chinese HTML changed code examples")
    en_units, zh_units = collect_units(english), collect_units(chinese)
    if len(en_units) != len(zh_units):
        raise ValueError(f"{page}: English/Chinese prose counts differ")
    units = []
    for index, (en, zh) in enumerate(zip(en_units, zh_units)):
        source, tokens = outline(en[2])
        translation, translated_tokens = outline(zh[2])
        if len(tokens) != len(translated_tokens):
            raise ValueError(f"{page}: unit {index} markup differs")
        render(tokens, translation)
        for original, translated in zip(tokens, translated_tokens):
            if re.match(r"<(?:code|kbd|samp)\b", original, re.I) and original != translated:
                raise ValueError(f"{page}: unit {index} changed inline code")
        units.append({"source": source, "translation": translation, "placeholders": tokens})
    en_attrs, zh_attrs = collect_attributes(english), collect_attributes(chinese)
    if len(en_attrs) != len(zh_attrs):
        raise ValueError(f"{page}: attribute counts differ")
    attributes = []
    for en, zh in zip(en_attrs, zh_attrs):
        if en[2:4] != zh[2:4]:
            raise ValueError(f"{page}: label markup differs")
        attributes.append({"tag": en[2], "attribute": en[3], "source": en[4], "translation": zh[4]})
    return {"version": 1, "page": page, "source_revision": revision,
            "code_sha256": code_digest(english),
            "units": units, "attributes": attributes}


def translate_page(page, english, shell, record, full_english=True):
    if code_digest(shell) != record["code_sha256"]:
        raise ValueError(f"{page}: code examples changed; review the translation source")
    if full_english and code_digest(english) != record["code_sha256"]:
        raise ValueError(f"{page}: English code examples changed; review the translation source")
    en_units, shell_units = collect_units(english), collect_units(shell)
    if len(record["units"]) != len(en_units) or len(en_units) != len(shell_units):
        raise ValueError(f"{page}: prose count changed; update the translation source")
    edits = []
    for index, (expected, en, current) in enumerate(zip(record["units"], en_units, shell_units)):
        if not normalized(expected["translation"]):
            raise ValueError(f"{page}: unit {index} has an empty translation")
        source, tokens = outline(en[2])
        _, shell_tokens = outline(current[2])
        if normalized(source) != normalized(expected["source"]):
            raise ValueError(f"{page}: English unit {index} changed; update its translation\n"
                             f"Expected: {expected['source']}\nActual: {source}")
        if len(tokens) != len(expected["placeholders"]) or len(tokens) != len(shell_tokens):
            raise ValueError(f"{page}: unit {index} markup changed")
        if full_english:
            for old, new in zip(expected["placeholders"], tokens):
                if re.match(r"<(?:code|kbd|samp)\b", old, re.I) and old != new:
                    raise ValueError(f"{page}: unit {index} inline code changed; review the translation")
        edits.append((current[0], current[1], render(shell_tokens, expected["translation"])))
    for start, end, value in reversed(edits):
        shell = shell[:start] + value + shell[end:]
    en_attrs, shell_attrs = collect_attributes(english), collect_attributes(shell)
    if len(record["attributes"]) != len(en_attrs) or len(en_attrs) != len(shell_attrs):
        raise ValueError(f"{page}: label count changed")
    edits = []
    for index, (expected, en, current) in enumerate(zip(record["attributes"], en_attrs, shell_attrs)):
        if ((expected["tag"], expected["attribute"], expected["source"]) != en[2:]
                or en[2:4] != current[2:4]):
            raise ValueError(f"{page}: English label {index} changed; review the translation")
        edits.append((current[0], current[1], html.escape(expected["translation"], quote=True)))
    for start, end, value in reversed(edits):
        shell = shell[:start] + value + shell[end:]
    return shell
