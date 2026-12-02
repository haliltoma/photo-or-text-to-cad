"""System and user profile library for OrcaSlicer.

System profiles are the JSON files of one OrcaSlicer git tag, laid out as the repository does:
``<root>/<Vendor>.json`` (manifest) and ``<root>/<Vendor>/{machine,process,filament}/**.json``.
(The release bundles of 2.5.x ship only binary caches, so the readable JSON comes from the tag;
see ``profile_source.py``.)

Inheritance follows the slicer's vendor loader: the profile named in ``inherits`` (recursively),
then every profile in ``include`` (recursively, in order), then the profile's own keys; a key
in the child replaces the parent's value as a whole.
"""

from __future__ import annotations

import json
import re
import shutil
import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import cadai_core.slicer.condition as condition  # noqa: PLR0402  (the module, not the package __init__: no import cycle)
from cadai_core.backends.api import PrinterLimits, ProfileKind, ProfileRef, ResolvedProfile

from ._util import atomic_write_json, fold, normalize_value, read_json

USER_VENDOR = "user"
#: Vendor whose profiles any other vendor may inherit from (shared filament library).
SHARED_VENDOR = "OrcaFilamentLibrary"
#: Bookkeeping entries some vendor bundles list next to their real profiles.
_INDEX_STUBS = frozenset({"filament_id_map", "filament_name_map"})
INDEX_NAME = ".cadai-index-v1.json"
MAX_DEPTH = 16
_KINDS = tuple(ProfileKind)

# Plate (``curr_bed_type`` enum name) -> filament key holding that plate's bed temperature.
# Data, not code: the CLI wants the enum NAME, never the label shown in the GUI.
BED_TEMP_KEYS: dict[str, str] = {
    "Cool Plate": "cool_plate_temp",
    "Engineering Plate": "eng_plate_temp",
    "High Temp Plate": "hot_plate_temp",
    "Textured PEI Plate": "textured_plate_temp",
    "Textured Cool Plate": "textured_cool_plate_temp",
    "Supertack Plate": "supertack_plate_temp",
}
#: Numeric ``default_bed_type`` values seen in stock machine profiles ("4" on K2-class
#: printers). Only indexes confirmed against the slicer's enum order are listed.
BED_TYPE_BY_INDEX = {
    1: "Cool Plate",
    2: "Engineering Plate",
    3: "High Temp Plate",
    4: "Textured PEI Plate",
}
FALLBACK_BED_TYPE = "Textured PEI Plate"
#: Options the slicer's full config always defines (empty by default) but a stock profile may
#: omit: a condition like ``printer_notes=~/.*X.*/`` is then False, not undecidable.
CONFIG_DEFAULTS: dict[str, Any] = {
    "printer_notes": "",
    "printer_model": "",
    "printer_variant": "",
    "filament_notes": "",
    "print_notes": "",
}


SHARED_VENDOR = "OrcaFilamentLibrary"


class ProfileError(ValueError):
    """A profile cannot be found, parsed or resolved."""


class InheritanceError(ProfileError):
    """Cycle, over-deep chain or missing ancestor."""


class Compatibility(StrEnum):
    YES = "yes"
    NO = "no"
    #: Neither proven nor refuted (unsupported expression syntax, or a variable the config
    #: lacks). ``SlicerBackend.compatible`` answers True for it: the slicer itself still
    #: rejects a real mismatch and the smoke test covers the stock sets.
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ChainLink:
    """One profile of an inheritance chain and the keys it defines itself."""

    name: str
    vendor: str
    instantiable: bool
    values: dict[str, Any]


@dataclass(frozen=True)
class _Full:
    resolved: ResolvedProfile
    files: tuple[tuple[str, str, str], ...]  # system profiles that took part
    raw: dict[str, Any]  # merged, values exactly as the JSON files hold them


@dataclass(frozen=True)
class Entry:
    kind: str
    vendor: str
    name: str
    path: str  # relative to the library root
    inherits: tuple[str, ...]
    instantiation: str | None
    model: str | None  # machines: printer_model
    nozzle: float | None  # machines: resolved first nozzle diameter
    folded_name: str
    folded_all: str


