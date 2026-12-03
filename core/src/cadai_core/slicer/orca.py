"""OrcaSlicer implementation of ``SlicerBackend``: headless, isolated, verified.

One ``slice`` call:  validate the request  ->  resolve the three profiles  ->  write a temporary
profile bundle in the repository's vendor layout  ->  run the CLI with an isolated ``--datadir``
(own process group, killed with all descendants on timeout)  ->  read the report from the
G-code itself. Nothing here is specific to a printer.
"""

from __future__ import annotations

import contextlib
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

import cadai_core.slicer.bedtype as bedtype  # noqa: PLR0402  (the module, not the package __init__: no import cycle)
from cadai_core.backends.api import (
    PrinterLimits,
    ProfileKind,
    ProfileRef,
    ResolvedProfile,
    SettingMismatch,
    SlicerBackend,
    SliceRequest,
    SliceResult,
)

from ._util import kill_tree
from .gcode import GcodeError, build_report, parse_gcode
from .layout import SlicerInstall
from .overrides import OverrideError, validate_overrides
from .profiles import BED_TEMP_KEYS, Compatibility, ProfileError, ProfileLibrary
from .verify import compare, expected_settings

MESH_SUFFIXES = {".stl", ".obj", ".3mf", ".ply", ".off"}
WORKDIR = ".slice-work"
#: Windows: a project folder longer than this makes the slicer work in a short temp directory.
SHORT_PATH_LIMIT = 100

# CLI/log phrases -> plain Turkish reasons. First match wins; the raw tail is always appended.
_KNOWN_ERRORS: tuple[tuple[str, str], ...] = (
    (
        r"GLIBC_\d+\.\d+['\"]? not found",
        (
            "bu OrcaSlicer sürümü bu Linux'tan daha yeni bir glibc gerektiriyor (AppImage Ubuntu "
            "24.04 ve sonrası için derlenmiş; Ubuntu 22.04 ve eskisinde çalışmaz): sistemi "
            "yükseltin ya da Flatpak/dağıtım paketi sürümünü kendiniz kurup 'kendi "
            "OrcaSlicer'ım' yolunu verin"
        ),
    ),
    (
        r"missing host (OpenGL|WebKitGTK)[^\n]*librar",
        (
            "sistem kütüphanesi eksik (Debian/Ubuntu: libopengl0, libwebkit2gtk-4.1-0, "
            "libgtk-3-0, libglu1-mesa)"
        ),
    ),
    (r"not compatible with printer", "süreç profili bu yazıcıyla uyumlu değil"),
    (r"Preset was not found in the loaded bundle", "profil paketinde ata profil bulunamadı"),
    (
        r"(outside|exceed|too large|out of the plate|beyond).*(plate|bed|volume|print)",
        "parça baskı hacmine sığmıyor",
    ),
    (
        r"(no object|nothing to be sliced|empty plate|object.*empty)",
        "dilimlenecek nesne bulunamadı",
    ),
    (
        r"(failed to load|can not load|cannot load|load.*fail).*(model|stl|3mf|file)",
        "model dosyası okunamadı",
    ),
)


@dataclass(frozen=True)
class CliRun:
    returncode: int | None
    timed_out: bool
    log: str
    seconds: float


