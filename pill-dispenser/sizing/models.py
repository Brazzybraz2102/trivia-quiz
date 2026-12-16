"""Export STL files from the OpenSCAD models."""
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sizing.pills import Geometry

MODELS = Path(__file__).resolve().parent.parent / "models"
PER_TUBE = ("tube", "disc", "flap")
SHARED = ("body", "funnel", "tray", "panel")


def _scad_value(x) -> str:
    if isinstance(x, str):
        return f'"{x}"'
    return f"{round(x, 3):g}"


def _tubes_define(geoms: list[Geometry]) -> str:
    rows = []
    for g in geoms:
        vals = (g.tube_shape, g.tube_l, g.tube_w, g.pocket_shape, g.pocket_l, g.pocket_w,
                g.pocket_depth, g.disc_thickness, g.edge)
        rows.append("[" + ",".join(_scad_value(v) for v in vals) + "]")
    return "TUBES=[" + ",".join(rows) + "]"


def _jobs(geoms: list[Geometry], parts) -> list[tuple[str, str, int | None]]:
    jobs = []
    for part in parts:
        if part in SHARED:
            jobs.append((part, f"{part}.stl", None))
            continue
        for n, g in enumerate(geoms, start=1):
            if part == "flap" and g.edge != "flap":
                continue
            jobs.append((part, f"{part}_{n}.stl", n))
    return jobs


def export_stls(geoms: list[Geometry], out_dir: Path, parts=None) -> list[Path]:
    """Render STL files into out_dir/stl. Returns their paths in a stable order."""
    exe = shutil.which("openscad")
    if not exe:
        raise RuntimeError("OpenSCAD is not installed. Install it with: sudo apt-get install -y openscad")
    stl_dir = Path(out_dir) / "stl"
    stl_dir.mkdir(parents=True, exist_ok=True)
    defines = ["-D", f"TUBE_COUNT={len(geoms)}", "-D", _tubes_define(geoms)]
    jobs = _jobs(geoms, parts or PER_TUBE + SHARED)

    def run(job):
        part, name, n = job
        out = stl_dir / name
        cmd = [exe, "--export-format", "asciistl", "-o", str(out), *defines]
        if n is not None:
            cmd += ["-D", f"i={n}"]
        cmd.append(str(MODELS / f"{part}.scad"))
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out.exists():
            raise RuntimeError(f"OpenSCAD failed on {name}:\n{res.stderr[-2000:]}")
        return out

    with ThreadPoolExecutor() as pool:
        return list(pool.map(run, jobs))
