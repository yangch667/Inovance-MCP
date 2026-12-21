#!/usr/bin/env python3
r"""Read-only sync check: hmiproj DevXml/*.xml against InoProShop exported symbol XML
and the project's AC800TagsAccess tags.

Usage:
  <kit>\.venv\Scripts\python.exe <kit>\scripts\check_symbol_sync.py <project_dir_or.hmiproj>
      [--export-xml <InoProShop exported .Device.Application.xml>] [--json]

This script never writes the project or any XML. It only reports facts:
  * whether DevXml\<n>.xml exists and matches the external export (sha256);
  * whether every Address-based AC800TagsAccess tag resolves to a symbol node;
  * a summary of symbol count, tags with empty Comment, and LabelTagSetting metadata.
Exit codes: 0 = all checks pass, 1 = problems found, 2 = bad input/usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {"s": "http://www.3s-software.com/schemas/Symbolconfiguration.xsd"}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_xml(path: Path) -> ET.Element:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    return ET.fromstring(raw)


def _collect_symbols(root: ET.Element) -> dict[str, dict]:
    symbols: dict[str, dict] = {}
    nodelist = root.find("s:NodeList", NS)
    if nodelist is None:
        return symbols

    def walk(el: ET.Element, prefix: str) -> None:
        for ch in el.findall("s:Node", NS):
            name = ch.get("name")
            if not name:
                continue
            full = prefix + "." + name if prefix else name
            if ch.get("type") or ch.get("access"):
                symbols[full] = {
                    "type": ch.get("type"),
                    "access": ch.get("access"),
                    "directaddress": ch.get("directaddress"),
                }
            walk(ch, full)

    walk(nodelist, "")
    return symbols


def _open_project_db(project_dir: Path):
    """Open a read-only sqlite snapshot through itpeasy's codec (no writes)."""
    hmiproj = next(project_dir.glob("*.hmiproj"), None)
    if hmiproj is None:
        raise FileNotFoundError(f"no .hmiproj under {project_dir}")
    try:
        from itpeasy.backend.file.codec import NativeSqliteCodec
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(
            "itpeasy is not importable; run with the kit's .venv python"
        ) from exc
    codec = NativeSqliteCodec()
    return codec.open_working_db(str(hmiproj), write=False)


