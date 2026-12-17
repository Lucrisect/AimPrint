"""
render
标定场景的渲染辅助：把训练场同一套光照着色器挂到复用来的手枪视图模型上，
再叠一层屏幕暗角；方格房间本身走顶点色/贴图直出，不需要光照。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from panda3d.core import (CardMaker, GeomNode, PNMImage, SamplerState, Shader,
                          Texture, TransparencyAttrib, Vec3)

from src.range.render import LIT_FS, LIT_VS, OVERLAY_FS, OVERLAY_VS
from src.range.scene import CAMERA_POS


def _white_texture():
    pnm = PNMImage(4, 4, 3)
    pnm.fill(1.0, 1.0, 1.0)
    tex = Texture("calib-white")
    tex.load(pnm)
    tex.setMagfilter(SamplerState.FT_nearest)
    tex.setMinfilter(SamplerState.FT_nearest)
    return tex


class CalibRenderer:
    """只负责把手枪挂上光照 shader 并维护其世界矩阵，外加暗角后期。"""

    def __init__(self, base, viewmodel):
        self.base = base
        self.render = base.render
        self.viewmodel = viewmodel
        self._lit = Shader.make(Shader.SL_GLSL, vertex=LIT_VS, fragment=LIT_FS)
        self._overlay = Shader.make(Shader.SL_GLSL, vertex=OVERLAY_VS,
                                    fragment=OVERLAY_FS)
        self._white = _white_texture()
        self._geoms = []

        root = self.render
        root.setShaderInput("u_cam", Vec3(CAMERA_POS[0], CAMERA_POS[1], CAMERA_POS[2]))
        root.setShaderInput("u_fog_col", Vec3(0.018, 0.024, 0.034))
        root.setShaderInput("u_fog_density", 0.010)
        root.setShaderInput("u_fill_pos", Vec3(0.55, 0.75, 2.55))
        root.setShaderInput("u_fill_col", Vec3(0.52, 0.50, 0.48))

        for geom in self.viewmodel.gun.findAllMatches("**/+GeomNode"):
            geom.setShader(self._lit)
            textures = geom.findAllTextures()
            geom.setShaderInput("u_tex", textures[0] if textures else self._white)
            geom.setShaderInput("u_vm", 1.0)
            self._geoms.append(geom)
        self._add_overlay()
        self.update()

    def _add_overlay(self):
        cm = CardMaker("calib-vignette")
        cm.setFrame(-1, 1, -1, 1)
        overlay = self.base.render2d.attachNewNode(cm.generate())
        overlay.setShader(self._overlay)
        overlay.setTransparency(TransparencyAttrib.MAlpha)
        overlay.setDepthTest(False)
        overlay.setDepthWrite(False)
        overlay.setLightOff()
        overlay.setBin("fixed", 80)

    def update(self):
        for geom in self._geoms:
            geom.setShaderInput("u_model", geom.getMat(self.render))
            scale = geom.getColorScale()
            if scale is None:
                geom.setShaderInput("u_tint", Vec3(1.0, 1.0, 1.0))
            else:
                geom.setShaderInput("u_tint", Vec3(scale[0], scale[1], scale[2]))