class OrcaSlicerBackend(SlicerBackend):
    name = "orca"

    def __init__(self, install: SlicerInstall, library: ProfileLibrary):
        self.install = install
        self.library = library

    # ------------------------------------------------------------------ catalogue
    def version(self) -> str:
        return self.install.version

    def search_profiles(
        self, kind: ProfileKind, query: str = "", vendor: str | None = None, limit: int = 20
    ) -> tuple[ProfileRef, ...]:
        return self.library.search(kind, query, vendor, limit)

    def resolve(self, ref: ProfileRef) -> ResolvedProfile:
        return self.library.resolve(ref)

    def compatibility(
        self, machine: ProfileRef, filament: ProfileRef, process: ProfileRef
    ) -> Compatibility:
        """Three-valued answer (yes / no / unknown). ``compatible`` below is the contract's
        boolean view of it."""
        return self.library.compatibility(machine, filament, process)

    def compatible(self, machine: ProfileRef, filament: ProfileRef, process: ProfileRef) -> bool:
        """False only when the profiles' own rules prove an incompatibility. An expression this
        evaluator cannot decide counts as compatible here (use ``compatibility`` to see the
        difference); the slicer still refuses a truly incompatible set."""
        return self.compatibility(machine, filament, process) is not Compatibility.NO

    def limits(self, machine: ProfileRef, process: ProfileRef) -> PrinterLimits:
        return self.library.limits(machine, process)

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
        """Filament or process profiles that fit ``machine`` (see ``ProfileLibrary``): each is
        returned with ``YES`` or, when the rules could not be decided, ``UNKNOWN``."""
        return self.library.compatible_profiles(
            machine, kind, query, limit, vendor=vendor, process=process
        )

    # ------------------------------------------------------------------ bed plate
    def choose_bed_type(self, machine: ProfileRef, filament: ProfileRef) -> bedtype.BedChoice:
        """The plate to print on, from evidence; ``bed_type`` is None when the user must pick
        (see ``bedtype``)."""
        return bedtype.choose(self.library, machine, filament)

    def temperatures(self, filament: ProfileRef, plate: str | None) -> bedtype.Temperatures:
        """Nozzle and bed temperatures for ``filament`` on ``plate``, with plausibility warnings."""
        return bedtype.temperatures(self.library, filament, plate)

    def plate_option(self, filament: ProfileRef, plate: str) -> bedtype.PlateOption:
        """The temperature of ``plate`` for ``filament`` and where it is defined."""
        return bedtype.effective(self.library, filament, plate)

    # ------------------------------------------------------------------ slicing
    def slice(self, request: SliceRequest, out_dir: Path, timeout_s: float = 600.0) -> SliceResult:
        version = self.install.version
        try:
            return self._slice(request, Path(out_dir), timeout_s)
        except (ProfileError, OverrideError, _RequestError) as e:
            return SliceResult(ok=False, error=str(e), slicer_version=version)
        except Exception as e:  # noqa: BLE001  # never raise for slicer-side trouble
            return SliceResult(ok=False, error=f"beklenmeyen hata: {e!r}", slicer_version=version)

    def _prepare(self, request: SliceRequest) -> tuple[dict[str, str], tuple[str, ...]]:
        """Validate everything that can be validated before the slicer runs."""
        if request.bed_type not in BED_TEMP_KEYS:
            raise _RequestError(
                f"geçersiz tabla tipi {request.bed_type!r}: arayüz etiketi değil, enum adı "
                f"kullanın ({', '.join(BED_TEMP_KEYS)})"
            )
        warnings: list[str] = []
        compat = self.library.compatibility(request.machine, request.filament, request.process)
        if compat is Compatibility.NO:
            raise _RequestError(
                "seçilen yazıcı, filament ve süreç profilleri birbiriyle uyumlu değil"
            )
        if compat is Compatibility.UNKNOWN:
            warnings.append("profil uyumluluğu doğrulanamadı (koşul ifadesi tam çözülemedi)")
        machine = self.library.resolve(request.machine).values
        process = self.library.resolve(request.process).values
        patch = validate_overrides(request.overrides, machine, process)
        return patch, tuple(warnings)

    def _slice(self, request: SliceRequest, out_dir: Path, timeout_s: float) -> SliceResult:
        version = self.install.version
        patch, warnings = self._prepare(request)
        model = Path(request.model)
        if not model.is_file():
            raise _RequestError(f"model dosyası yok: {model}")
        out_dir.mkdir(parents=True, exist_ok=True)
        # OrcaSlicer is not long-path aware on Windows (MAX_PATH 260): a deep project folder
        # makes it fail with "can not find setting file". The CLI then works in a short
        # directory of its own and its results are copied back.
        short_root: Path | None = None
        if os.name == "nt" and len(str(out_dir)) > SHORT_PATH_LIMIT:
            short_root = Path(tempfile.mkdtemp(prefix="cx"))
            work, run_out = short_root / "w", short_root / "o"
            run_out.mkdir()
        else:
            work, run_out = out_dir / WORKDIR, out_dir
            shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        stem = model.stem
        try:
            limits = self.library.limits(request.machine, request.process)
            prepared = prepare_model(
                model, request.orientation_rpy_deg, limits.build_volume_mm, work
            )
            machine_f, process_f, filament_f = self.library.materialize(
                work / "profiles", request.machine, request.filament, request.process, patch
            )
            args = [
                "--load-settings",
                f"{machine_f};{process_f}",
                "--load-filaments",
                str(filament_f),
                "--curr-bed-type",
                request.bed_type,
                "--arrange",
                "1",
                "--slice",
                "0",
                "--export-3mf",
                f"{stem}.3mf",
                str(prepared),
            ]
            run = run_cli(self.install.binary, args, work, run_out, timeout_s)
            if short_root is not None:
                for produced_file in run_out.iterdir():
                    shutil.copy2(produced_file, out_dir / produced_file.name)
            (out_dir / f"{stem}.slicer.log").write_text(run.log, encoding="utf-8")
            if run.timed_out:
                return SliceResult(
                    ok=False,
                    slicer_version=version,
                    error=f"zaman aşımı: {timeout_s:g} sn içinde bitmedi, süreç sonlandırıldı",
                )
            produced = sorted(out_dir.glob("plate_*.gcode")) or sorted(out_dir.glob("*.gcode"))
            if run.returncode != 0 or not produced:
                return SliceResult(
                    ok=False, slicer_version=version, error=explain_failure(run.returncode, run.log)
                )
            gcode = out_dir / f"{stem}.gcode"
            produced[0].replace(gcode)
            for extra in out_dir.glob("plate_*.gcode"):
                extra.unlink(missing_ok=True)
            threemf = out_dir / f"{stem}.3mf"
            facts = parse_gcode(gcode)
            report = build_report(facts, (*warnings, *log_warnings(run.log)))
            return SliceResult(
                ok=True,
                gcode=str(gcode),
                project_3mf=str(threemf) if threemf.is_file() else None,
                report=report,
                slicer_version=version,
            )
        except GcodeError as e:
            return SliceResult(ok=False, slicer_version=version, error=f"G-code okunamadı: {e}")
        finally:
            for sub in ("profiles", "datadir"):
                shutil.rmtree(work / sub, ignore_errors=True)
            if short_root is not None:
                shutil.rmtree(short_root, ignore_errors=True)

    # ------------------------------------------------------------------ verification
    def verify(self, request: SliceRequest, result: SliceResult) -> tuple[SettingMismatch, ...]:
        """Empty tuple = the G-code's effective settings match the resolved profiles plus the
        overrides. Anything else is returned key by key. Exit code 0 is never trusted."""
        if not result.ok or not result.gcode:
            return (SettingMismatch(key="slice", expected="ok", actual=result.error or "no gcode"),)
        try:
            facts = parse_gcode(Path(result.gcode))
        except (OSError, GcodeError) as e:
            return (SettingMismatch(key="gcode", expected="readable", actual=str(e)),)
        patch, _ = self._prepare(request)
        expected, used, nozzle = expected_settings(request, self.library, patch)
        return tuple(compare(expected, used, nozzle, facts))


