"""Render a small scene and compare it with a stored picture, before an evaluation starts.

A GPU driver that OVRTX does not support, or one that renders wrongly, gives a policy wrong images and so a low score.
That is the host's problem, never the miner's, so it has to stop the run. Two checks:

* the driver is one that OVRTX's own list allows;
* the picture of a fixed scene matches ``render_reference.json`` in every tile. GPUs differ by a little noise, which
  the mean over a tile removes.

    python render_check.py                 # exit 0 when fine, 1 with a message when not
    python render_check.py --write         # store this machine's picture as the reference
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REFERENCE = Path(__file__).with_name("render_reference.json")
WIDTH, HEIGHT, TILE = 224, 126, 14
FRAMES = 24
# Largest allowed difference of a tile's mean color, and of all tiles together, on the 0-255 scale.
MAX_TILE, MAX_MEAN = 24.0, 6.0

BOX = """
        int[] faceVertexCounts = [4, 4, 4, 4, 4, 4]
        int[] faceVertexIndices = [0, 3, 2, 1, 4, 5, 6, 7, 0, 1, 5, 4, 1, 2, 6, 5, 2, 3, 7, 6, 3, 0, 4, 7]
        point3f[] points = [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
        uniform token subdivisionScheme = "none"
"""


def _box(name: str, position: tuple, half: tuple, color: tuple) -> str:
    return f"""
    def Mesh "{name}" (prepend apiSchemas = ["MaterialBindingAPI"])
    {{{BOX}
        rel material:binding = </World/{name}Look>
        double3 xformOp:translate = {position}
        float3 xformOp:scale = {half}
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:scale"]
    }}
    def Material "{name}Look"
    {{
        token outputs:surface.connect = </World/{name}Look/Surface.outputs:surface>
        def Shader "Surface"
        {{
            uniform token info:id = "UsdPreviewSurface"
            color3f inputs:diffuseColor = {color}
            float inputs:roughness = 0.6
            token outputs:surface
        }}
    }}
"""


def scene() -> str:
    """A table with three colored boxes under a dome and a sun. The camera looks down at 35 degrees."""
    return f"""#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Z"
)
def Xform "World"
{{
{_box("Table", (0.0, 0.0, -0.02), (0.6, 0.6, 0.02), (0.55, 0.42, 0.3))}
{_box("Red", (-0.2, 0.0, 0.05), (0.05, 0.05, 0.05), (0.75, 0.06, 0.05))}
{_box("Green", (0.0, 0.12, 0.08), (0.05, 0.05, 0.08), (0.06, 0.6, 0.1))}
{_box("Blue", (0.2, -0.05, 0.04), (0.06, 0.06, 0.04), (0.06, 0.12, 0.75))}
    def DomeLight "Dome"
    {{
        float inputs:intensity = 600
        color3f inputs:color = (0.9, 0.95, 1)
    }}
    def DistantLight "Sun"
    {{
        float inputs:intensity = 1500
        float inputs:angle = 1
        float3 xformOp:rotateXYZ = (35, 20, 0)
        uniform token[] xformOpOrder = ["xformOp:rotateXYZ"]
    }}
    def Camera "Camera"
    {{
        float focalLength = 24
        float horizontalAperture = 20.955
        float verticalAperture = 11.787
        float2 clippingRange = (0.01, 100)
        double3 xformOp:translate = (0, -0.9, 0.65)
        float3 xformOp:rotateXYZ = (55, 0, 0)
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:rotateXYZ"]
    }}
}}
def Scope "Render"
{{
    def RenderProduct "Check" (prepend apiSchemas = ["OmniRtxSettingsCommonAdvancedAPI_1"])
    {{
        rel camera = </World/Camera>
        token[] omni:rtx:waitForEvents = ["AllLoadingFinished", "OnlyOnFirstRequest"]
        rel orderedVars = </Render/LdrColor>
        uniform int2 resolution = ({WIDTH}, {HEIGHT})
    }}
    def RenderVar "LdrColor"
    {{
        uniform string sourceName = "LdrColor"
    }}
}}
"""


def driver_problem(version: str, requirements: Path) -> str | None:
    """Why OVRTX's own list blocks the driver ``version``, or None."""
    text = re.sub(r"^\s*//.*$", "", requirements.read_text(encoding="utf-8"), flags=re.M)
    ranges = []

    def collect(node) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "linux-x86_64" and isinstance(value, list):
                    ranges.extend(value)
                else:
                    collect(value)
        elif isinstance(node, list):
            for value in node:
                collect(value)

    def number(limit: dict | None) -> tuple:
        return tuple((limit or {}).get(part, 0) for part in ("major", "minor", "patch"))

    collect(json.loads(re.sub(r",(\s*[}\]])", r"\1", text)))
    have = tuple(int(part) for part in (version.split(".") + ["0", "0"])[:3])
    for entry in ranges:
        if entry.get("blocked") and number(entry.get("min")) <= have < number(entry.get("max")):
            first, last = (".".join(map(str, number(entry.get(key)))) for key in ("min", "max"))
            return f"OVRTX does not support GPU driver {version} (blocked: {first} up to, not including, {last})"
    return None


def picture():
    """Mean color of every tile, shape [rows, columns, 3], on the 0-255 scale."""
    import numpy as np
    from ovrtx import Device, Renderer, RendererConfig

    renderer = Renderer(RendererConfig(log_level="error", log_file_path="/tmp/render_check.log"))
    renderer.open_usd_from_string(scene())
    image = None
    for _ in range(FRAMES):
        products = renderer.step({"/Render/Check"}, 1.0 / 60.0)
        for product in products.values():
            for frame in product.frames:
                for output in frame.render_vars.values():
                    with output.map(device=Device.CPU) as mapped:
                        image = np.from_dlpack(mapped).copy()
    if image is None:
        raise RuntimeError("the renderer returned no image")
    image = image.reshape(HEIGHT, WIDTH, -1)[..., :3].astype(np.float64)
    return image.reshape(HEIGHT // TILE, TILE, WIDTH // TILE, TILE, 3).mean(axis=(1, 3))


def difference_problem(tiles, reference) -> str | None:
    """Why the picture does not match, or None."""
    import numpy as np

    difference = np.abs(np.asarray(tiles) - np.asarray(reference)).max(axis=-1)
    worst, mean = float(difference.max()), float(difference.mean())
    if worst > MAX_TILE or mean > MAX_MEAN:
        return (
            f"the test picture differs from the reference by {worst:.1f} in the worst tile (limit {MAX_TILE:g}) and "
            f"{mean:.1f} on average (limit {MAX_MEAN:g})"
        )
    print(f"[render check] ok: worst tile {worst:.1f}, average {mean:.1f}")
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="store this machine's picture as the reference")
    args = parser.parse_args()

    import ovrtx

    query = ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"]
    version = subprocess.run(query, capture_output=True, text=True, check=True).stdout.split()[0]
    problem = driver_problem(version, Path(ovrtx.__file__).parent / "bin" / "driver-requirements.json")
    if problem is None:
        tiles = picture()
        if args.write:
            REFERENCE.write_text(json.dumps(tiles.round(1).tolist()) + "\n", encoding="utf-8")
            print(f"[render check] wrote {REFERENCE}")
            return 0
        problem = difference_problem(tiles, json.loads(REFERENCE.read_text(encoding="utf-8")))
    if problem:
        print(f"[render check] {problem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
