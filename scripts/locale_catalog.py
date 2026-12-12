"""Export or update the bot's embedded JSON translation catalogue.

The bot keeps its single-file deployment: translators work on exported JSON
and this tool replaces only the embedded catalogue assignment when importing.
"""

import argparse
import ast
import base64
import json
from pathlib import Path
import re
import zlib

BOT = Path(__file__).resolve().parents[1] / "bot.py"
MARKER = re.compile(r'_COMPRESSED_TRANSLATIONS = \(.*?\)  # I18N_CATALOG', re.S)
STRUCTURE = re.compile(r'<[^>\n]{1,40}>|\{\d+[^}]*\}')


def read_catalog(source):
    """Decode the current catalogue without importing the bot or reading its environment."""
    node = next(x for x in ast.parse(source).body if isinstance(x, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "_COMPRESSED_TRANSLATIONS" for t in x.targets))
    return json.loads(zlib.decompress(base64.b85decode(ast.literal_eval(node.value))))


def source_templates(source):
    """Extract original wording keyed by the IDs used by the presentation layer."""
    defaults = {}
    tree = ast.parse(source)
    label_sources = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
            continue
        name = node.targets[0].id
        value = node.value
        if name in {"CONTENT_TYPE_LABELS", "ROLE_LABELS", "POST_STATUS_LABELS", "TARGET_STATUS_LABELS"}:
            if isinstance(value, ast.Dict):
                label_sources[name] = ast.literal_eval(value)
            elif isinstance(value, ast.Call) and getattr(value.func, "id", None) == "LocalizedLabels":
                defaults.update({key: label_sources[name][label] for label, key in ast.literal_eval(value.args[1]).items()})
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call) or not isinstance(n.func, ast.Name):
            continue
        offset = {"tr": 0, "tr_for": 1}.get(n.func.id)
        if offset is None or len(n.args) <= offset + 1:
            continue
        key, template = n.args[offset:offset + 2]
        if isinstance(key, ast.Constant) and isinstance(template, ast.Constant):
            defaults[key.value] = template.value
    return defaults


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("export", "import"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    source = BOT.read_text(encoding="utf-8")
    previous = read_catalog(source)
    defaults = source_templates(source)
    if args.mode == "export":
        args.path.write_text(json.dumps({"source": defaults, "translations": previous},
                                        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return
    incoming = json.loads(args.path.read_text(encoding="utf-8"))["translations"]
    if incoming.keys() != previous.keys():
        parser.error("language codes must match the existing catalogue")
    for lang, messages in incoming.items():
        if messages.keys() != previous[lang].keys():
            parser.error(f"message IDs must match the existing catalogue for {lang}")
        for key, value in messages.items():
            baseline = defaults.get(key, previous[lang][key])
            if not isinstance(value, str) or not value.strip() or STRUCTURE.findall(value) != STRUCTURE.findall(baseline):
                parser.error(f"{lang}/{key} has empty text or changed HTML tags/placeholders")
    data = json.dumps(incoming, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    encoded = base64.b85encode(zlib.compress(data, 9)).decode("ascii")
    replacement = ("_COMPRESSED_TRANSLATIONS = (\n"
                   + "".join(f'    "{encoded[i:i+110]}"\n' for i in range(0, len(encoded), 110))
                   + ")  # I18N_CATALOG")
    result, count = MARKER.subn(lambda _: replacement, source)
    if count != 1:
        parser.error("embedded catalogue marker not found")
    newline = "\r\n" if b"\r\n" in BOT.read_bytes() else "\n"
    BOT.write_bytes(result.replace("\n", newline).encode("utf-8"))


if __name__ == "__main__":
    main()
