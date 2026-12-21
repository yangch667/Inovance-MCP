#!/usr/bin/env python3
"""Strict post-run check against the known-good home-PC evidence.
A passed simulator status alone is not enough; this checks the run record and exact PNG hashes.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True, help="the same tag passed to run_poc.py")
    args = ap.parse_args()
    expected = json.loads((ROOT / "reference" / "known_good_hashes.json").read_text(encoding="utf-8"))["hashes"]
    summary_path = ROOT / "artifacts" / f"repro-{args.tag}-summary.json"
    problems = []
    if not summary_path.is_file():
        print(f"NOT FOUND: {summary_path}")
        raise SystemExit(2)
    s = json.loads(summary_path.read_text(encoding="utf-8"))
    if s.get("rebuild") != {"widgets_created": 18, "events_created": 3, "screens_created": 1}:
        problems.append("unexpected rebuild counts")
    if s.get("patch") != {"dx": 800, "dy": 480, "widget_rows": 19}:
        problems.append("unexpected position patch record")
    if s.get("compile") != "compiled":
        problems.append("compile is not compiled")
    if s.get("simulator_status") != "passed" or s.get("reacted_count") != 4:
        problems.append("simulator not passed/reacted_count!=4")
    observed = s.get("hashes") or {}
    bad = []
    for name, want in expected.items():
        got = observed.get(name)
        if got != want:
            bad.append(name)
            print(f"HASH_MISMATCH {name}: expected {want} got {got}")
    if bad:
        problems.append(f"{len(bad)} screenshot hash mismatch(es); inspect the new images manually")
    # Independently hash files in this run directory to catch a stale/manipulated summary.
    tagdir = ROOT / "artifacts" / f"verify-{args.tag}"
    file_bad = []
    for name in expected:
        p = tagdir / name
        if not p.is_file() or sha256(p) != expected[name]:
            file_bad.append(name)
    if file_bad:
        problems.append(f"{len(file_bad)} current PNG files missing or not matching reference")
    print(json.dumps({
        "tag": args.tag,
        "summary": str(summary_path),
        "rebuild": s.get("rebuild"),
        "patch": s.get("patch"),
        "compile": s.get("compile"),
        "simulator_status": s.get("simulator_status"),
        "reacted_count": s.get("reacted_count"),
        "expected_png_count": len(expected),
        "observed_png_count": len(observed),
        "problems": problems,
    }, ensure_ascii=False, indent=2))
    if problems:
        print("RESULT: EVIDENCE_NOT_CONFIRMED - do not call the rerun a success yet; inspect the new screenshots and logs.")
        raise SystemExit(2)
    print("RESULT: KNOWN_GOOD_EVIDENCE_CONFIRMED - exact screenshot hashes match the previously verified home-PC run.")
    raise SystemExit(0)


if __name__ == "__main__":
    main()
