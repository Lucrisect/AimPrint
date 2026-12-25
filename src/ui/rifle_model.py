"""
rifle_model
把 GLB（glTF 2.0 二进制）解成纯数字，交给 boot_gl 上传 GPU。

只覆盖枪模型用到的子集：单场景、node 只带 translation / scale（不能带旋转 /
矩阵）、POSITION 与 NORMAL 支持 float32 或归一化 short（KHR_mesh_quantization）、
索引 ushort / uint、无贴图无 sparse。别的特性一概不认，遇上就抛异常，由调用方
决定还要不要画枪。

解出来的顶点已经是「展示空间」：整体包围盒居中到原点、绕 Y 轴转四分之一圈让
枪口指向 +X、单位为米。放到世界里要放大多少倍留给调用方，这里只交代几何本身。
整个模块不碰 Qt，可以单独计时。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import json
import math
import struct
from array import array
from typing import NamedTuple

GLB_MAGIC = 0x46546C67       # "glTF"
CHUNK_JSON = 0x4E4F534A      # "JSON"
CHUNK_BIN = 0x004E4942       # "BIN\0"

# 顶点交错布局：位置 3 + 法线 3，逐顶点 6 个 float
VERTEX_FLOATS = 6
VERTEX_BYTES = VERTEX_FLOATS * 4

# componentType → (array 类型码, 单分量字节数, 归一化除数)。0 表示本身就是浮点
_COMPONENT = {
    5120: ("b", 1, 127.0),
    5121: ("B", 1, 255.0),
    5122: ("h", 2, 32767.0),
    5123: ("H", 2, 65535.0),
    5125: ("I", 4, 4294967295.0),
    5126: ("f", 4, 0.0),
}
_WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}
_SIGNED = ("b", "h")


class RifleMaterial(NamedTuple):
    """一份材质的渲染参数：PBR 三件套外加自发光与透射比例。"""

    name: str
    base_color: tuple
    metallic: float
    roughness: float
    emissive: tuple
    transmission: float


class RiflePart(NamedTuple):
    """一个 primitive：交错顶点流 + 索引 + 材质下标。"""

    vertices: array
    indices: array
    material: int


class Rifle:
    """一次解析的产物：能直接摊到 GPU 上的顶点流，加上材质表与包围盒。"""

    __slots__ = ("parts", "materials", "bbox", "length")

    def __init__(self, parts, materials, bbox, length):
        self.parts = parts
        self.materials = materials
        # 包围盒取的是转轴与居中之前的模型空间，单位为米，方便核对素材本身
        self.bbox = bbox           # ((xmin, ymin, zmin), (xmax, ymax, zmax))
        self.length = length       # 枪管长度（原 z 跨度，米），调用方据此定世界放大倍数

    def point_cloud(self, count=90):
        """从顶点里等距抽一小把位置，给围绕枪身的那圈飘浮粒子用。

        顶点本身就在展示空间，调用方拿同一个模型矩阵变换即可，粒子自然贴着枪走。
        """
        total = sum(len(part.vertices) // VERTEX_FLOATS for part in self.parts)
        if not total:
            return []
        stride = max(1, total // max(1, count)) * VERTEX_FLOATS
        points = []
        for part in self.parts:
            vertices = part.vertices
            for offset in range(0, len(vertices), stride):
                points.append((vertices[offset], vertices[offset + 1], vertices[offset + 2]))
        return points


def _read_glb(path):
    """拆 GLB 的两块：JSON 与 BIN。返回值直接给后面用，不做任何校验以外的加工。"""
    with open(path, "rb") as handle:
        blob = handle.read()
    if len(blob) < 20:
        raise ValueError(f"GLB 太短：{path}")
    magic, version, length = struct.unpack_from("<III", blob, 0)
    if magic != GLB_MAGIC:
        raise ValueError(f"不是 GLB 文件：{path}")
    if version != 2:
        raise ValueError(f"只认 glTF 2.0，这份是 {version}：{path}")

    gltf, binary, offset = None, b"", 12
    # 块长按文件头里声明的总长截断：后面跟着的填充字节不算数据
    while offset + 8 <= min(length, len(blob)):
        chunk_length, chunk_type = struct.unpack_from("<II", blob, offset)
        start = offset + 8
        chunk = blob[start:start + chunk_length]
        offset = start + chunk_length
        if chunk_type == CHUNK_JSON and gltf is None:
            gltf = json.loads(chunk.decode("utf-8"))
        elif chunk_type == CHUNK_BIN and not binary:
            binary = chunk
    if gltf is None:
        raise ValueError(f"GLB 缺少 JSON 块：{path}")
    if not binary:
        raise ValueError(f"GLB 缺少 BIN 块：{path}")
    return gltf, binary


def _buffer_window(gltf, binary, accessor, size, width):
    """取 accessor 在 BIN 里的原始字节窗口与步长（按分量计）。"""
    view = gltf["bufferViews"][accessor["bufferView"]]
    if view.get("byteStride") and view["byteStride"] % size:
        raise ValueError("byteStride 不是分量大小的整数倍")
    stride = view.get("byteStride") or width * size
    start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    count = accessor["count"]
    # 末尾按「最后一个元素本身」截断：交错布局的填充可能超出 bufferView 声明的长度
    span = binary[start:start + (count - 1) * stride + width * size]
    return span, stride // size, count


def _columns(gltf, binary, index):
    """读一个顶点 accessor，返回每个分量各一条 array('f')。

    量化属性在这里还原：short 除以 32767、byte 除以 127、无符号按满量程折算，
    有符号的下限截到 -1。byteStride 比元素本身宽时（这份素材是 16 字节装 3 个
    short 加 2 字节对齐）按步长跳着取，不能当成紧凑数组读。
    """
    accessor = gltf["accessors"][index]
    component = accessor["componentType"]
    if component not in _COMPONENT:
        raise ValueError(f"不支持的 componentType：{component}")
    code, size, divisor = _COMPONENT[component]
    width = _WIDTH.get(accessor["type"])
    if width is None:
        raise ValueError(f"不支持的 accessor 类型：{accessor['type']}")

    span, step, count = _buffer_window(gltf, binary, accessor, size, width)
    if not count:
        return [array("f") for _ in range(width)]
    raw = array(code)
    raw.frombytes(span)

    columns = []
    for offset in range(width):
        values = raw[offset::step]
        if not divisor:
            columns.append(array("f", values))
        elif code in _SIGNED:
            scale = 1.0 / divisor
            columns.append(array("f", [max(value * scale, -1.0) for value in values]))
        else:
            scale = 1.0 / divisor
            columns.append(array("f", [value * scale for value in values]))
    return columns


def _indices(gltf, binary, index):
    """索引单独读：不用归一化，按原始整型取出来再转 uint32，省掉一趟浮点转换。"""
    accessor = gltf["accessors"][index]
    code, size, _divisor = _COMPONENT[accessor["componentType"]]
    if code == "f":
        raise ValueError("索引不能是浮点型")
    span, step, count = _buffer_window(gltf, binary, accessor, size, 1)
    raw = array(code)
    raw.frombytes(span)
    if step == 1:
        return array("I", raw)
    return array("I", raw[::step])


def _material(source):
    """把 glTF 材质压成渲染要用的几个标量。"""
    pbr = source.get("pbrMetallicRoughness") or {}
    color = pbr.get("baseColorFactor") or (1.0, 1.0, 1.0, 1.0)
    emissive = source.get("emissiveFactor") or (0.0, 0.0, 0.0)
    extensions = source.get("extensions") or {}
    transmission = extensions.get("KHR_materials_transmission") or {}
    return RifleMaterial(
        name=source.get("name", ""),
        base_color=(float(color[0]), float(color[1]), float(color[2])),
        metallic=max(0.0, min(1.0, float(pbr.get("metallicFactor", 1.0)))),
        roughness=max(0.02, min(1.0, float(pbr.get("roughnessFactor", 1.0)))),
        emissive=(float(emissive[0]), float(emissive[1]), float(emissive[2])),
        transmission=max(0.0, min(1.0, float(transmission.get("transmissionFactor", 0.0)))),
    )


def _build_part(positions, normals, indices, offset, scale, material, center):
    """把一份 primitive 按 node 的 T/S 落到模型空间，再换到展示空间并交错打包。"""
    ox, oy, oz = offset
    sx, sy, sz = scale
    cx, cy, cz = center
    count = len(positions[0])
    vertices = array("f", bytes(VERTEX_BYTES * count))

    # 位置：先按 node 的位移/缩放落到模型空间，再减包围盒中心。绕 Y 轴转四分之一圈
    # 让原来的 +Z（枪口）指向 +X：(x, y, z) → (z, y, −x)，与画面里「枪口朝右」一致。
    vertices[0::6] = array("f", [value * sz + oz - cz for value in positions[2]])
    vertices[1::6] = array("f", [value * sy + oy - cy for value in positions[1]])
    vertices[2::6] = array("f", [cx - (value * sx + ox) for value in positions[0]])

    # 法线用逆缩放还原：非等比缩放会把方向拉歪，再逐顶点归一。转轴与位置同一个
    # 四分之一圈，(nx, ny, nz) → (nz, ny, −nx)。
    ix = 1.0 / sx if sx else 1.0
    iy = 1.0 / sy if sy else 1.0
    iz = 1.0 / sz if sz else 1.0
    lengths = [math.sqrt((a * ix) ** 2 + (b * iy) ** 2 + (c * iz) ** 2) or 1.0
               for a, b, c in zip(normals[0], normals[1], normals[2])]
    vertices[3::6] = array("f", [c * iz / n for c, n in zip(normals[2], lengths)])
    vertices[4::6] = array("f", [b * iy / n for b, n in zip(normals[1], lengths)])
    vertices[5::6] = array("f", [-a * ix / n for a, n in zip(normals[0], lengths)])
    return RiflePart(vertices, indices, material)


def load_rifle(path):
    """读 GLB 并返回 Rifle。文件问题抛 OSError，结构不认识抛 ValueError。"""
    gltf, binary = _read_glb(path)
    nodes = gltf.get("nodes") or []
    meshes = gltf.get("meshes") or []
    materials = [_material(item) for item in gltf.get("materials") or ()]
    if not nodes:
        raise ValueError("GLB 里没有节点")

    scenes = gltf.get("scenes") or []
    if scenes:
        roots = scenes[gltf.get("scene") or 0].get("nodes") or []
    else:
        children = {child for node in nodes for child in node.get("children") or ()}
        roots = [index for index in range(len(nodes)) if index not in children]
    if not roots:
        raise ValueError("GLB 里没有可用的根节点")

    # 一趟走完父链，把每个 primitive 的原始分量与变换收下来，顺便算整模包围盒。
    # 先收后变换是因为居中要用全局包围盒，而各节点的位移要等父链乘完才知道。
    queue = [(index, (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)) for index in roots]
    pending = []
    low = [math.inf] * 3
    high = [-math.inf] * 3
    while queue:
        index, parent_offset, parent_scale = queue.pop()
        node = nodes[index]
        if "matrix" in node or "rotation" in node:
            raise ValueError("节点带旋转 / 矩阵，这一版解析器不支持")
        node_scale = node.get("scale") or (1.0, 1.0, 1.0)
        node_offset = node.get("translation") or (0.0, 0.0, 0.0)
        # glTF 的 TRS 是父级先作用：缩放逐级相乘，位移要先被父级缩放放大再叠加
        scale = tuple(parent_scale[i] * node_scale[i] for i in range(3))
        offset = tuple(parent_offset[i] + parent_scale[i] * node_offset[i] for i in range(3))

        if "mesh" in node:
            for primitive in meshes[node["mesh"]].get("primitives") or ():
                attributes = primitive.get("attributes") or {}
                if "POSITION" not in attributes or "NORMAL" not in attributes:
                    continue
                positions = _columns(gltf, binary, attributes["POSITION"])
                normals = _columns(gltf, binary, attributes["NORMAL"])
                if "indices" in primitive:
                    indices = _indices(gltf, binary, primitive["indices"])
                else:
                    indices = array("I", range(len(positions[0])))
                pending.append((positions, normals, indices, offset, scale,
                                primitive.get("material", 0)))
                for axis in range(3):
                    a = min(positions[axis]) * scale[axis] + offset[axis]
                    b = max(positions[axis]) * scale[axis] + offset[axis]
                    low[axis] = min(low[axis], a, b)
                    high[axis] = max(high[axis], a, b)

        for child in node.get("children") or ():
            queue.append((child, offset, scale))

    if not pending:
        raise ValueError("GLB 里没有带顶点的 primitive")
    if not math.isfinite(low[0]) or high[2] <= low[2]:
        raise ValueError("模型包围盒退化")

    center = [(low[i] + high[i]) * 0.5 for i in range(3)]
    parts = [_build_part(item[0], item[1], item[2], item[3], item[4], item[5], center)
             for item in pending]
    # length 取原始 z 跨度（枪管轴向），转轴之后长边落在 x 上，但长度不变
    return Rifle(parts, materials, (tuple(low), tuple(high)), high[2] - low[2])
