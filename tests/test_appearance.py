"""Testes de aparência: validação, persistência, tema, diálogo e integração ao vivo."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from loveyoursong.app import configure_startup_scale, create_app, resolve_startup_ui_scale
from loveyoursong.core.appearance import (
    DEFAULT_APPEARANCE,
    INT_RANGES,
    fit_ui_scale_to_screen,
    sanitize_appearance,
    suggest_ui_scale,
    ui_scale_factor,
)
from loveyoursong.core.lrc import parse_lrc_text
from loveyoursong.core.store import Store
from loveyoursong.ui import theme
from loveyoursong.ui.appearance_dialog import AppearanceDialog
from loveyoursong.ui.main_window import MainWindow


class _FakePlayer(QObject):
    positionChanged = Signal(int)
    durationChanged = Signal(int)
    playingChanged = Signal(bool)
    ended = Signal()
    errorOccurred = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.loaded: str | None = None
        self.duration_ms = 180_000
        self._position = 0
        self._playing = False
        self._volume = 85

    def load(self, path) -> None:
        self.loaded = str(path)
        self._position = 0
        self._playing = False
        self.durationChanged.emit(self.duration_ms)

    def unload(self) -> None:
        self.loaded = None
        self._playing = False

    def shutdown(self) -> None:
        self._playing = False

    def has_media(self) -> bool:
        return self.loaded is not None

    def play(self) -> None:
        self._playing = True
        self.playingChanged.emit(True)

    def pause(self) -> None:
        self._playing = False
        self.playingChanged.emit(False)

    def stop(self) -> None:
        self._playing = False
        self.playingChanged.emit(False)

    def toggle(self) -> None:
        if self._playing:
            self.pause()
        else:
            self.play()

    def seek(self, ms: int) -> None:
        self._position = max(0, int(ms))
        self.positionChanged.emit(self._position)

    def skip(self, delta_ms: int) -> None:
        self.seek(self._position + int(delta_ms))

    def set_volume(self, percent: int) -> None:
        self._volume = int(percent)

    def volume(self) -> int:
        return self._volume

    def position(self) -> int:
        return self._position

    def duration(self) -> int:
        return self.duration_ms

    def is_playing(self) -> bool:
        return self._playing


@pytest.fixture(scope="module")
def qapp():
    app = create_app([])
    yield app
    theme.configure(DEFAULT_APPEARANCE, app)


@pytest.fixture
def make_window(qapp, tmp_path):
    created: list[MainWindow] = []

    def factory():
        store = Store(tmp_path / f"data{len(created)}" / "store.json")
        player = _FakePlayer()
        window = MainWindow(store, player=player, autostart=False)
        window.show()
        qapp.processEvents()
        created.append(window)
        return window, store, player

    yield factory
    for window in created:
        window._save_timer.stop()
        window._tick_timer.stop()
        window.close()
    theme.configure(DEFAULT_APPEARANCE, qapp)
    qapp.processEvents()


# ------------------------------------------------------------------ núcleo
def test_appearance_defaults_sanitization_and_scale_helpers() -> None:
    assert sanitize_appearance(None) == DEFAULT_APPEARANCE
    assert sanitize_appearance("lixo") == DEFAULT_APPEARANCE

    dirty = {
        "ui_scale": 137,
        "accent": "  #5ad8b5 ",
        "lyrics_font": "  Georgia  ",
        "lyrics_size": 999,
        "lyrics_line_spacing": 1,
        "lyrics_panel_opacity": -20,
        "menu_font_size": "17",
        "lyrics_active_color": "#abcdef",
        "lyrics_highlight_color": "roxo",
        "menu_bg": "#123456",
        "menu_text": 123,
        "desconhecido": True,
    }
    clean = sanitize_appearance(dirty)
    assert set(clean) == set(DEFAULT_APPEARANCE)
    assert clean["ui_scale"] == 125  # escolhe a opção conhecida mais próxima
    assert clean["accent"] == "#5AD8B5"
    assert clean["lyrics_font"] == "Georgia"
    assert clean["lyrics_size"] == INT_RANGES["lyrics_size"][1]
    assert clean["lyrics_line_spacing"] == INT_RANGES["lyrics_line_spacing"][0]
    assert clean["lyrics_panel_opacity"] == 0
    assert clean["menu_font_size"] == 17
    assert clean["lyrics_active_color"] == "#ABCDEF"
    assert clean["lyrics_highlight_color"] == DEFAULT_APPEARANCE["lyrics_highlight_color"]
    assert clean["menu_bg"] == "#123456"
    assert clean["menu_text"] == DEFAULT_APPEARANCE["menu_text"]

    assert sanitize_appearance({"ui_scale": "auto"})["ui_scale"] == 0
    assert sanitize_appearance({"ui_scale": 93})["ui_scale"] == 90
    assert ui_scale_factor(0) == 1.0
    assert ui_scale_factor(125) == 1.25
    assert ui_scale_factor(200) == 2.0

    assert suggest_ui_scale(1366) == 100
    assert suggest_ui_scale(1920) == 100
    assert suggest_ui_scale(2560) == 125
    assert suggest_ui_scale(3840) == 200
    assert suggest_ui_scale(0) == 100


def test_appearance_store_defaults_partial_persistence_and_legacy_file(tmp_path: Path) -> None:
    path = tmp_path / "store.json"
    store = Store(path)
    assert store.appearance == DEFAULT_APPEARANCE

    saved = store.set_appearance(
        {
            "ui_scale": 150,
            "accent": "#5ad8b5",
            "lyrics_size": 135,
            "lyrics_active_color": "#ff00aa",
            "lyrics_panel_opacity": 75,
            "lyrics_font": "Georgia",
            "menu_font_size": 16,
            "menu_bg": "#203040",
            "menu_hover_bg": "#invalida",
        }
    )
    assert saved["ui_scale"] == 150
    assert saved["accent"] == "#5AD8B5"
    assert saved["lyrics_size"] == 135
    assert saved["lyrics_active_color"] == "#FF00AA"
    assert saved["lyrics_font"] == "Georgia"
    assert saved["menu_font_size"] == 16
    assert saved["menu_bg"] == "#203040"
    assert saved["menu_hover_bg"] == DEFAULT_APPEARANCE["menu_hover_bg"]
    # Campos não enviados continuam no padrão.
    assert saved["lyrics_other_color"] == DEFAULT_APPEARANCE["lyrics_other_color"]
    assert saved["lyrics_line_spacing"] == 100
    store.save()

    reloaded = Store(path).appearance
    assert reloaded == saved

    # Store antigo, sem a chave "appearance", carrega os padrões.
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"version": 3, "folders": ["C:/Musicas"]}), encoding="utf-8")
    old_store = Store(legacy)
    assert old_store.appearance == DEFAULT_APPEARANCE

    # Valores corrompidos no JSON não quebram a inicialização.
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps({"appearance": ["nada", "a", "ver"]}), encoding="utf-8")
    assert Store(broken).appearance == DEFAULT_APPEARANCE


def test_startup_scale_resolution_and_environment(monkeypatch) -> None:
    assert resolve_startup_ui_scale({"ui_scale": 0}, logical_width=3840) == 200
    assert resolve_startup_ui_scale({"ui_scale": 0}, logical_width=2560) == 125
    assert resolve_startup_ui_scale({"ui_scale": 0}, logical_width=1920) == 100
    assert resolve_startup_ui_scale({"ui_scale": 150}, logical_width=3840) == 150
    assert resolve_startup_ui_scale({"ui_scale": 200}, logical_width=1366) == 200

    monkeypatch.delenv("QT_SCALE_FACTOR", raising=False)
    assert configure_startup_scale({"ui_scale": 125}, logical_width=1920) == 125
    assert os.environ["QT_SCALE_FACTOR"] == "1.25"
    assert configure_startup_scale({"ui_scale": 100}, logical_width=1920) == 100
    assert "QT_SCALE_FACTOR" not in os.environ
    assert configure_startup_scale({"ui_scale": 0}, logical_width=3840) == 200
    assert os.environ["QT_SCALE_FACTOR"] == "2"

    # Em um monitor 1920x1032 (área útil), escalas muito altas são limitadas
    # para que a janela principal mínima caiba inteira dentro da tela.
    assert fit_ui_scale_to_screen(200, 1920, 1032) == 150
    assert fit_ui_scale_to_screen(175, 1920, 1032) == 150
    assert fit_ui_scale_to_screen(150, 1920, 1032) == 150
    assert fit_ui_scale_to_screen(125, 1920, 1032) == 125
    assert fit_ui_scale_to_screen(90, 1920, 1032) == 90
    assert fit_ui_scale_to_screen(200, 3840, 2112) == 200
    assert configure_startup_scale({"ui_scale": 200}, logical_width=1920, logical_height=1032) == 150
    assert os.environ["QT_SCALE_FACTOR"] == "1.5"


def test_window_fit_and_dialog_scale_hint(qapp) -> None:
    from loveyoursong.ui.window_fit import center_window_on_screen

    theme.configure(DEFAULT_APPEARANCE, qapp)
    dialog = AppearanceDialog(None, DEFAULT_APPEARANCE)
    dialog._work_area = (1920.0, 1032.0)
    dialog._suggested_scale = suggest_ui_scale(1920.0)
    dialog.show()
    center_window_on_screen(dialog)
    qapp.processEvents()
    try:
        screen = dialog.screen() or qapp.primaryScreen()
        avail = screen.availableGeometry()
        assert dialog.frameGeometry().width() <= avail.width()
        assert dialog.frameGeometry().height() <= avail.height()

        dialog._scale_combo.setCurrentIndex(dialog._scale_combo.findData(200))
        assert "limitado a 150%" in dialog._scale_hint.text()
        dialog._scale_combo.setCurrentIndex(dialog._scale_combo.findData(125))
        assert "limitado" not in dialog._scale_hint.text()
    finally:
        dialog.close()


# ------------------------------------------------------------------ tema
def test_theme_configure_updates_menus_accent_and_defaults(qapp) -> None:
    configured = {
        **DEFAULT_APPEARANCE,
        "accent": "#5AD8B5",
        "menu_font_size": 18,
        "menu_bg": "#203040",
        "menu_text": "#E0E8F4",
        "menu_hover_bg": "#334455",
        "menu_hover_text": "#FFFFFF",
        "menu_border": "#556677",
        "menu_separator": "#445566",
    }
    try:
        active = theme.configure(configured, qapp)
        assert active["accent"] == "#5AD8B5"
        assert active["menu_font_size"] == 18
        assert theme.appearance() == active
        assert theme.ACCENT == "#5AD8B5"
        assert theme.ACCENT != "#FFB454"
        assert theme.ACCENT_HOVER != "#FFC372"
        assert theme.ACCENT_INK in ("#1B1305", "#FFFFFF")

        qss = qapp.styleSheet()
        assert "background-color: #203040" in qss
        assert "color: #E0E8F4" in qss
        assert "background-color: #334455" in qss
        assert "color: #FFFFFF" in qss
        assert "border: 1px solid #556677" in qss
        assert "font-size: 18px" in qss
        assert theme.ACCENT in qss
    finally:
        theme.configure(DEFAULT_APPEARANCE, qapp)

    assert theme.ACCENT == "#FFB454"
    assert theme.ACCENT_HOVER == "#FFC372"
    assert theme.ACCENT_INK == "#1B1305"
    assert "font-size: 12px" in qapp.styleSheet()


# ------------------------------------------------------------------ diálogo
def test_appearance_dialog_sections_live_preview_validation_and_reset(qapp) -> None:
    theme.configure(DEFAULT_APPEARANCE, qapp)
    dialog = AppearanceDialog(None, DEFAULT_APPEARANCE)
    dialog.show()
    qapp.processEvents()
    try:
        assert dialog.windowTitle() == "Aparência e acessibilidade"
        assert dialog.current_section() == "interface"
        assert [dialog._nav.item(row).text() for row in range(dialog._nav.count())] == [
            "Interface",
            "Leitor de letras",
            "Menus",
            "Tags",
        ]

        # Escala automática detecta a tela (offscreen normalmente 800x800 ou 1920x1080).
        auto_index = dialog._scale_combo.findData(0)
        assert auto_index >= 0
        assert "Automático" in dialog._scale_combo.itemText(auto_index)
        dialog._scale_combo.setCurrentIndex(dialog._scale_combo.findData(125))
        assert dialog.settings()["ui_scale"] == 125

        dialog.select_section("lyrics")
        assert dialog.current_section() == "lyrics"
        dialog.slider("lyrics_size").set_value(145, emit=True)
        dialog.slider("lyrics_line_spacing").set_value(135, emit=True)
        dialog.slider("lyrics_panel_opacity").set_value(82, emit=True)
        dialog.color_field("lyrics_active_color").set_color("#ff00aa", emit=True)
        dialog.color_field("lyrics_highlight_color").set_color("#00C8FF", emit=True)
        dialog.color_field("lyrics_panel_color").set_color("#112233", emit=True)

        preview = dialog._preview.settings()
        assert preview["lyrics_size"] == 145
        assert preview["lyrics_line_spacing"] == 135
        assert preview["lyrics_panel_opacity"] == 82
        assert preview["lyrics_active_color"] == "#FF00AA"
        assert preview["lyrics_highlight_color"] == "#00C8FF"
        assert preview["lyrics_panel_color"] == "#112233"

        dialog.select_section("menus")
        assert dialog.current_section() == "menus"
        dialog.slider("menu_font_size").set_value(17, emit=True)
        dialog.color_field("menu_bg").set_color("#203040", emit=True)
        dialog.color_field("menu_hover_text").set_color("#AABBCC", emit=True)
        assert dialog.settings()["menu_font_size"] == 17
        assert dialog.settings()["menu_bg"] == "#203040"
        assert dialog._preview.settings()["menu_hover_text"] == "#AABBCC"

        # Campo hexadecimal válido atualiza ao digitar; inválido não altera a prévia.
        field = dialog.color_field("menu_text")
        field._edit.setText("#12")
        assert field.is_valid() is False
        assert field.value() == ""
        assert dialog.settings()["menu_text"] == DEFAULT_APPEARANCE["menu_text"]
        assert dialog._preview.settings()["menu_text"] == DEFAULT_APPEARANCE["menu_text"]
        field._edit.setText("#F0E0D0")
        assert field.is_valid() is True
        assert field.value() == "#F0E0D0"
        assert dialog.settings()["menu_text"] == "#F0E0D0"
        assert dialog._preview.settings()["menu_text"] == "#F0E0D0"

        # Restaurar padrão volta todos os controles e a prévia.
        dialog.restore_defaults()
        assert dialog.settings() == DEFAULT_APPEARANCE
        assert dialog._preview.settings() == DEFAULT_APPEARANCE
        assert dialog.slider("lyrics_size").value() == 100
        assert dialog.color_field("menu_bg").value() == DEFAULT_APPEARANCE["menu_bg"]
        assert dialog._scale_combo.currentData() == 0

        dialog.select_section(2)
        assert dialog.current_section() == "menus"
    finally:
        dialog.close()


# ------------------------------------------------------------------ janela
def test_main_window_applies_appearance_live_and_persists(qapp, make_window) -> None:
    window, store, _player = make_window()
    lyrics = parse_lrc_text(
        "[00:01.00]Primeira linha\n[00:04.00]Segunda linha\n[00:07.00]Terceira linha\n",
        source="teste",
    )
    window.now_page.set_lyrics(lyrics)
    window.show_now_playing()
    qapp.processEvents()
    view = window.now_page.lyrics_view

    base_font = view._font_size
    assert base_font > 0
    view.set_position(2000)
    expected_past_default = view._text_alpha(0)
    expected_next_default = view._text_alpha(1)

    desired = {
        **DEFAULT_APPEARANCE,
        "ui_scale": 125,
        "accent": "#5AD8B5",
        "lyrics_font": "Georgia",
        "lyrics_size": 140,
        "lyrics_line_spacing": 120,
        "lyrics_active_color": "#FF00AA",
        "lyrics_highlight_color": "#00C8FF",
        "lyrics_next_color": "#00FF00",
        "lyrics_past_color": "#1122FF",
        "lyrics_other_color": "#CCCCCC",
        "lyrics_plain_color": "#EEEEEE",
        "lyrics_panel_color": "#112233",
        "lyrics_panel_opacity": 80,
        "menu_font_size": 16,
        "menu_bg": "#123456",
        "menu_text": "#F1F2F3",
        "menu_hover_bg": "#234567",
        "menu_hover_text": "#FFFFFF",
        "menu_border": "#345678",
        "menu_separator": "#456789",
    }
    applied = window.apply_appearance(desired)
    qapp.processEvents()

    assert applied["lyrics_size"] == 140
    assert applied["lyrics_font"] == "Georgia"
    assert store.appearance["lyrics_size"] == 140
    assert store.appearance["accent"] == "#5AD8B5"
    assert Store(store.path).appearance["lyrics_size"] == 140
    assert Store(store.path).appearance["menu_bg"] == "#123456"
    assert store.appearance["ui_scale"] == 125

    # Acento e folha de estilo global mudam na hora.
    assert theme.ACCENT == "#5AD8B5"
    assert theme.ACCENT_HOVER != "#FFC372"
    assert "#5AD8B5" in window.sidebar._brand_name.text()
    assert "#5AD8B5" in qapp.styleSheet()
    qss = qapp.styleSheet()
    assert "background-color: #123456" in qss
    assert "font-size: 16px" in qss
    assert "color: #F1F2F3" in qss
    assert "background-color: #234567" in qss
    assert "border: 1px solid #345678" in qss

    # Leitor de letras: fonte, tamanho, entrelinhas e cores ativos.
    assert view._layout_font.family() == "Georgia"
    assert view._font_size == pytest.approx(base_font * 1.40, rel=0.02)
    assert view._line_gap == pytest.approx(max(14.0, view._font_size * 0.98 * 1.20), rel=0.02)
    assert window.now_page._artist_label._color == theme.color(theme.ACCENT_HOVER)
    panel_style = window.now_page._lyrics_card.styleSheet()
    assert "rgba(17, 34, 51, 0.800)" in panel_style

    view.set_position(5000)
    past_color, past_alpha = view._text_alpha(0)
    next_color, next_alpha = view._text_alpha(2)
    assert past_color.name().upper() == "#1122FF" and past_alpha == 92
    assert next_color.name().upper() == "#00FF00" and next_alpha == 176
    # As cores padrão anteriores não estão mais ativas.
    assert past_color.name().upper() != expected_past_default[0].name().upper()
    assert next_color.name().upper() != expected_next_default[0].name().upper()

    # Voltar ao padrão restaura tudo em tempo real.
    window.apply_appearance(DEFAULT_APPEARANCE, persist=False)
    qapp.processEvents()
    assert theme.ACCENT == "#FFB454"
    assert view._font_size == pytest.approx(base_font, rel=0.02)
    assert "#FFB454" in window.sidebar._brand_name.text()
    assert "font-size: 12px" in qapp.styleSheet()


def test_sidebar_settings_button_shortcut_and_dialog_apply(qapp, make_window, monkeypatch) -> None:
    import loveyoursong.ui.main_window as main_window_module

    window, store, _player = make_window()
    calls: list[str] = []

    class RejectingDialog:
        def __init__(self, parent, current):
            self.parent = parent
            self.current = current
            calls.append("open")

        def exec(self):
            return QDialog.DialogCode.Rejected

        def settings(self):
            return self.current

    monkeypatch.setattr(main_window_module, "AppearanceDialog", RejectingDialog)

    assert window.sidebar.settings_button.isVisible()
    window.sidebar.settingsRequested.connect(lambda: calls.append("signal"))
    window.sidebar.settings_button.click()
    assert calls.count("open") == 1
    assert "signal" in calls

    calls.clear()
    QTest.keyClick(window, Qt.Key.Key_Comma, Qt.KeyboardModifier.ControlModifier)
    assert calls == ["open"]

    # Aplicar pelo diálogo persiste e atualiza o app; escala diferente oferece reinício.
    class AcceptingDialog(RejectingDialog):
        def exec(self):
            return QDialog.DialogCode.Accepted

        def settings(self):
            return {
                **self.current,
                "ui_scale": 150,
                "lyrics_size": 130,
                "accent": "#7DB7FF",
            }

    monkeypatch.setattr(main_window_module, "AppearanceDialog", AcceptingDialog)
    offered: list[bool] = []
    monkeypatch.setattr(window, "_offer_restart_for_scale", lambda: offered.append(True))
    window.open_appearance_settings()
    assert offered == [True]
    assert window._store.appearance["ui_scale"] == 150
    assert window._store.appearance["lyrics_size"] == 130
    assert window._store.appearance["accent"] == "#7DB7FF"
    assert Store(store.path).appearance["lyrics_size"] == 130
    assert theme.ACCENT == "#7DB7FF"


def test_app_general_colors_update_theme_dialog_and_window_live(qapp, make_window) -> None:
    window, store, _player = make_window()
    custom = {
        **DEFAULT_APPEARANCE,
        "app_bg": "#101418",
        "app_sidebar_bg": "#161B22",
        "app_surface": "#1F2630",
        "app_field_bg": "#0D1117",
        "app_border": "#30363D",
        "app_text": "#F0F6FC",
        "app_text_soft": "#C9D1D9",
        "app_muted": "#8B949E",
        "app_faint": "#6E7681",
        "app_mint": "#3FB950",
        "app_danger": "#F85149",
    }

    dialog = AppearanceDialog(window, DEFAULT_APPEARANCE)
    try:
        for key in (
            "app_bg",
            "app_sidebar_bg",
            "app_surface",
            "app_field_bg",
            "app_border",
            "app_text",
            "app_text_soft",
            "app_muted",
            "app_faint",
            "app_mint",
            "app_danger",
        ):
            dialog.color_field(key).set_color(custom[key], emit=True)
            assert dialog.settings()[key] == custom[key]
            assert dialog._preview.settings()[key] == custom[key]
        dialog.restore_defaults()
        assert dialog.settings()["app_bg"] == DEFAULT_APPEARANCE["app_bg"]
    finally:
        dialog.close()

    applied = window.apply_appearance(custom)
    qapp.processEvents()
    assert applied["app_bg"] == "#101418"
    assert Store(store.path).appearance["app_bg"] == "#101418"
    assert theme.BG == "#101418"
    assert theme.SIDEBAR == "#161B22"
    assert theme.SURFACE == "#1F2630"
    assert theme.FIELD == "#0D1117"
    assert theme.BORDER == "#30363D"
    assert theme.TEXT == "#F0F6FC"
    assert theme.TEXT_SOFT == "#C9D1D9"
    assert theme.MUTED == "#8B949E"
    assert theme.FAINT == "#6E7681"
    assert theme.MINT == "#3FB950"
    assert theme.DANGER == "#F85149"

    qss = qapp.styleSheet()
    assert "#101418" in qss
    assert "#1F2630" in qss
    assert "#30363D" in qss
    assert "#F0F6FC" in qss
    assert "#F85149" in qss
    assert "#101418" in window._root.styleSheet()
    assert "#101418" in window._stack.styleSheet()
    assert "#30363D" in window.sidebar._tip_card.styleSheet()
    assert "#F0F6FC" in window._library_page._title.styleSheet()
    assert "#F0F6FC" in window._playlist_page._title.styleSheet()
    assert "#F0F6FC" in window.now_page._title_label.styleSheet()
    assert "#6E7681" in window.sidebar._version_label.styleSheet()

    window.apply_appearance(DEFAULT_APPEARANCE, persist=False)
    qapp.processEvents()
    assert theme.BG == DEFAULT_APPEARANCE["app_bg"]
    assert theme.TEXT == DEFAULT_APPEARANCE["app_text"]
    assert "#090E19" in window._root.styleSheet()
