#!/usr/bin/env python3
"""Package only Exim Odoo add-on source; never include local runtime data."""
from argparse import ArgumentParser
from ast import literal_eval, parse
from pathlib import Path
from stat import S_IFREG
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent.parent
MODULES = ("exim_quote_review", "exim_buyer_intake", "exim_export_operations", "exim_structured_costing", "exim_export_order", "exim_workspace_ui", "exim_export_suite")
SOURCE_DIRS = {"controllers", "data", "demo", "doc", "models", "security", "static", "tests", "views", "report"}
SOURCE_SUFFIXES = {".csv", ".css", ".html", ".js", ".md", ".png", ".py", ".rst", ".scss", ".xml"}

def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New .zip file to create")
    parser.add_argument("--include-buyer-crm", action="store_true", help="Include the optional Buyer CRM add-on in QA packages.")
    parser.add_argument("--include-trade-documents", action="store_true", help="Include the optional Trade Documents add-on in QA packages.")
    parser.add_argument("--include-freight-desk", action="store_true", help="Include the optional Freight Forwarder Desk in QA packages.")
    parser.add_argument("--include-customs-readiness", action="store_true", help="Include Customs Readiness and its Trade Documents dependency in QA packages.")
    parser.add_argument("--include-import-desk", action="store_true", help="Include the optional Import Desk in QA packages.")
    parser.add_argument("--include-coretax-readiness", action="store_true", help="Include the optional Coretax Readiness add-on.")
    parser.add_argument("--include-approver-coverage", action="store_true", help="Include the optional Approver Coverage add-on.")
    parser.add_argument("--include-buyer-portal", action="store_true", help="Include the optional Buyer Portal and its Trade Documents dependency.")
    parser.add_argument("--include-export-margin", action="store_true", help="Include the optional Export Margin Report in QA packages.")
    parser.add_argument("--include-import-resale", action="store_true", help="Include Import Resale Margin and Import Desk.")
    parser.add_argument("--include-idr-exchange", action="store_true", help="Include IDR Exchange and Indonesian tax worksheet.")
    parser.add_argument("--full-suite", action="store_true", help="Include all Exim add-ons and the dependency-only installer.")
    args = parser.parse_args()
    out = args.output
    if out.suffix != ".zip" or not out.parent.is_dir():
        parser.error("Choose a .zip file in an existing directory.")
    entries = []
    modules = MODULES + (("exim_buyer_crm",) if args.include_buyer_crm else ())
    modules += (("exim_trade_documents",) if args.include_trade_documents or args.include_customs_readiness or args.include_buyer_portal else ())
    modules += (("exim_freight_desk",) if args.include_freight_desk else ())
    modules += (("exim_customs_readiness",) if args.include_customs_readiness else ())
    modules += (("exim_import_desk",) if args.include_import_desk or args.include_import_resale else ())
    modules += (("exim_coretax_readiness",) if args.include_coretax_readiness else ())
    modules += (("exim_approver_coverage",) if args.include_approver_coverage else ())
    modules += (("exim_buyer_portal",) if args.include_buyer_portal else ())
    modules += (("exim_export_margin",) if args.include_export_margin else ())
    modules += (("exim_import_resale_margin",) if args.include_import_resale else ())
    modules += (("exim_idr_exchange",) if args.include_idr_exchange else ())
    if args.full_suite:
        addon_root = ROOT / "addons" if (ROOT / "addons").is_dir() else ROOT
        manifests = {path.parent.name: literal_eval(path.read_text()) for path in addon_root.glob("exim_*/__manifest__.py")}
        seen, visiting = set(), set()
        def visit(name):
            if name in visiting:
                parser.error(f"Dependency cycle at {name}")
            if name in seen:
                return
            if name not in manifests:
                parser.error(f"Missing EXIM dependency: {name}")
            visiting.add(name)
            for dep in manifests[name]["depends"]:
                if dep.startswith("exim_"):
                    visit(dep)
            visiting.remove(name)
            seen.add(name)
        visit("exim_trade_suite_full")
        if seen != set(manifests):
            parser.error(f"Unexpected add-ons outside the Pack: {sorted(set(manifests) - seen)}")
        modules = tuple(sorted(seen))
    for module in modules:
        folder = (ROOT / "addons" if (ROOT / "addons").is_dir() else ROOT) / module
        if folder.is_symlink():
            parser.error(f"Path must not be a symlink: {folder}")
        manifest = literal_eval((folder / "__manifest__.py").read_text())
        for path in manifest.get("data", []) + manifest.get("demo", []) + manifest.get("images", []):
            if not (folder / path).is_file():
                parser.error(f"Missing manifest resource: {module}/{path}")
        for source in sorted(folder.rglob("*")):
            rel = source.relative_to(folder)
            if any(part.startswith(".") or part == "__pycache__" for part in rel.parts):
                continue
            if source.is_symlink():
                parser.error(f"Symlink excluded: {module}/{rel}")
            if not source.is_file() or (source.suffix not in SOURCE_SUFFIXES and source.name not in {"LICENSE", "COPYING"}):
                continue
            if len(rel.parts) == 1 and rel.name not in {"__init__.py", "__manifest__.py", "README.md", "LICENSE", "COPYING"}:
                continue
            if len(rel.parts) > 1 and rel.parts[0] not in SOURCE_DIRS:
                continue
            content = source.read_bytes()
            if source.suffix == ".py":
                parse(content, filename=f"{module}/{rel}")
            if source.suffix == ".xml":
                ElementTree.fromstring(content)
            entries.append((f"{module}/{rel.as_posix()}", content))
        print(f"{module}: {manifest['version']}")
    with ZipFile(out, mode="x", compression=ZIP_DEFLATED) as bundle:
        for entry, content in entries:
            meta = ZipInfo(entry, date_time=(2026, 12, 20, 0, 0, 0))
            meta.create_system = 3
            meta.external_attr = (S_IFREG | 0o644) << 16
            bundle.writestr(meta, content, compress_type=ZIP_DEFLATED)
    print(f"Packaged {len(entries)} source files. Installation and release QA are separate.")

if __name__ == "__main__":
    main()