def check(project_dir: Path, export_xml: Path | None = None) -> dict:
    report: dict = {"ok": False, "project_dir": str(project_dir), "problems": [], "warnings": []}
    devxml_dir = project_dir / "DevXml"
    dev_files = sorted(devxml_dir.glob("*.xml")) if devxml_dir.is_dir() else []
    if not dev_files:
        report["problems"].append("no DevXml/*.xml in project directory")
        return report
    report["devxml_files"] = []
    dev_symbols: dict[str, dict] = {}
    for f in dev_files:
        info = {"path": str(f), "size": f.stat().st_size, "sha256": _sha256(f)}
        try:
            syms = _collect_symbols(_parse_xml(f))
            info["symbols"] = len(syms)
            dev_symbols.update(syms)
        except Exception as exc:
            info["parse_error"] = str(exc)
            report["problems"].append(f"cannot parse {f.name}: {exc}")
        report["devxml_files"].append(info)
    report["devxml_symbol_count"] = len(dev_symbols)

    with _open_project_db(project_dir) as con:
        con.execute("PRAGMA query_only = ON")
        have_tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        tags = []
        if "Tags" in have_tables:
            cols = [r[1] for r in con.execute("PRAGMA table_info(Tags)")]
            wanted = [c for c in ("Id", "Name", "ConnectionId", "DataType", "Address", "Driver", "GroupId", "Comment") if c in cols]
            rows = con.execute("SELECT " + ",".join(wanted) + " FROM Tags WHERE Name NOT LIKE '<%' ORDER BY Id").fetchall()
            tags = [dict(zip(wanted, r)) for r in rows]
        report["tags_total"] = len(tags)
        empty_comment = [t["Name"] for t in tags if not str(t.get("Comment") or "").strip()]
        if empty_comment:
            report["warnings"].append(f"{len(empty_comment)} tag(s) have empty Comment")
        report["tags_empty_comment"] = empty_comment

        ac800 = [t for t in tags if str(t.get("Driver") or "") == "AC800TagsAccess" and str(t.get("Address") or "").strip()]
        report["ac800_tags"] = len(ac800)
        missing = []
        for t in ac800:
            full = str(t.get("Name") or "")
            addr = str(t.get("Address") or "").strip()
            if not full.startswith("Application."):
                full_check = "Application." + full
            else:
                full_check = full
            node = dev_symbols.get(full_check)
            if node is None or addr not in full_check.split("."):
                missing.append({"tag": full, "address": addr})
        report["missing_symbols"] = missing
        if missing:
            report["problems"].append(
                f"{len(missing)} AC800TagsAccess tag(s) have no matching symbol in DevXml "
                "(re-export GVL from InoProShop with GVL_HMI checked, then import in InoTouchPad and sync)"
            )

        lts = None
        if "LabelTagSetting" in have_tables:
            cols = [r[1] for r in con.execute("PRAGMA table_info(LabelTagSetting)")]
            wanted = [c for c in ("Name", "TargetPath", "TimeStamp", "GroupId", "AutoSync") if c in cols]
            rows = con.execute("SELECT " + ",".join(wanted) + " FROM LabelTagSetting").fetchall()
            lts = [dict(zip(wanted, r)) for r in rows]
        report["label_tag_settings"] = lts

    ext = export_xml
    if ext is None:
        settings = report.get("label_tag_settings") or []
        candidates = [s.get("TargetPath") for s in settings if s.get("TargetPath")]
        if candidates:
            ext = Path(str(candidates[0]))
    if ext is None:
        report["warnings"].append("no external export path (pass --export-xml); only project DevXml was inspected")
    else:
        ext = Path(ext)
        if not ext.is_file():
            report["warnings"].append(f"external export not found: {ext}")
        else:
            ext_info = {"path": str(ext), "size": ext.stat().st_size, "sha256": _sha256(ext)}
            try:
                ext_symbols = _collect_symbols(_parse_xml(ext))
                ext_info["symbols"] = len(ext_symbols)
            except Exception as exc:
                ext_symbols = {}
                report["problems"].append(f"cannot parse external export: {exc}")
            report["export_xml"] = ext_info
            dev_hash = report["devxml_files"][0]["sha256"] if report.get("devxml_files") else None
            same_hash = bool(dev_hash and dev_hash == ext_info["sha256"])
            report["devxml_matches_export_hash"] = same_hash
            if not same_hash:
                report["problems"].append("DevXml/*.xml hash differs from external export XML (InoTouchPad import/sync not done or stale)")
            missing_in_dev = sorted(set(ext_symbols) - set(dev_symbols))
            if missing_in_dev:
                report["problems"].append(f"{len(missing_in_dev)} exported symbol(s) missing from project DevXml")
            report["missing_in_devxml"] = missing_in_dev

    report["ok"] = not report["problems"]
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("project", help="project directory or .hmiproj path")
    ap.add_argument("--export-xml", help="external InoProShop exported symbol XML (default: LabelTagSetting.TargetPath)")
    ap.add_argument("--json", action="store_true", help="print only the JSON report")
    args = ap.parse_args(argv)
    p = Path(args.project)
    if p.is_file() and p.suffix.lower() == ".hmiproj":
        project_dir = p.parent
    else:
        project_dir = p
    if not project_dir.is_dir():
        print(f"project directory not found: {project_dir}", file=sys.stderr)
        return 2
    try:
        report = check(project_dir, Path(args.export_xml) if args.export_xml else None)
    except Exception as exc:
        print(f"check failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not args.json:
        print("RESULT:", "OK" if report["ok"] else "PROBLEMS", file=sys.stderr)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())