"""
thanks_view
设置页·致谢：贡献者名单（开发者 / 合作者 / 赞助者，带 GitHub 头像与主页链接），
以及训练场景与模型素材的作者、来源与许可信息。

Copyright (c) 2026 Lucrisect · github.com/Lucrisect
"""

from PySide6.QtCore import (QAbstractAnimation, QEasingCurve, QPointF, QRect,
                            QRectF, Qt, QUrl, QVariantAnimation)
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontMetrics,
                           QPainter, QPainterPath, QPen, QPixmap)

from src.core import collaborators
from src.core.i18n import tr
from src.ui import theme
from src.ui.settings_base import CONTENT_PAD, SettingsPage
from src.ui.widgets import ui_font

CARD_ROWS = (
    ("thanks.models_label", "thanks.models"),
    ("thanks.pistol_label", "thanks.pistol"),
)

GROUPS = (
    ("developer", "thanks.group_developer"),
    ("collaborator", "thanks.group_collaborator"),
    ("sponsor", "thanks.group_sponsor"),
)

VIEW_TOP = 136.0
VIEW_BOTTOM = 58.0
AVATAR_PX = 36.0
TILE_H = 52.0
TILE_GAP_X = 12.0
TILE_GAP_Y = 8.0
TILE_MIN_W = 176.0
GROUP_TITLE_H = 14.0
GROUP_TITLE_GAP = 12.0
GROUP_GAP = 24.0
CARD_PAD_LEFT = 24.0
CARD_PAD_RIGHT = 22.0
CARD_PAD_TOP = 14.0
CARD_PAD_BOTTOM = 14.0
CARD_HEADER_H = 16.0
CARD_HEADER_GAP = 10.0
CARD_ROW_GAP = 6.0
CARD_LABEL_GAP = 14.0
CARD_FOOTER_GAP = 18.0
SCROLL_STEP = 64.0

WRAP_FLAGS = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft |
                 Qt.AlignmentFlag.AlignTop)