class _RequestError(ValueError):
    """The request itself is unusable (reported as ok=False with this text)."""


# ---------------------------------------------------------------------- model preparation
def rotation_matrix(rpy_deg: tuple[float, float, float]) -> np.ndarray:
    """Roll about X, pitch about Y, yaw about Z (degrees), applied in that order about the
    fixed axes: R = Rz(yaw) @ Ry(pitch) @ Rx(roll)."""
    r, p, y = (math.radians(a) for a in rpy_deg)
    rx = np.array([[1, 0, 0], [0, math.cos(r), -math.sin(r)], [0, math.sin(r), math.cos(r)]])
    ry = np.array([[math.cos(p), 0, math.sin(p)], [0, 1, 0], [-math.sin(p), 0, math.cos(p)]])
    rz = np.array([[math.cos(y), -math.sin(y), 0], [math.sin(y), math.cos(y), 0], [0, 0, 1]])
    return rz @ ry @ rx


def prepare_model(
    model: Path,
    rpy_deg: tuple[float, float, float] | None,
    build_volume: tuple[float, float, float],
    work: Path,
) -> Path:
    """Check the mesh is readable and fits, and apply the orientation.

    Meshes are loaded with trimesh so a broken file fails here with a clear message instead of
    a silent empty slice. Without an orientation the original file is passed on untouched
    (a 3MF keeps its project data); with one, a rotated STL is written into ``work``.
    """
    suffix = model.suffix.lower()
    if suffix not in MESH_SUFFIXES:
        if rpy_deg is not None:
            raise _RequestError(f"{suffix} dosyasında yönlendirme uygulanamaz; önce ağa çevirin")
        return model  # e.g. STEP: the slicer imports it itself
    import trimesh

    try:
        mesh = trimesh.load(model, force="mesh")
    except Exception as e:
        raise _RequestError(f"model dosyası okunamadı ({model.name}): {e}") from e
    if not isinstance(mesh, trimesh.Trimesh) or len(mesh.faces) == 0:
        raise _RequestError(f"model dosyası boş veya geçerli bir üçgen ağı değil: {model.name}")
    if not np.isfinite(mesh.vertices).all():
        raise _RequestError(f"model dosyasında geçersiz (NaN/sonsuz) köşe var: {model.name}")
    out = model
    if rpy_deg is not None and any(abs(a) > 1e-9 for a in rpy_deg):
        mesh = mesh.copy()
        t = np.eye(4)
        t[:3, :3] = rotation_matrix(rpy_deg)
        mesh.apply_transform(t)
        mesh.apply_translation([0, 0, -mesh.bounds[0][2]])
        out = work / f"{model.stem}.oriented.stl"
        mesh.export(out)
    ext = np.asarray(mesh.extents)
    bx, by, bz = build_volume
    if (
        ext[2] > bz + 1e-6
        or ext[0] > bx + 1e-6
        and ext[1] > by + 1e-6
        or (ext[0] > max(bx, by) or ext[1] > max(bx, by))
    ):
        raise _RequestError(
            f"parça baskı hacmine sığmıyor: {ext[0]:.1f}x{ext[1]:.1f}x{ext[2]:.1f} mm, "
            f"hacim {bx:g}x{by:g}x{bz:g} mm"
        )
    if ext[0] > bx + 1e-6 or ext[1] > by + 1e-6:
        raise _RequestError(
            f"parça tablaya sığmıyor: {ext[0]:.1f}x{ext[1]:.1f} mm, tabla {bx:g}x{by:g} mm"
        )
    return out