def _as_list(v: Any) -> list[str]:
    if v in (None, ""):
        return []
    return [v] if isinstance(v, str) else [str(x) for x in v]


def _entry_from(
    kind: str, vendor: str, name: str, path: str, raw: Mapping[str, Any], nozzle: float | None
) -> Entry:
    model = raw.get("printer_model") if kind == "machine" else None
    nz = f"{nozzle:g}mm {nozzle:g} nozzle" if nozzle else ""
    return Entry(
        kind,
        vendor,
        name,
        path,
        tuple(_as_list(raw.get("inherits"))),
        raw.get("instantiation"),
        model,
        nozzle,
        fold(name),
        fold(f"{name} {vendor} {model or ''} {nz}"),
    )


def _usable(raw: Mapping[str, Any]) -> bool:
    """A profile a person can pick: not an abstract base, not a machine-model stub."""
    return raw.get("instantiation") != "false" and raw.get("type") != "machine_model"


class ProfileLibrary:
    """Read-only view of one tag's system profiles plus the user's own profiles."""

    def __init__(self, root: Path, tag: str = "", user_dir: Path | None = None):
        self.root = Path(root)
        self.tag = tag
        self.user_dir = Path(user_dir) if user_dir else None
        self._lock = threading.RLock()
        self._entries: dict[tuple[str, str, str], Entry] | None = None
        self._raw_cache: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._resolved: dict[
            ProfileRef, tuple[ResolvedProfile, tuple[tuple[str, str, str], ...]]
        ] = {}

    # ------------------------------------------------------------------ index
    def _load_index(self) -> dict[tuple[str, str, str], Entry]:
        with self._lock:
            if self._entries is not None:
                return self._entries
            idx_path = self.root / INDEX_NAME
            entries: dict[tuple[str, str, str], Entry] | None = None
            if idx_path.exists():
                try:
                    data = json.loads(idx_path.read_text(encoding="utf-8"))
                    entries = {}
                    for r in data["entries"]:
                        kind, vendor, name, path, inh, inst, model, nozzle = r
                        e = _entry_from(
                            kind,
                            vendor,
                            name,
                            path,
                            {"inherits": inh, "instantiation": inst, "printer_model": model},
                            nozzle,
                        )
                        entries[(kind, vendor, name)] = e
                except (OSError, KeyError, ValueError, IndexError):
                    entries = None
            if entries is None:
                entries = self._build_index()
            self._entries = entries
            return entries

    def _build_index(self) -> dict[tuple[str, str, str], Entry]:
        raws: dict[tuple[str, str, str], tuple[str, dict[str, Any]]] = {}
        if not self.root.is_dir():
            raise ProfileError(f"profil dizini yok: {self.root}")
        for vdir in sorted(p for p in self.root.iterdir() if p.is_dir()):
            for kind in _KINDS:
                kdir = vdir / kind.value
                if not kdir.is_dir():
                    continue
                for f in sorted(kdir.rglob("*.json")):
                    try:
                        raw = read_json(f)
                    except (OSError, ValueError):
                        continue
                    if not isinstance(raw, dict):
                        continue
                    name = str(raw.get("name") or f.stem)
                    raws.setdefault(
                        (kind.value, vdir.name, name), (str(f.relative_to(self.root)), raw)
                    )

        # Machines: the nozzle may be inherited, so resolve it through the raw chain.
        def raw_of(kind: str, vendor: str, name: str) -> dict[str, Any] | None:
            for v in (vendor, SHARED_VENDOR):
                hit = raws.get((kind, v, name))
                if hit:
                    return hit[1]
            return None

        def nozzle_of(vendor: str, raw: dict[str, Any]) -> float | None:
            seen = 0
            cur: dict[str, Any] | None = raw
            while cur is not None and seen < MAX_DEPTH:
                nd = cur.get("nozzle_diameter")
                if nd:
                    try:
                        return float(nd[0] if isinstance(nd, list) else nd)
                    except (TypeError, ValueError):
                        return None
                parents = _as_list(cur.get("inherits"))
                cur = raw_of("machine", vendor, parents[0]) if parents else None
                seen += 1
            return None

        entries: dict[tuple[str, str, str], Entry] = {}
        for (kind, vendor, name), (path, raw) in raws.items():
            nozzle = nozzle_of(vendor, raw) if kind == "machine" else None
            e = _entry_from(kind, vendor, name, path, raw, nozzle)
            # abstract bases stay resolvable but are flagged through ``instantiation``
            entries[(kind, vendor, name)] = e if _usable(raw) else _flag_hidden(e, raw)
        atomic_write_json(
            self.root / INDEX_NAME,
            {
                "tag": self.tag,
                "entries": [
                    [
                        e.kind,
                        e.vendor,
                        e.name,
                        e.path,
                        list(e.inherits),
                        e.instantiation,
                        e.model,
                        e.nozzle,
                    ]
                    for e in entries.values()
                ],
            },
        )
        return entries

    # ------------------------------------------------------------------ listing / search
    def vendors(self) -> list[str]:
        return sorted({e.vendor for e in self._load_index().values()})

    def count(self, kind: ProfileKind | None = None) -> int:
        return sum(
            1
            for e in self._load_index().values()
            if (kind is None or e.kind == kind.value) and _visible(e)
        )

    def _user_entries(self, kind: ProfileKind) -> list[Entry]:
        if not self.user_dir:
            return []
        d = self.user_dir / kind.value
        out = []
        for f in sorted(d.glob("*.json")) if d.is_dir() else []:
            try:
                raw = read_json(f)
            except (OSError, ValueError):
                continue
            name = str(raw.get("name") or f.stem)
            out.append(_entry_from(kind.value, USER_VENDOR, name, f"user/{f.name}", raw, None))
        return out

    def search(
        self, kind: ProfileKind, query: str = "", vendor: str | None = None, limit: int = 20
    ) -> tuple[ProfileRef, ...]:
        """Profiles whose name, vendor, model or nozzle matches every word of ``query``,
        ignoring case and accents; best match first, then shorter (less specific) names."""
        if limit <= 0:
            return ()
        tokens = fold(query).split()
        want_vendor = fold(vendor) if vendor else None
        scored: list[tuple[float, int, str, Entry]] = []
        pool: Iterable[Entry] = list(self._load_index().values()) + self._user_entries(kind)
        for e in pool:
            if e.kind != kind.value or not _visible(e):
                continue
            if want_vendor and fold(e.vendor) != want_vendor:
                continue
            if not all(t in e.folded_all for t in tokens):
                continue
            scored.append((-_score(e, tokens, " ".join(tokens)), len(e.name), e.name, e))
        scored.sort(key=lambda s: s[:3])
        return tuple(
            ProfileRef(kind=kind, vendor=s[3].vendor, name=s[3].name) for s in scored[:limit]
        )

    #: How many candidates ``compatible_profiles`` examines at most (stock vendors list
    #: thousands of filaments; resolving each one is the cost).
    COMPATIBLE_SCAN_LIMIT = 3000

    def compatible_profiles(
        self,
        machine: ProfileRef,
        kind: ProfileKind,
        query: str = "",
        limit: int = 20,
        *,
        vendor: str | None = None,
        process: ProfileRef | None = None,
    ) -> tuple[tuple[ProfileRef, Compatibility], ...]:
        """Filament or process profiles that fit ``machine``, best name match first.

        Each profile's own rules (``compatible_printers`` / ``..._condition``) are tested
        against the machine; for a filament, ``process`` (when given) is tested too. A
        profile the rules prove incompatible is left out. Proven fits (``YES``) come first,
        then the ones whose condition this evaluator cannot decide (``UNKNOWN``): they are
        returned and marked, never merged with the proven ones.

        Like the slicer's own preset lists, only the machine's vendor bundle, the shared
        ``OrcaFilamentLibrary`` and the user's profiles are considered: a third-party vendor's
        profile with no rules at all is not a profile for this machine.
        """
        if kind is ProfileKind.MACHINE:
            raise ValueError("kind must be filament or process")
        if limit <= 0:
            return ()
        m = self.resolve(machine)
        proc = self.resolve(process) if process is not None else None
        yes: list[tuple[ProfileRef, Compatibility]] = []
        unknown: list[tuple[ProfileRef, Compatibility]] = []
        scope = {machine.vendor, SHARED_VENDOR, USER_VENDOR}
        for ref in self.search(kind, query, vendor, self.COMPATIBLE_SCAN_LIMIT):
            if ref.vendor not in scope or ref.name in _INDEX_STUBS:
                continue
            try:
                own = self.resolve(ref).values
            except ProfileError:
                continue  # a profile that cannot be resolved cannot be sliced with either
            results = [_compat(own, "compatible_printers", "compatible_printers_condition", m)]
            if kind is ProfileKind.FILAMENT and proc is not None:
                results.append(
                    _compat(own, "compatible_prints", "compatible_prints_condition", proc)
                )
            if any(r is False for r in results):
                continue
            if any(r is None for r in results):
                unknown.append((ref, Compatibility.UNKNOWN))
            else:
                yes.append((ref, Compatibility.YES))

        def tier(item: tuple[ProfileRef, Compatibility]) -> int:
            ref = item[0]  # the machine's own vendor first, then generic ones, then the rest
            return 0 if ref.vendor == machine.vendor else 1 if ref.name.startswith("Generic") else 2

        yes.sort(key=tier)  # stable: the match order inside a tier is kept
        return tuple((yes + unknown)[:limit])

    # ------------------------------------------------------------------ raw access
    def _find(self, kind: str, vendor: str, name: str) -> Entry | None:
        idx = self._load_index()
        for v in (vendor, SHARED_VENDOR):
            e = idx.get((kind, v, name))
            if e:
                return e
        return None

    def _raw(self, e: Entry) -> dict[str, Any]:
        key = (e.kind, e.vendor, e.name)
        raw = self._raw_cache.get(key)
        if raw is None:
            raw = read_json(self.root / e.path)
            self._raw_cache[key] = raw
        return raw

    def _user_raw(self, kind: str, name: str) -> dict[str, Any] | None:
        if not self.user_dir:
            return None
        for e in self._user_entries(ProfileKind(kind)):
            if e.name == name:
                return read_json(self.user_dir / kind / e.path.split("/", 1)[1])
        return None

    # ------------------------------------------------------------------ resolve
    def resolve(self, ref: ProfileRef) -> ResolvedProfile:
        return self._resolve_full(ref).resolved

    def chain_links(self, ref: ProfileRef) -> tuple[ChainLink, ...]:
        """The profiles ``ref`` is made of, ancestors first (the root of the chain first), with
        the keys each one itself defines. This is how a caller tells a value a vendor chose for
        this profile from a default inherited from a generic base."""
        kind = ref.kind.value
        links: list[ChainLink] = []

        def walk(vendor: str, name: str, stack: tuple[str, ...]) -> None:
            label = f"{vendor}/{name}"
            if label in stack or len(stack) >= MAX_DEPTH:
                raise InheritanceError(
                    f"kalıtım zinciri çözülemedi: {' -> '.join((*stack, label))}"
                )
            raw, own_vendor = self._load_raw(kind, vendor, name, stack)
            for parent in _as_list(raw.get("inherits")):
                walk(raw.get("inherits_vendor") or own_vendor, parent, (*stack, label))
            for inc in _as_list(raw.get("include")):
                walk(own_vendor, inc, (*stack, label))
            links.append(
                ChainLink(
                    name=name,
                    vendor=own_vendor,
                    instantiable=raw.get("instantiation") != "false",
                    values={k: normalize_value(v) for k, v in raw.items()},
                )
            )

        walk(ref.vendor, ref.name, ())
        return tuple(links)

    def source_files(self, ref: ProfileRef) -> tuple[tuple[str, str, str], ...]:
        """(kind, vendor, name) of every system profile that took part in ``ref``."""
        return self._resolve_full(ref).files

    def _resolve_full(
        self, ref: ProfileRef
    ) -> tuple[ResolvedProfile, tuple[tuple[str, str, str], ...]]:
        with self._lock:
            hit = self._resolved.get(ref)
            if hit:
                return hit
            kind = ref.kind.value
            order: list[str] = []
            files: list[tuple[str, str, str]] = []

            def walk(vendor: str, name: str, stack: tuple[str, ...]) -> dict[str, Any]:
                label = f"{vendor}/{name}"
                if label in stack:
                    raise InheritanceError(f"kalıtım döngüsü: {' -> '.join((*stack, label))}")
                if len(stack) >= MAX_DEPTH:
                    raise InheritanceError(f"kalıtım zinciri {MAX_DEPTH} basamaktan derin: {stack}")
                raw, own_vendor = self._load_raw(kind, vendor, name, stack)
                merged: dict[str, Any] = {}
                for parent in _as_list(raw.get("inherits")):
                    merged.update(
                        walk(raw.get("inherits_vendor") or own_vendor, parent, (*stack, label))
                    )
                for inc in _as_list(raw.get("include")):
                    merged.update(walk(own_vendor, inc, (*stack, label)))
                merged.update(raw)
                if name not in order:
                    order.append(name)
                if own_vendor != USER_VENDOR and (kind, own_vendor, name) not in files:
                    files.append((kind, own_vendor, name))
                return merged

            merged = walk(ref.vendor, ref.name, ())
            for k in ("inherits", "include", "inherits_vendor"):
                merged.pop(k, None)
            merged["name"] = ref.name
            values = {k: normalize_value(v) for k, v in merged.items()}
            out = _Full(
                ResolvedProfile(ref=ref, values=values, chain=tuple(order)), tuple(files), merged
            )
            self._resolved[ref] = out
            return out

    def _load_raw(
        self, kind: str, vendor: str, name: str, stack: tuple[str, ...]
    ) -> tuple[dict[str, Any], str]:
        if vendor == USER_VENDOR:
            raw = self._user_raw(kind, name)
            if raw is not None:
                return raw, USER_VENDOR
            # user profile inheriting from a system one: search every vendor, unique name only
            matches = [e for (k, _v, n), e in self._load_index().items() if k == kind and n == name]
            if len(matches) == 1:
                return self._raw(matches[0]), matches[0].vendor
            if len(matches) > 1:
                raise InheritanceError(
                    f"{kind} profili {name!r} birden çok üreticide var; kullanıcı profilinde "
                    f"'inherits_vendor' belirtin: {sorted(m.vendor for m in matches)}"
                )
        else:
            e = self._find(kind, vendor, name)
            if e:
                return self._raw(e), e.vendor
        via = stack[-1] if stack else "kök"
        raise InheritanceError(f"profil bulunamadı: {kind} {vendor}/{name!r} (şuradan: {via})")

    # ------------------------------------------------------------------ compatibility
    def compatibility(
        self, machine: ProfileRef, filament: ProfileRef, process: ProfileRef
    ) -> Compatibility:
        """Does the slicer consider this machine/filament/process set coherent?

        Rules (as in the slicer): a non-empty ``compatible_printers`` list is decisive;
        otherwise ``compatible_printers_condition`` is evaluated against the machine's
        resolved config. A filament is also tested against the process
        (``compatible_prints`` / ``compatible_prints_condition``). Expression syntax beyond
        and/or/not, comparisons and regex match, or variables the config lacks, give UNKNOWN.
        """
        m = self.resolve(machine)
        f = self.resolve(filament)
        p = self.resolve(process)
        results = [
            _compat(p.values, "compatible_printers", "compatible_printers_condition", m),
            _compat(f.values, "compatible_printers", "compatible_printers_condition", m),
            _compat(f.values, "compatible_prints", "compatible_prints_condition", p),
        ]
        if any(r is False for r in results):
            return Compatibility.NO
        if any(r is None for r in results):
            return Compatibility.UNKNOWN
        return Compatibility.YES

    # ------------------------------------------------------------------ limits
    def limits(self, machine: ProfileRef, process: ProfileRef) -> PrinterLimits:
        m = self.resolve(machine).values
        p = self.resolve(process).values
        try:
            xs, ys = zip(*(_xy(pt) for pt in _as_list(m["printable_area"])), strict=True)
            height = float(m["printable_height"])
            nozzle = float(_first(m["nozzle_diameter"]))
            layer = float(_first(p["layer_height"]))
        except (KeyError, ValueError, TypeError) as e:
            raise ProfileError(f"{machine.name}/{process.name}: sınırlar çözülemedi: {e!r}") from e
        return PrinterLimits(
            build_volume_mm=(max(xs) - min(xs), max(ys) - min(ys), height),
            nozzle_diameter_mm=nozzle,
            line_width_mm=_mm(p.get("line_width", p.get("outer_wall_line_width")), nozzle),
            layer_height_mm=layer,
            bed_type=default_bed_type(m),
        )

    # ------------------------------------------------------------------ user profiles
    def save_user_profile(
        self,
        kind: ProfileKind,
        name: str,
        values: Mapping[str, Any],
        inherits: ProfileRef | None = None,
    ) -> ProfileRef:
        """Store a personal profile (calibration results, personal settings). A system profile
        named in ``inherits`` is only read, never changed; the user file lives in the app's
        own data folder under vendor ``user``."""
        if self.user_dir is None:
            raise ProfileError("kullanıcı profil dizini tanımlı değil")
        if not re.fullmatch(r"[\w .@+()-]{1,120}", name) or name.startswith("."):
            raise ProfileError(f"geçersiz profil adı: {name!r}")
        body: dict[str, Any] = {"type": kind.value, "name": name, "from": "User", **values}
        if inherits is not None:
            self.resolve(inherits)  # must exist and resolve
            body["inherits"] = inherits.name
            if inherits.vendor != USER_VENDOR:
                body["inherits_vendor"] = inherits.vendor
        atomic_write_json(self.user_dir / kind.value / f"{name}.json", body)
        self._resolved.clear()
        return ProfileRef(kind=kind, vendor=USER_VENDOR, name=name)

    def delete_user_profile(self, ref: ProfileRef) -> None:
        if ref.vendor != USER_VENDOR or self.user_dir is None:
            raise ProfileError("yalnızca kullanıcı profilleri silinebilir")
        (self.user_dir / ref.kind.value / f"{ref.name}.json").unlink(missing_ok=True)
        self._resolved.clear()

    # ------------------------------------------------------------------ CLI bundle
    def materialize(
        self,
        dest: Path,
        machine: ProfileRef,
        filament: ProfileRef,
        process: ProfileRef,
        process_patch: Mapping[str, str] | None = None,
    ) -> tuple[Path, Path, Path]:
        """Write the three profiles and every ancestor in the repository's vendor layout.

        The CLI resolves ``inherits`` of a ``from: system`` file through the vendor manifest
        next to it, so a flat directory does not work. Manifests are pruned to the files
        written (the slicer would otherwise try to load hundreds of profiles). The process
        leaf gets ``process_patch`` keys (validated overrides) on top; no other file content is
        changed. User profiles are written fully flattened (no ``inherits``).
        """
        wanted: dict[str, set[tuple[str, str]]] = {}  # vendor -> {(kind, name)}
        leaves: dict[str, Path] = {}
        model_name = None
        for ref in (machine, filament, process):
            full = self._resolve_full(ref)
            resolved, files = full.resolved, full.files
            if ref.vendor == USER_VENDOR:
                flat = {k: _to_orca_json(v) for k, v in full.raw.items()}
                flat.update({"type": ref.kind.value, "from": "User", "name": ref.name})
                flat.pop("setting_id", None)
                if ref.kind is ProfileKind.PROCESS and process_patch:
                    flat.update(process_patch)
                f = dest / "user" / ref.kind.value / f"{ref.name}.json"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps(flat, indent=2), encoding="utf-8")
                leaves[ref.kind.value] = f
                continue
            for kind, vendor, name in files:
                e = self._load_index()[(kind, vendor, name)]
                out = dest / e.path
                out.parent.mkdir(parents=True, exist_ok=True)
                is_leaf = (kind, vendor, name) == (ref.kind.value, ref.vendor, ref.name)
                if is_leaf and ref.kind is ProfileKind.PROCESS and process_patch:
                    out.write_text(
                        json.dumps({**self._raw(e), **process_patch}, indent=2), encoding="utf-8"
                    )
                else:
                    shutil.copyfile(self.root / e.path, out)
                wanted.setdefault(vendor, set()).add((kind, name))
                if is_leaf:
                    leaves[kind] = out
            if ref.kind is ProfileKind.MACHINE:
                model_name = resolved.values.get("printer_model")
        for vendor, names in wanted.items():
            manifest = read_json(self.root / f"{vendor}.json")
            pruned = {k: v for k, v in manifest.items() if not k.endswith("_list")}
            for lst, kind in (
                ("machine_list", "machine"),
                ("process_list", "process"),
                ("filament_list", "filament"),
                ("machine_model_list", None),
            ):
                keep = []
                for item in manifest.get(lst, []):
                    is_model = kind is None
                    if (kind and (kind, item["name"]) in names) or (
                        is_model and vendor == machine.vendor and item["name"] == model_name
                    ):
                        f = dest / vendor / item["sub_path"]
                        if not f.exists():
                            src = self.root / vendor / item["sub_path"]
                            if src.exists():
                                f.parent.mkdir(parents=True, exist_ok=True)
                                shutil.copyfile(src, f)
                        keep.append(item)
                pruned[lst] = keep
            (dest / f"{vendor}.json").write_text(json.dumps(pruned, indent=2), encoding="utf-8")
        return leaves["machine"], leaves["process"], leaves["filament"]