def _grid_cols(width):
    return max(1, int((width + TILE_GAP_X) // (TILE_MIN_W + TILE_GAP_X)))


def _tile_width(width, cols):
    return (width - TILE_GAP_X * (cols - 1)) / cols


def _wrapped_height(text, font, width):
    return QFontMetrics(font).boundingRect(QRect(0, 0, int(width), 10000),
                                           WRAP_FLAGS, text).height()


class ThanksView(SettingsPage):
    """致谢页：与“常规 / 关于”同级，列出贡献者与模型素材署名。"""

    def __init__(self, parent=None):
        super().__init__("thanks", parent)
        self._people = []
        self._hover_person = -1
        self._hits = []
        self._avatar_cache = {}
        self._scroll = 0.0
        self._scroll_target = 0.0
        self._scroll_anim = None
        self._max_scroll = 0.0
        self.set_collaborators(collaborators.load())

    # ---------- 数据 ----------

    def set_collaborators(self, people):
        people = list(people or [])
        if people == self._people:
            return
        self._people = people
        self._hover_person = -1
        self._avatar_cache.clear()
        self._scroll = self._scroll_target = 0.0
        self._max_scroll = 0.0
        self._stop_scroll()
        self.update()

    def refresh_avatars(self):
        """后台头像下载完成后重新读取缓存。"""
        self._avatar_cache.clear()
        self.update()

    # ---------- 布局 ----------

    def _build_layout(self, area):
        x0 = area.left() + CONTENT_PAD
        w = max(0.0, area.right() - CONTENT_PAD - x0)

        intro_h = _wrapped_height(tr("thanks.intro"), ui_font(12), w)
        y = intro_h + 24.0

        buckets = {key: [] for key, _label in GROUPS}
        for index, person in enumerate(self._people):
            group = collaborators.CLASSIFY_GROUP.get(person.get("classify"))
            if group in buckets:
                buckets[group].append((index, person))
        cols = _grid_cols(w)
        tile_w = _tile_width(w, cols)

        groups = []
        for group_key, label_key in GROUPS:
            members = buckets[group_key]
            if not members:
                continue
            rows = (len(members) + cols - 1) // cols
            tiles_top = y + GROUP_TITLE_H + GROUP_TITLE_GAP
            height = (GROUP_TITLE_H + GROUP_TITLE_GAP + rows * TILE_H
                      + (rows - 1) * TILE_GAP_Y)
            groups.append({
                "key": group_key,
                "label_key": label_key,
                "people": members,
                "top": y,
                "tiles_top": tiles_top,
                "height": height,
            })
            y += height + GROUP_GAP

        card = self._build_card(x0, w)
        card["top"] = y
        y += card["height"]

        footer_line_y = y + CARD_FOOTER_GAP
        footer_text_y = footer_line_y + 14.0
        footer_h = _wrapped_height(tr("thanks.footer"), ui_font(12), w)
        return {
            "x0": x0,
            "w": w,
            "intro_h": intro_h,
            "groups": groups,
            "cols": cols,
            "tile_w": tile_w,
            "card": card,
            "footer_line_y": footer_line_y,
            "footer_text_y": footer_text_y,
            "footer_h": footer_h,
            "height": footer_text_y + footer_h + 24.0,
        }

    @staticmethod
    def _build_card(x0, w):
        """模型素材卡：标题 + 两行（模型 / 手枪）署名，高度按换行后的文字量计算。"""
        label_font = ui_font(11, QFont.Weight.DemiBold, 0.6)
        body_font = ui_font(12)
        label_w = max(QFontMetrics(label_font).horizontalAdvance(tr(key))
                      for key, _body in CARD_ROWS)
        body_x = x0 + CARD_PAD_LEFT + label_w + CARD_LABEL_GAP
        body_w = max(80.0, w - (CARD_PAD_LEFT + label_w + CARD_LABEL_GAP) - CARD_PAD_RIGHT)
        rows = []
        row_top = CARD_PAD_TOP + CARD_HEADER_H + CARD_HEADER_GAP
        for label_key, body_key in CARD_ROWS:
            height = _wrapped_height(tr(body_key), body_font, body_w)
            rows.append({
                "label_key": label_key,
                "body_key": body_key,
                "top": row_top,
                "height": height,
                "body_x": body_x,
                "body_w": body_w,
            })
            row_top += height + CARD_ROW_GAP
        return {
            "rows": rows,
            "label_w": label_w,
            "height": row_top - CARD_ROW_GAP + CARD_PAD_BOTTOM,
        }

    # ---------- 绘制 ----------

    def _paint_content(self, painter, area):
        self._paint_content_header(painter, area, tr("thanks.title"))
        layout = self._build_layout(area)
        h = self.height()
        viewport = QRectF(area.left(), VIEW_TOP, area.width(),
                          max(0.0, h - VIEW_BOTTOM - VIEW_TOP))
        if viewport.height() <= 0:
            self._hits = []
            self._max_scroll = 0.0
            return
        max_scroll = max(0.0, layout["height"] - viewport.height())
        if self._scroll > max_scroll:
            self._scroll = max_scroll
            self._scroll_target = max_scroll
            self._stop_scroll()
        self._max_scroll = max_scroll
        origin_y = VIEW_TOP - self._scroll

        x0 = layout["x0"]
        w = layout["w"]
        self._hits = []

        painter.save()
        painter.setClipRect(viewport)
        painter.translate(0.0, origin_y)

        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(x0, 0, w, layout["intro_h"]), WRAP_FLAGS,
                         tr("thanks.intro"))

        for group in layout["groups"]:
            self._paint_group(painter, layout, group, viewport, origin_y)

        self._paint_card(painter, layout)

        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.drawLine(QPointF(x0, layout["footer_line_y"]),
                         QPointF(x0 + w, layout["footer_line_y"]))
        painter.setFont(ui_font(12))
        painter.setPen(QColor(theme.TEXT_DIM))
        painter.drawText(QRectF(x0, layout["footer_text_y"], w, layout["footer_h"]),
                         WRAP_FLAGS, tr("thanks.footer"))
        painter.restore()

        if max_scroll > 0.0:
            self._paint_scrollbar(painter, area, layout, viewport, max_scroll)

        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QRectF(area.left(), h - 44, area.width(), 20),
                         Qt.AlignmentFlag.AlignCenter, "© 2026 Lucrisect")

    def _paint_group(self, painter, layout, group, viewport, origin_y):
        x0 = layout["x0"]
        top = group["top"]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.ACCENT))
        painter.drawRoundedRect(QRectF(x0, top + 1, 2.5, GROUP_TITLE_H - 1), 1.2, 1.2)

        label_font = ui_font(12, QFont.Weight.DemiBold, 0.6)
        label = tr(group["label_key"])
        painter.setFont(label_font)
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0 + 12, top + 12), label)
        label_w = QFontMetrics(label_font).horizontalAdvance(label)

        painter.setFont(ui_font(11))
        painter.setPen(QColor(theme.TEXT_FAINT))
        painter.drawText(QPointF(x0 + 12 + label_w + 8, top + 12),
                         str(len(group["people"])))

        cols = layout["cols"]
        tile_w = layout["tile_w"]
        tiles_top = group["tiles_top"]
        for row_index in range((len(group["people"]) + cols - 1) // cols):
            for col in range(cols):
                slot = row_index * cols + col
                if slot >= len(group["people"]):
                    break
                index, person = group["people"][slot]
                rect = QRectF(x0 + col * (tile_w + TILE_GAP_X),
                              tiles_top + row_index * (TILE_H + TILE_GAP_Y),
                              tile_w, TILE_H)
                self._paint_person(painter, rect, index, person)
                view_rect = rect.translated(0.0, origin_y).intersected(viewport)
                if view_rect.width() > 0 and view_rect.height() > 0:
                    self._hits.append((view_rect, index))

    def _paint_person(self, painter, rect, index, person):
        hover = index == self._hover_person
        if hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 7))
            painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)

        cx = rect.left() + 8 + AVATAR_PX / 2
        cy = rect.center().y()
        circle = QRectF(cx - AVATAR_PX / 2, cy - AVATAR_PX / 2, AVATAR_PX, AVATAR_PX)

        pixmap = self._avatar_pixmap(person)
        if pixmap is not None:
            clip = QPainterPath()
            clip.addEllipse(circle)
            painter.save()
            painter.setClipPath(clip, Qt.ClipOperation.IntersectClip)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawPixmap(circle, pixmap, QRectF(pixmap.rect()))
            painter.restore()
            if hover:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(theme.ACCENT_HI), 1.2))
                painter.drawEllipse(circle.adjusted(0.6, 0.6, -0.6, -0.6))
        else:
            painter.setPen(QPen(QColor(theme.ACCENT if hover else theme.EDGE), 1))
            painter.setBrush(QColor(255, 255, 255, 10))
            painter.drawEllipse(circle)
            initial = (person.get("name") or "?")[:1].upper()
            painter.setFont(ui_font(14, QFont.Weight.DemiBold))
            painter.setPen(QColor(theme.ACCENT_HI))
            painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, initial)

        text_left = rect.left() + 8 + AVATAR_PX + 10
        text_w = max(0.0, rect.right() - 8 - text_left)
        name = person.get("name") or ""
        login = collaborators.github_login(person.get("url"))
        handle = f"@{login}" if login else person.get("url", "").split("://", 1)[-1].split("/", 1)[0]

        name_font = ui_font(13, QFont.Weight.Medium)
        name_text = QFontMetrics(name_font).elidedText(
            name, Qt.TextElideMode.ElideRight, int(text_w))
        painter.setFont(name_font)
        painter.setPen(QColor(theme.ACCENT_HI if hover else theme.TEXT))
        if handle:
            painter.drawText(QPointF(text_left, cy - 1), name_text)
            handle_font = ui_font(11)
            handle_text = QFontMetrics(handle_font).elidedText(
                handle, Qt.TextElideMode.ElideRight, int(text_w))
            painter.setFont(handle_font)
            painter.setPen(QColor(theme.ACCENT if hover else theme.TEXT_DIM))
            painter.drawText(QPointF(text_left, cy + 14), handle_text)
        else:
            painter.drawText(QPointF(text_left, cy + 4.5), name_text)

    def _paint_card(self, painter, layout):
        x0 = layout["x0"]
        w = layout["w"]
        card = layout["card"]
        top = card["top"]
        box = QRectF(x0, top, w, card["height"])
        painter.setPen(QPen(QColor(theme.EDGE), 1))
        painter.setBrush(QColor(theme.PANEL))
        painter.drawRoundedRect(box, 12, 12)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.ACCENT))
        painter.drawRoundedRect(
            QRectF(box.left() + 1, top + CARD_PAD_TOP + 1, 2.5, CARD_HEADER_H - 1),
            1.2, 1.2)
        painter.setFont(ui_font(12, QFont.Weight.DemiBold, 0.6))
        painter.setPen(QColor(theme.ACCENT_HI))
        painter.drawText(QPointF(x0 + CARD_PAD_LEFT, top + CARD_PAD_TOP + 12),
                         tr("thanks.assets_label"))

        label_font = ui_font(11, QFont.Weight.DemiBold, 0.6)
        body_font = ui_font(12)
        body_ascent = QFontMetrics(body_font).ascent()
        for row in card["rows"]:
            row_top = top + row["top"]
            painter.setFont(label_font)
            painter.setPen(QColor(theme.TEXT_DIM))
            painter.drawText(QPointF(x0 + CARD_PAD_LEFT, row_top + body_ascent),
                             tr(row["label_key"]))
            painter.setFont(body_font)
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(QRectF(row["body_x"], row_top, row["body_w"], row["height"]),
                             WRAP_FLAGS, tr(row["body_key"]))

    def _paint_scrollbar(self, painter, area, layout, viewport, max_scroll):
        thumb_h = max(36.0, viewport.height() * viewport.height() / layout["height"])
        travel = viewport.height() - thumb_h
        thumb_top = viewport.top() + travel * self._scroll / max_scroll
        x = min(area.right() - 16.0, layout["x0"] + layout["w"] + 14.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 10))
        painter.drawRoundedRect(QRectF(x, viewport.top(), 4, viewport.height()), 2, 2)
        painter.setBrush(QColor(theme.EDGE_HI))
        painter.drawRoundedRect(QRectF(x, thumb_top, 4, thumb_h), 2, 2)

    def _avatar_pixmap(self, person):
        login = collaborators.github_login(person.get("url"))
        if not login:
            return None
        if login in self._avatar_cache:
            return self._avatar_cache[login]
        path = collaborators.avatar_path(person.get("url"))
        pixmap = QPixmap(str(path)) if path is not None and path.exists() else None
        if pixmap is None or pixmap.isNull():
            self._avatar_cache[login] = None
            return None
        pixmap = pixmap.scaled(int(AVATAR_PX * 2), int(AVATAR_PX * 2),
                               Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                               Qt.TransformationMode.SmoothTransformation)
        self._avatar_cache[login] = pixmap
        return pixmap

    # ---------- 交互 ----------

    def _person_at(self, pos):
        for rect, index in self._hits:
            if rect.contains(pos):
                return index
        return -1

    def retranslate(self):
        super().retranslate()
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update()

    def _stop_scroll(self):
        if self._scroll_anim is not None:
            self._scroll_anim.stop()
            self._scroll_anim = None

    def _scroll_to(self, target):
        target = float(target)
        self._scroll_target = target
        self._stop_scroll()
        start = self._scroll
        if abs(target - start) < 0.25:
            self._scroll = target
            self.update()
            return
        anim = QVariantAnimation(self)
        anim.setStartValue(start)
        anim.setEndValue(target)
        anim.setDuration(int(min(420, max(110, abs(target - start) * 1.2))))
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.valueChanged.connect(self._on_scroll_value)
        anim.finished.connect(self._on_scroll_finished)
        self._scroll_anim = anim
        anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)

    def _on_scroll_value(self, value):
        self._scroll = float(value)
        self.update()

    def _on_scroll_finished(self):
        self._scroll_anim = None

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if self._max_scroll > 0.0 and delta:
            step = delta / 120.0 * SCROLL_STEP
            target = max(0.0, min(self._scroll_target - step, self._max_scroll))
            self._scroll_to(target)
            event.accept()
            return
        super().wheelEvent(event)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        index = self._person_at(event.position())
        if index != self._hover_person:
            self._hover_person = index
            self.update()
        if index >= 0:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def leaveEvent(self, event):
        if self._hover_person != -1:
            self._hover_person = -1
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            index = self._person_at(event.position())
            if index >= 0:
                QDesktopServices.openUrl(QUrl(self._people[index]["url"]))
                event.accept()
                return
        super().mousePressEvent(event)
