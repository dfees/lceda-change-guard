"""Two-layer copper evidence. Connectivity is computed from geometry, independent of net labels."""
from dataclasses import dataclass
from itertools import combinations
from math import hypot, isfinite


MARGIN = 0.05  # mil. Indeterminate contacts at the geometry tolerance downgrade the comparison.
COPPER = (1, 2)


class Unverified(ValueError):
    """The available native geometry cannot establish a full partition."""


def need(test, message):
    if not test:
        raise Unverified(message)


def number(value):
    need(type(value) in (int, float) and isfinite(value) and abs(value) <= 1_000_000, "坐标或尺寸不完整")
    return float(value)


def xy(values):
    need(isinstance(values, (tuple, list)) and len(values) == 2, "坐标不是二维点")
    return tuple(map(number, values))


def gap(a, b):
    return hypot(a[0] - b[0], a[1] - b[1])


def edges(points):
    if len(points) < 3:
        return [(points[0], points[-1])]
    return list(zip(points, (*points[1:], points[0]), strict=True))


def point_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    if length == 0:
        return gap(p, a)
    t = min(1.0, max(0.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length))
    return gap(p, (a[0] + dx * t, a[1] + dy * t))


def side(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def segment_gap(a, b, c, d):
    overlap = all(max(min(a[i], b[i]), min(c[i], d[i])) <= min(max(a[i], b[i]), max(c[i], d[i]))
                  for i in (0, 1))
    if overlap and side(a, b, c) * side(a, b, d) <= 0 and side(c, d, a) * side(c, d, b) <= 0:
        return 0.0
    return min(point_segment(a, c, d), point_segment(b, c, d),
               point_segment(c, a, b), point_segment(d, a, b))


def inside(p, rect):
    return rect[0][0] <= p[0] <= rect[2][0] and rect[0][1] <= p[1] <= rect[2][1]


@dataclass(frozen=True)
class Shape:
    id: str
    kind: str
    layers: tuple
    points: tuple
    radius: float = 0.0
    drill: float = 0.0

    def facts(self):
        return {"id": self.id, "kind": self.kind, "layers": self.layers,
                "points": self.points, "radius": self.radius, "drillRadius": self.drill}


def contact(a, b):
    if not set(a.layers).intersection(b.layers):
        return False
    if a.kind == b.kind == "pad":
        dx, dy = (min(a.points[2][i], b.points[2][i]) - max(a.points[0][i], b.points[0][i]) for i in (0, 1))
        if min(dx, dy) < -MARGIN:
            return False
        return True if min(dx, dy) > MARGIN else None

    touches_interior = (
        (a.kind == "pad" and any(inside(p, a.points) for p in b.points)) or
        (b.kind == "pad" and any(inside(p, b.points) for p in a.points))
    )
    distance = 0.0 if touches_interior else min(
        segment_gap(sa, sb, ta, tb) for sa, sb in edges(a.points) for ta, tb in edges(b.points)
    )
    overlap = a.radius + b.radius - distance
    if overlap < -MARGIN:
        return False
    if overlap <= MARGIN or (a.drill and b.drill):
        return None
    # Copper cannot be inferred if the entire opposing geometry is in the via bore.
    for via, other in ((a, b), (b, a)):
        if via.drill:
            far = max(gap(via.points[0], p) for p in other.points) + other.radius
            if far < via.drill - MARGIN:
                return False
            if far <= via.drill + MARGIN:
                return None
    return True


def primitive(kind, row):
    identity = row.get("id")
    need(isinstance(identity, str) and identity, "原生铜图元缺少唯一标识")
    if kind == "track":
        a, b = xy(row["a"]), xy(row["b"])
        width = number(row["width"])
        need(row["layer"] in COPPER and a != b and width > 0, "走线图元不在支持范围")
        return Shape(identity, kind, (row["layer"],), tuple(sorted((a, b))), width / 2)
    point = xy((row["x"], row["y"]))
    if kind == "via":
        outer, drill = number(row["diameter"]) / 2, number(row["drill"]) / 2
        need(row["viaType"] == 0 and not row["blindRule"] and 0 < drill < outer, "仅支持已核验的贯通圆过孔")
        return Shape(identity, kind, COPPER, (point,), outer, drill)
    native = row["shape"]
    need(row["layer"] in COPPER and row["padType"] == 0 and not row["hole"] and not row["special"]
         and isinstance(native, list) and len(native) == 4 and native[0] == "RECT" and native[3] == 0
         and number(row["rotation"]) % 90 == 0, "仅支持核验过的直角旋转矩形表贴焊盘")
    w, h = number(native[1]) / 2, number(native[2]) / 2
    need(w > 0 and h > 0, "焊盘宽高无效")
    if row["rotation"] % 180:
        w, h = h, w
    x, y = point
    bounds = ((x-w, y-h), (x+w, y-h), (x+w, y+h), (x-w, y+h))
    return Shape(identity, kind, (row["layer"],), bounds)


def section(raw, key):
    node = raw[key]
    need(node.get("status") == "ok", f"原生 {key} 数据不可用：{node.get('reason', '缺少结果')}")
    return node["value"]


def normalized(raw, snapshot):
    board, = snapshot["boards"]
    pcb = board["pcb"]
    expected = {"projectUuid": snapshot["project"]["uuid"], "pcbUuid": pcb["uuid"]}
    need(raw["before"] == expected == raw["after"] and raw["units"] == "mil", "铜取证的工程、文档或单位不符")
    stackup = section(raw, "stackup")
    copper_layers = [row["layerId"] for row in stackup["layers"] if row["kind"] == "copper"]
    need(copper_layers == [1, 2], "物理叠层超出已核验的两铜层范围")
    native_sets = {kind: section(raw, plural) for kind, plural in (("pad", "pads"), ("track", "tracks"), ("via", "vias"))}
    need(sum(map(len, native_sets.values())) <= 1000, "铜图元数量超出本轮验证范围")
    shapes = {}
    observed = {}
    for kind, rows in native_sets.items():
        for row in rows:
            shape = primitive(kind, row)
            need(shape.id not in shapes, "铜图元标识重复")
            shapes[shape.id] = shape
            census_layer = 12 if kind == "via" else shape.layers[0]
            observed[shape.id] = ({"pad": "Pad", "track": "Line", "via": "Via"}[kind], census_layer)
    census = section(raw, "census")
    need(set(census) == {"1", "2", "12"}, "原生图元清单缺少铜层范围")
    matches = {}
    component_ids = {row["id"] for row in pcb["components"]["items"]}
    for layer, rows in census.items():
        for row in rows:
            native_id, kind = row["primitiveId"], row["type"]
            need(row["layerId"] == int(layer), "原生图元图层不一致")
            if kind == "Component":
                need(native_id in component_ids, "原生组件清单与快照不一致")
                continue
            need(kind in ("Line", "Pad", "Via"), f"铜层有未支持图元 {kind} {native_id}")
            need(native_id not in matches, "原生铜图元清单有重复")
            matches[native_id] = (kind, int(layer))
    need(matches == observed, "原生铜图元清单与逐类型几何返回不一致")
    need(pcb["components"]["status"] == pcb["pads"]["status"] == "ok", "PCB 逻辑快照缺少焊盘")
    tags = lambda row: (row["number"], row.get("net") or None)
    all_pads = {row["id"]: tags(row) for row in pcb["pads"]["items"]}
    need(all_pads == {row["id"]: tags(row) for row in native_sets["pad"]} and all_pads,
         "原生几何焊盘与 PCB 快照的焊盘证据不一致")
    labels = {}
    for component in pcb["components"]["items"]:
        need(component["pads"]["status"] == "ok", "组件焊盘集合缺失")
        for pad in component["pads"]["items"]:
            need(pad["id"] not in labels and all_pads.get(pad["id"]) == tags(pad), "焊盘角色或标识歧义")
            labels[pad["id"]] = f"{component['designator']}.{pad['number']}" if component["designator"] else pad["id"]
    for identity in all_pads:
        labels.setdefault(identity, identity)
    need(len(set(labels.values())) == len(labels), "同一位号的焊盘编号有多个物理端点")
    return shapes, {identity: {"pin": label, "net": all_pads[identity][1]} for identity, label in labels.items()}


def partitions(raw, snapshot):
    shapes, pads = normalized(raw, snapshot)
    parents = {key: key for key in shapes}

    def root(key):
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    joins = []
    for a, b in combinations(shapes.values(), 2):
        hit = contact(a, b)
        need(hit is not None, f"铜接触落在不确定范围 {a.id} / {b.id}")
        if hit:
            parents[root(a.id)] = root(b.id)
            joins.append(sorted((a.id, b.id)))
    groups = {}
    for identity, row in pads.items():
        groups.setdefault(root(identity), []).append(row)
    return {"status": "verified_two_layer_geometry", "padGroups": sorted(
                (sorted(items, key=lambda row: row["pin"]) for items in groups.values()), key=lambda rows: rows[0]["pin"]),
            "objects": {key: shape.facts() for key, shape in shapes.items()},
            "geometricContacts": sorted(joins)}


def copper_delta(before_layout, after_layout, before, after):
    try:
        old, new = partitions(before_layout, before), partitions(after_layout, after)
    except (Unverified, TypeError, AttributeError, KeyError, ValueError, OverflowError) as error:
        return {"status": "not_verified", "reason": str(error)}

    old_names = {pad["pin"] for group in old["padGroups"] for pad in group}
    new_names = {pad["pin"] for group in new["padGroups"] for pad in group}
    common = old_names & new_names

    def pairs(groups):
        return {tuple(sorted(pair)) for group in groups
                for pair in combinations([row["pin"] for row in group if row["pin"] in common], 2)}

    def crossing(pcb):
        return [group for group in pcb["padGroups"] if len({pad["net"] for pad in group if pad["net"]}) > 1]

    a, b = pairs(old["padGroups"]), pairs(new["padGroups"])
    objects = sorted(identity for identity in old["objects"].keys() | new["objects"].keys()
                     if old["objects"].get(identity) != new["objects"].get(identity))
    return {"status": "verified_two_layer_geometry", "before": old, "after": new,
            "mergedPairs": sorted(b - a), "splitPairs": sorted(a - b),
            "padsAdded": sorted(new_names - old_names), "padsRemoved": sorted(old_names - new_names),
            "geometryChanges": [{"id": key, "before": old["objects"].get(key), "after": new["objects"].get(key)}
                                for key in objects],
            "crossNetCopperBefore": crossing(old), "crossNetCopperAfter": crossing(new)}