# ---------------------------------------------------------------------- helpers
def _flag_hidden(e: Entry, raw: Mapping[str, Any]) -> Entry:
    inst = "false" if raw.get("instantiation") == "false" else "hidden"
    return Entry(
        e.kind,
        e.vendor,
        e.name,
        e.path,
        e.inherits,
        inst,
        e.model,
        e.nozzle,
        e.folded_name,
        e.folded_all,
    )


def _visible(e: Entry) -> bool:
    return e.instantiation not in ("false", "hidden")


def _score(e: Entry, tokens: list[str], phrase: str) -> float:
    if not tokens:
        return 0.0
    s = 0.0
    if e.folded_name == phrase:
        s += 1000
    elif e.folded_name.startswith(phrase):
        s += 400
    elif phrase in e.folded_name:
        s += 200
    for t in tokens:
        if re.search(rf"(?<![a-z0-9]){re.escape(t)}", e.folded_name):
            s += 30
        elif t in e.folded_name:
            s += 10
    return s


def _to_orca_json(v: Any) -> Any:
    """The slicer's JSON loader wants strings and arrays of strings, never bare numbers."""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, int | float):
        return f"{v:g}" if isinstance(v, float) else str(v)
    if isinstance(v, list):
        return [_to_orca_json(x) for x in v]
    return v


