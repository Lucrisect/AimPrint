"""
models
靶场模型库：加载 assets/range 下的 BAM（CC0 场景与武器模型离线转换），按需复制节点。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

import os
import sys

from panda3d.core import Filename, PNMImage, SamplerState, Texture

_FX_TEXTURES = {}


def _is_compiled():
    return bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()


def asset_dir():
    """assets/range 目录：打包后随 exe 分发，开发时在项目根。"""
    here = os.path.dirname(os.path.abspath(__file__))
    project = os.path.dirname(os.path.dirname(os.path.dirname(here)))
    candidates = []
    if _is_compiled():
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "assets", "range"))
    candidates.append(os.path.join(project, "assets", "range"))
    candidates.append(os.path.join(os.getcwd(), "assets", "range"))
    if not _is_compiled():
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(sys.argv[0] or ".")), "assets", "range"))
    for path in candidates:
        if os.path.exists(os.path.join(path, "foundation.bam")):
            return path
    return candidates[0]


def load_fx_texture(name):
    """加载 assets/range 下的特效贴图（光晕、光条、阴影、弹道光带），带缓存。"""
    cached = _FX_TEXTURES.get(name)
    if cached is not None:
        return cached
    path = os.path.join(asset_dir(), name + ".png")
    if not os.path.exists(path):
        raise FileNotFoundError(f"靶场贴图缺失：{path}")
    image = PNMImage(Filename.fromOsSpecific(path))
    texture = Texture(name)
    texture.load(image)
    texture.setMagfilter(SamplerState.FT_linear)
    texture.setMinfilter(SamplerState.FT_linear)
    texture.setWrapU(SamplerState.WM_clamp)
    texture.setWrapV(SamplerState.WM_clamp)
    _FX_TEXTURES[name] = texture
    return texture


class ModelLibrary:
    """一次加载、多次复制；模型几何与贴图共享，复制只是新增节点。"""

    def __init__(self, loader):
        self._loader = loader
        self.dir = asset_dir()
        self._protos = {}

    def prototype(self, name):
        proto = self._protos.get(name)
        if proto is None:
            path = os.path.join(self.dir, name + ".bam")
            if not os.path.exists(path):
                raise FileNotFoundError(f"靶场模型缺失：{path}")
            proto = self._loader.loadModel(Filename.fromOsSpecific(path))
            if not proto or proto.isEmpty():
                raise RuntimeError(f"靶场模型加载失败：{path}")
            proto.setLightOff()
            self._protos[name] = proto
        return proto

    def add(self, name, parent, pos=(0.0, 0.0, 0.0), hpr=(0.0, 0.0, 0.0),
            scale=1.0, tint=None):
        node = self.prototype(name).copyTo(parent)
        node.setHpr(*hpr)
        if isinstance(scale, (tuple, list)):
            node.setScale(*scale)
        else:
            node.setScale(scale)
        node.setPos(*pos)
        if tint is not None:
            node.setColorScale(tint[0], tint[1], tint[2], 1.0)
        return node
