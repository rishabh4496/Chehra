"""Query OSV for the exact registry packages in committed lockfiles."""
import json
import sys
import tomllib
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def packages():
    for path in (ROOT / "Cargo.lock", ROOT / "apps/desktop/src-tauri/Cargo.lock"):
        lock = tomllib.loads(path.read_text(encoding="utf-8"))
        for package in lock["package"]:
            source = package.get("source", "")
            if source.startswith("registry+"):
                yield {"package": {"name": package["name"], "ecosystem": "crates.io"},
                       "version": package["version"]}
            elif source:
                raise ValueError(f"Unreviewed Cargo source in {path.name}")
    npm = json.loads((ROOT / "apps/desktop/package-lock.json").read_text(encoding="utf-8"))
    for name, package in npm["packages"].items():
        if not name:
            continue
        if package.get("link") or not package.get("integrity") or not package.get("version"):
            raise ValueError("Unpinned npm package")
        yield {"package": {"name": name.rsplit("node_modules/", 1)[-1], "ecosystem": "npm"},
               "version": package["version"]}


def python_packages():
    for package in json.loads((ROOT / "registry/python-runtime.json").read_text(encoding="utf-8"))["packages"]:
        yield {"package": {"name": package["name"], "ecosystem": "PyPI"}, "version": package["version"]}


def main() -> int:
    queries = [*packages(), *python_packages()]
    if not queries:
        raise ValueError("No locked dependencies found")
    findings = 0
    for start in range(0, len(queries), 100):
        request = urllib.request.Request(
            "https://api.osv.dev/v1/querybatch",
            data=json.dumps({"queries": queries[start:start + 100]}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=60) as response:
            results = json.load(response)["results"]
        if len(results) != len(queries[start:start + 100]):
            raise ValueError("Incomplete OSV response")
        for query, result in zip(queries[start:start + 100], results, strict=True):
            for vulnerability in result.get("vulns", []):
                print(query["package"]["name"], query["version"], vulnerability["id"])
                findings += 1
    print(f"Scanned {len(queries)} locked packages, {findings} findings")
    return int(findings != 0)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError) as error:
        print(f"Dependency scan failed: {type(error).__name__}", file=sys.stderr)
        sys.exit(1)