def _first(v: Any) -> Any:
    return v[0] if isinstance(v, list) and v else v


def _xy(pt: str) -> tuple[float, float]:
    x, y = str(pt).lower().split("x")
    return float(x), float(y)


def _mm(v: Any, nozzle: float) -> float:
    if v is None:
        return nozzle
    if isinstance(v, str) and v.endswith("%"):
        return nozzle * float(v[:-1]) / 100.0
    return float(v)


def default_bed_type(machine_values: Mapping[str, Any]) -> str:
    """The plate the machine profile names as its default; stock profiles hold an enum name,
    a numeric index or nothing. Falls back to FALLBACK_BED_TYPE."""
    v = machine_values.get("default_bed_type")
    if isinstance(v, str) and v in BED_TEMP_KEYS:
        return v
    if isinstance(v, int) and v in BED_TYPE_BY_INDEX:
        return BED_TYPE_BY_INDEX[v]
    return FALLBACK_BED_TYPE


def _compat(
    own: Mapping[str, Any], list_key: str, cond_key: str, other: ResolvedProfile
) -> bool | None:
    allowed = _as_list(own.get(list_key))
    if allowed:
        return other.ref.name in allowed
    expr = own.get(cond_key)
    if not expr or not str(expr).strip():
        return True
    return condition.evaluate(str(expr), {**CONFIG_DEFAULTS, **other.values})
