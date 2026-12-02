"""Stock profile JSONs for a given OrcaSlicer git tag.

Release bundles of 2.5.x ship only binary `.opc` caches, so the readable JSON profiles are
fetched from the same git tag (raw.githubusercontent.com), cached on disk by tag.
"""

from __future__ import annotations

import json
import urllib.parse
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .httpcache import get_bytes, get_json
from .inherit import Resolved, resolve
from .paths import cache_dir

REPO = "OrcaSlicer/OrcaSlicer"
PREFIX = "resources/profiles/"
KINDS = ("machine", "process", "filament")
FALLBACK_VENDOR = "OrcaFilamentLibrary"
YEAR = 10 ** 9  # profile files at a tag never change


class ProfileNotFound(KeyError):
    pass


@dataclass(frozen=True)
class ProfileSet:
    vendor: str
    machine: str
    process: str
    filament: str
    bed_type: str
    label: str = ""


class ProfileSource:
    def __init__(self, tag: str):
        self.tag = tag if tag.startswith("v") else f"v{tag}"
        self._index: dict[tuple[str, str], list[str]] | None = None

    # -- index of every profile JSON at the tag (one API call, cached) --
    def _build_index(self):
        url = f"https://api.github.com/repos/{REPO}/git/trees/{self.tag}?recursive=1"
        tree = get_json(url, max_age=YEAR)["tree"]
        idx: dict[tuple[str, str], list[str]] = defaultdict(list)
        for t in tree:
            p = t["path"]
            if not (p.startswith(PREFIX) and p.endswith(".json")):
                continue
            parts = p[len(PREFIX):].split("/")
            kinds = [k for k in KINDS if k in parts[1:-1]]
            if len(parts) < 3 or not kinds:
                continue
            idx[(kinds[0], Path(parts[-1]).stem)].append(p)
        self._index = dict(idx)

    def paths_for(self, kind: str, name: str) -> list[str]:
        if self._index is None:
            self._build_index()
        return self._index.get((kind, name), [])

    def _raw(self, path: str) -> bytes:
        url = f"https://raw.githubusercontent.com/{REPO}/{self.tag}/{urllib.parse.quote(path)}"
        return get_bytes(url, max_age=YEAR)

    def load(self, kind: str, name: str, vendor: str) -> tuple[dict, str]:
        """Find `name` of `kind`: same vendor first, then the shared filament library."""
        cands = self.paths_for(kind, name)
        for v in (vendor, FALLBACK_VENDOR):
            for p in cands:
                if p[len(PREFIX):].split("/")[0] == v:
                    raw = json.loads(self._raw(p))
                    if raw.get("name", name) != name:
                        continue
                    return raw, p
        raise ProfileNotFound(f"{kind} profile {name!r} (vendor {vendor}) not found at {self.tag}")

    def resolve(self, kind: str, name: str, vendor: str) -> tuple[Resolved, dict[str, str]]:
        paths: dict[str, str] = {}

        def loader(n: str) -> dict:
            try:
                raw, path = self.load(kind, n, vendor)
            except ProfileNotFound as e:
                raise KeyError(n) from e
            paths[n] = path
            return raw

        return resolve(name, loader), paths

    def materialize_tree(self, vendor: str, machine: str, process: str, filament: str,
                         dest: Path) -> tuple[Path, Path, Path]:
        """Write the three leaf profiles and all their ancestors in the repo's vendor-tree layout
        (`<dest>/<Vendor>.json` manifest + `<dest>/<Vendor>/{machine,process,filament}/...`).

        The slicer CLI resolves `inherits` of a `from: system` profile through the vendor
        manifest next to the file, so a flat directory does not work. The manifests are pruned
        to the files actually written; no profile file content is modified."""
        want: dict[str, set[str]] = defaultdict(set)   # vendor -> manifest names
        leafs: dict[str, str] = {}                     # kind -> repo path
        machine_values: dict = {}
        for kind, name in (("machine", machine), ("process", process), ("filament", filament)):
            res, paths = self.resolve(kind, name, vendor)
            if kind == "machine":
                machine_values = res.values
            leafs[kind] = paths[name]
            for n, path in paths.items():
                v, sub = path[len(PREFIX):].split("/", 1)
                out = dest / v / sub
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(self._raw(path))
                want[v].add(n)
        model = machine_values.get("printer_model")
        for v in list(want):
            manifest = json.loads(self._raw(f"{PREFIX}{v}.json"))
            pruned = {k: val for k, val in manifest.items() if not k.endswith("_list")}
            for lst in ("machine_model_list", "machine_list", "process_list", "filament_list"):
                keep = []
                for e in manifest.get(lst, []):
                    if e["name"] in want[v] or (lst == "machine_model_list" and v == vendor
                                                and e["name"] == model):
                        f = dest / v / e["sub_path"]
                        if not f.exists():
                            f.parent.mkdir(parents=True, exist_ok=True)
                            f.write_bytes(self._raw(f"{PREFIX}{v}/{e['sub_path']}"))
                        keep.append(e)
                pruned[lst] = keep
            (dest / f"{v}.json").write_text(json.dumps(pruned, indent=2))
        return tuple(dest / leafs[k][len(PREFIX):] for k in ("machine", "process", "filament"))  # type: ignore
