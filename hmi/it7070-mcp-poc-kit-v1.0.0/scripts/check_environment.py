#!/usr/bin/env python3
"""Preflight for the IT7070 MCP PoC kit. Read-only outside <kit>/logs."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"
WHEEL = ROOT / "dist" / "itpeasy-0.7.9+guardrails.20261221-py3-none-any.whl"
EXPECTED_WHEEL_SHA = "a93a62dc34901c8b8814c748d0d3b85a40134b5d638623959c63913b8bcbdf14"
EXPECTED_ITP = "V1R8C01SPC0Beta"
MODEL = "IT7070E"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def registry_entries():
    out = []
    if os.name != "nt":
        return out
    import winreg
    bases = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, base in bases:
        try:
            key = winreg.OpenKey(hive, base)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    name = winreg.EnumKey(key, i)
                    with winreg.OpenKey(key, name) as sub:
                        vals = {}
                        for v in ("DisplayName", "DisplayVersion", "InstallLocation", "UninstallString"):
                            try:
                                vals[v] = winreg.QueryValueEx(sub, v)[0]
                            except OSError:
                                vals[v] = ""
                        if "itouchpad" in str(vals.get("DisplayName", "")).lower():
                            out.append(vals)
                except OSError:
                    pass
    return out


def find_itp(explicit=None):
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    env_dir = os.environ.get("ITP_HOME")
    if env_dir:
        p = Path(env_dir)
        candidates.append(p if p.suffix.lower() == ".exe" else p / "InoTouchPad.exe")
    entries = registry_entries()
    for e in entries:
        u = str(e.get("UninstallString", "")).strip().strip('"')
        if u:
            txt = u.split()[0].strip('"')
            candidates.append(Path(txt).parent / "InoTouchPad.exe")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "Inovance Control" / "InoTouchPad" / "InoTouchPad.exe")
    for c in candidates:
        if c.is_file():
            return c.resolve(), entries
    return None, entries


def summarize_doctor(doc: dict):
    itp = doc.get("itp") if isinstance(doc.get("itp"), dict) else {}
    prof = itp.get("profile") if isinstance(itp.get("profile"), dict) else {}
    fb = doc.get("file_backend") if isinstance(doc.get("file_backend"), dict) else {}
    return {
        "ok": doc.get("ok"),
        "detected_version": itp.get("detected_version"),
        "profile_status": prof.get("status"),
        "profile_error": prof.get("error") or itp.get("error"),
        "file_backend_ready": fb.get("ready"),
    }


def main():
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--itp-exe", default=None, help="Explicit path to InoTouchPad.exe if it is not in the default location")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    out = {
        "kit_root": str(ROOT),
        "python_running_check": sys.executable,
        "python_version": sys.version.split()[0],
        "platform": platform_name(),
        "wheel_sha_ok": WHEEL.is_file() and sha256(WHEEL) == EXPECTED_WHEEL_SHA,
        "venv_exists": VENV_PY.is_file(),
        "itpeasy_in_venv": False,
        "itp_exe": None,
        "itp_display_version": None,
        "itp_version_matches_verified": False,
        "device_catalog": None,
        "device_catalog_has_IT7070E": False,
        "doctor": None,
    }
    if VENV_PY.is_file():
        p = subprocess.run([str(VENV_PY), "-c", "import importlib.metadata as m; print(m.version('itpeasy'))"], capture_output=True, text=True, timeout=30)
        out["itpeasy_in_venv"] = p.returncode == 0
        out["itpeasy_in_venv_output"] = (p.stdout or p.stderr).strip()[:200]

    exe, entries = find_itp(args.itp_exe)
    reg_versions = sorted({str(e.get("DisplayVersion", "")) for e in entries if e.get("DisplayVersion")})
    out["registry_display_versions"] = reg_versions
    out["registry_entries"] = entries[:3]
    out["itp_exe"] = str(exe) if exe else None
    out["itp_display_version"] = reg_versions[0] if len(reg_versions) == 1 else (reg_versions[0] if reg_versions else None)
    if exe:
        cat = exe.parent / "UnifiedDevices" / "PhysicalDevices" / "deviceType.xml"
        out["device_catalog"] = str(cat) if cat.is_file() else None
        if cat.is_file():
            text = cat.read_text(encoding="utf-8-sig", errors="ignore")
            models = re.findall(r"<DeviceTypeName>\s*([^<\s]+)\s*</DeviceTypeName>", text)
            out["device_catalog_model_count"] = len(models)
            out["device_catalog_has_IT7070E"] = MODEL in models
            out["device_catalog_models_near_IT7070"] = sorted({m for m in models if m.startswith("IT7070")})

    # Use the bundled wheel in the kit-local .venv if it is already bootstrapped.
    if out["itpeasy_in_venv"] and exe:
        env = os.environ.copy()
        env["ITP_DATA_DIR"] = str(ROOT / "itpeasy-data")
        env["PYTHONUTF8"] = "1"
        try:
            p = subprocess.run([str(VENV_PY), "-m", "itpeasy", "doctor", "--json"], cwd=str(ROOT), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            (ROOT / "logs").mkdir(exist_ok=True)
            (ROOT / "logs" / "check-environment-doctor.stdout.txt").write_text(p.stdout or "", encoding="utf-8")
            (ROOT / "logs" / "check-environment-doctor.stderr.txt").write_text(p.stderr or "", encoding="utf-8")
            start = (p.stdout or "").find("{")
            if start >= 0:
                try:
                    doc = json.loads(p.stdout[start:])
                    out["doctor"] = summarize_doctor(doc)
                except Exception as e:
                    out["doctor"] = {"parse_error": str(e), "returncode": p.returncode}
            else:
                out["doctor"] = {"returncode": p.returncode, "parse_error": "no JSON on stdout"}
        except Exception as e:
            out["doctor"] = {"error": str(e)}

    doc = out.get("doctor") or {}
    effective_version = doc.get("detected_version") or out.get("itp_display_version")
    out["itp_display_version"] = effective_version
    out["itp_version_matches_verified"] = str(effective_version or "").casefold() == EXPECTED_ITP.casefold()
    out["ready_for_poc"] = bool(
        os.name == "nt"
        and sys.version_info >= (3, 11)
        and out["wheel_sha_ok"]
        and out["itpeasy_in_venv"]
        and exe
        and out["itp_version_matches_verified"]
        and out["device_catalog_has_IT7070E"]
    )
    out["notes"] = [
        "The expected verified InoTouchPad build is V1R8C01SPC0Beta (exe product version 1.8.1.0-5).",
        "itpeasy 0.7.9 may report profile_status=unsupported for this build; that is expected for this PoC.",
        "If the installed InoTouchPad version is different, stop and report; do not upgrade/downgrade or patch another version blindly.",
        "ready_for_poc only means prerequisites match; actual success requires run_poc.py plus visual/hash checks.",
    ]
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for k, v in out.items():
            if k in ("registry_entries", "notes"):
                continue
            print(f"{k}: {v}")
        print("notes:")
        for n in out["notes"]:
            print(" - " + n)
        print("RESULT: " + ("READY_FOR_POC" if out["ready_for_poc"] else "NOT_READY - fix prerequisites or stop and report"))
    raise SystemExit(0 if out["ready_for_poc"] else 2)


def platform_name():
    import platform
    return platform.platform()


if __name__ == "__main__":
    main()
