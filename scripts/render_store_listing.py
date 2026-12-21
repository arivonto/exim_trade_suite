#!/usr/bin/env python3
"""Build the app description from the Pack README (maintainer tool, not shipped)."""
from argparse import ArgumentParser
from pathlib import Path
import re
from markdown_it import MarkdownIt

def render(module):
    source = (module / "README.md").read_text(encoding="utf-8")
    marker = "<!-- github-only -->"
    source, separator, appendix = source.partition(marker)
    if not separator or marker in appendix or not appendix.strip():
        raise ValueError("Expected one GitHub-only appendix after the listing.")
    parser = MarkdownIt("commonmark", {"html": False}).enable("table")
    tokens = parser.parse(source)
    for item in tokens:
        for token in item.children or []:
            if token.type == "link_open":
                raise ValueError("Listing links are kept out of generated HTML.")
            if token.type == "image":
                source = token.attrGet("src") or ""
                if not re.fullmatch(r"static/description/[a-z_]+\.png", source):
                    raise ValueError(f"Invalid module-local listing asset: {source}")
                if not (module / source).is_file():
                    raise FileNotFoundError(source)
                token.attrSet("src", Path(source).name)
                token.attrSet("class", "img-fluid rounded border")
                token.attrSet("style", "display:block;width:100%;height:auto;max-width:100%;")
    html = parser.renderer.render(tokens, parser.options, {})
    html = (html.replace("<h1>", '<h1 style="font-weight:800;letter-spacing:-.02em;margin-bottom:12px;">')
         .replace("<h2>", '<h2 style="color:#006b5d;font-weight:750;margin-top:42px;padding-top:16px;border-top:1px solid #d8e4ed;">')
         .replace("<h3>", '<h3 style="font-weight:700;margin-top:22px;">')
         .replace("<table>", '<table class="table table-bordered" style="width:100%;">'))
    return ('<!-- Generated from the Pack README. Edit README.md, then rebuild. -->\n'
        '<section class="container py-4" style="max-width:1040px;color:#18283b;line-height:1.6;">\n'
        + html + '</section>\n')

if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("module", type=Path)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    rendered = render(args.module)
    target = args.module / "static/description/index.html"
    if args.check:
        if target.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Listing HTML is out of sync with the Pack README.")
    else:
        target.write_text(rendered, encoding="utf-8")
