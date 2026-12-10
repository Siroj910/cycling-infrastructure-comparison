"""Study area and grid: 8 km core square, 1 km buffer, cells numbered from the south-west corner (row by row)."""
import hashlib, json
from dataclasses import dataclass
from typing import Any

from pyproj import Transformer
from shapely.geometry import box

from . import config as C


@dataclass
class Area:
    city: str
    x0: float
    y0: float
    core_half: float = C.CORE_HALF_M
    context_half: float = C.CONTEXT_HALF_M
    transformer: Any = None

    @classmethod
    def for_city(cls, city):
        c = C.CITIES[city]
        t = Transformer.from_crs(4326, c["epsg"], always_xy=True)
        x0, y0 = t.transform(c["lon"], c["lat"])
        return cls(city, x0, y0, transformer=t)

    @property
    def core(self):
        return box(self.x0 - self.core_half, self.y0 - self.core_half, self.x0 + self.core_half, self.y0 + self.core_half)

    @property
    def context(self):
        h = self.context_half
        return box(self.x0 - h, self.y0 - h, self.x0 + h, self.y0 + h)

    def cells_per_side(self, size=C.CELL_M):
        return int(round(2 * self.core_half / size))

    def cell_box(self, cell_id, size=C.CELL_M):
        n = self.cells_per_side(size)
        row, col = divmod(cell_id, n)
        xmin, ymin = self.x0 - self.core_half + col * size, self.y0 - self.core_half + row * size
        return box(xmin, ymin, xmin + size, ymin + size)

    def cell_ids_for_bounds(self, bounds, size=C.CELL_M):
        n = self.cells_per_side(size)
        xmin, ymin, xmax, ymax = bounds
        ox, oy = self.x0 - self.core_half, self.y0 - self.core_half
        c0, c1 = int((xmin - ox) // size), int((xmax - ox) // size)
        r0, r1 = int((ymin - oy) // size), int((ymax - oy) // size)
        c0 -= c0 > 0 and (xmin - ox) % size == 0    # a coordinate exactly on a border also touches the lower cell
        r0 -= r0 > 0 and (ymin - oy) % size == 0
        c0, c1, r0, r1 = max(0, c0), min(n - 1, c1), max(0, r0), min(n - 1, r1)
        return [r * n + c for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]

    def to_metric(self, lonlat):
        xs, ys = self.transformer.transform([p[0] for p in lonlat], [p[1] for p in lonlat])
        return list(zip(xs, ys))

    def in_core(self, x, y):
        return abs(x - self.x0) <= self.core_half and abs(y - self.y0) <= self.core_half

    def distance_to_context_edge(self, x, y):
        return self.context_half - max(abs(x - self.x0), abs(y - self.y0))

    def boundary_hash(self):
        spec = {"city": self.city, "x0": round(self.x0, 3), "y0": round(self.y0, 3),
                "core_half": self.core_half, "context_half": self.context_half, "cell_m": C.CELL_M}
        return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