# ---------------------------------------------------------------------- CLI
def run_cli(binary: Path, args: list[str], work: Path, out_dir: Path, timeout_s: float) -> CliRun:
    """Run one CLI call: own process group, isolated ``--datadir``, output to a file, whole
    process tree killed on timeout. ``work`` is also the cwd: OrcaSlicer 2.4.x writes
    ``NNNNN.log`` explaining a failure into the cwd (macOS writes no result.json)."""
    datadir = work / "datadir"
    datadir.mkdir(parents=True, exist_ok=True)
    cmd = [str(binary), "--datadir", str(datadir), "--outputdir", str(out_dir), *args]
    t0 = time.monotonic()
    logf = work / "cli.out"
    with open(logf, "wb") as fh:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=fh,
            stderr=subprocess.STDOUT,
            cwd=work,
            start_new_session=True,
        )
        timed_out = False
        try:
            proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            if proc.poll() is None or timed_out:
                kill_tree(proc.pid)
            with contextlib.suppress(Exception):
                proc.wait(timeout=10)
    parts = [logf.read_text(errors="replace").strip()]
    for log in sorted([*work.glob("[0-9]*.log"), *datadir.glob("log/*.log")]):
        parts.append(f"[{log.name}] {log.read_text(errors='replace').strip()}")
    return CliRun(
        None if timed_out else proc.returncode,
        timed_out,
        "\n".join(p for p in parts if p),
        time.monotonic() - t0,
    )


def explain_failure(returncode: int | None, log: str) -> str:
    for pattern, text in _KNOWN_ERRORS:
        if re.search(pattern, log, re.IGNORECASE):
            reason = text
            break
    else:
        reason = "dilimleme başarısız"
    tail = " | ".join(ln.strip() for ln in log.splitlines()[-4:] if ln.strip())[-400:]
    return f"{reason} (çıkış kodu {returncode})" + (f": {tail}" if tail else "")


def log_warnings(log: str, limit: int = 10) -> tuple[str, ...]:
    seen: list[str] = []
    for ln in log.splitlines():
        if re.search(r"\bwarn(ing)?\b", ln, re.IGNORECASE):
            t = re.sub(r"^\[[^\]]*\]\s*", "", ln.strip())[:300]
            if t and t not in seen:
                seen.append(t)
    return tuple(seen[:limit])
