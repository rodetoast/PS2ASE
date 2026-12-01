import sys
import os
import json
import subprocess
import time
_STARTUP_ENTERED = time.perf_counter()
import shutil
import re
import uuid
import datetime
import traceback
import logging
import logging.handlers
import queue
import threading
import tempfile
from collections import deque
import winreg
import xml.etree.ElementTree as ET
import io


def close_bootloader_on_import_error():
    try:
        import pyi_splash
        pyi_splash.close()
    except Exception:
        pass


try:
    from PIL import Image
    from PySide6.QtWidgets import (QApplication, QMainWindow, QPushButton, QVBoxLayout,
                                   QWidget, QTextEdit, QLabel, QButtonGroup,
                                   QHBoxLayout, QGridLayout, QMessageBox, QFileDialog, QFileIconProvider, QDialog, QLineEdit, QFormLayout, QDialogButtonBox, QComboBox, QScrollArea, QSizePolicy, QLayout, QStackedWidget)
    from PySide6.QtCore import QTimer, QThread, QThreadPool, Signal, Slot, Qt, QUrl, QEventLoop, QLocale, QObject, QEvent, QSize, QFileInfo, QProcess, QLockFile
    from PySide6.QtGui import QFont, QFontDatabase, QColor, QPixmap, QDesktopServices, QPalette
    from bridge_visuals import NativeDarkCaption, OptionDiagram, OptionHelp, PixelPreview, PracticeDiagram, SegmentButton, tool_icon
    import win32com.client
    import pythoncom
except Exception:
    close_bootloader_on_import_error()
    raise

# ==========================================
# Job Transform Worker (비파괴 변환: Flip/Rotate 비동기 처리)
# ==========================================
class JobTransformWorker(QThread):
    transform_done = Signal()
    error = Signal(str)
    log = Signal(str)

    def __init__(self, job_path, flip_h, flip_v, angle):
        super().__init__()
        self.job_path = job_path
        self.flip_h = flip_h
        self.flip_v = flip_v
        self.angle = angle # 0, 90, 180, 270 (Clockwise)

    def run(self):
        try:
            self.log.emit(f"Applying transformation (Angle:{self.angle}, H:{self.flip_h}, V:{self.flip_v})...")
            backup_path = os.path.join(self.job_path, "_backup")
            meta_path = os.path.join(self.job_path, "metadata.json")
            layers_path = os.path.join(self.job_path, "layers")
            
            backup_meta = os.path.join(backup_path, "metadata.json")
            backup_layers = os.path.join(backup_path, "layers")

            # 1. 최초 1회 원본 백업 생성 (비파괴 유지)
            if not os.path.exists(backup_path):
                os.makedirs(backup_path)
                if os.path.exists(meta_path):
                    shutil.copy2(meta_path, backup_meta)
                if os.path.exists(layers_path):
                    shutil.copytree(layers_path, backup_layers)
                self.log.emit("✅ 원본 데이터를 안전하게 백업했습니다.")

            # 2. 항상 원본(Backup)에서 시작 (누적 오차 방지)
            if os.path.exists(backup_meta):
                shutil.copy2(backup_meta, meta_path)
            if os.path.exists(backup_layers):
                if os.path.exists(layers_path):
                    shutil.rmtree(layers_path)
                shutil.copytree(backup_layers, layers_path)

            if not self.flip_h and not self.flip_v and self.angle == 0:
                self.transform_done.emit()
                return

            with open(meta_path, "r", encoding="utf-8") as f:
                metadata = json.load(f)

            elements = metadata.get("elements") or metadata.get("layers", [])
            pixel_layers = [el for el in elements if el.get("type", "layer") == "layer"]
            
            if not pixel_layers:
                self.transform_done.emit()
                return

            # 원본 기준 바운딩 박스 계산
            min_x = min((l.get("x", 0) for l in pixel_layers))
            min_y = min((l.get("y", 0) for l in pixel_layers))
            max_x = max((l.get("x", 0) + l.get("width", 0) for l in pixel_layers))
            max_y = max((l.get("y", 0) + l.get("height", 0) for l in pixel_layers))
            bbox_w, bbox_h = max_x - min_x, max_y - min_y

            # 회전 후 가상의 바운딩 박스 크기
            new_bbox_w = bbox_h if self.angle in [90, 270] else bbox_w
            new_bbox_h = bbox_w if self.angle in [90, 270] else bbox_h

            from PIL import Image

            # 3. 레이어별 좌표 및 이미지 변환
            for el in elements:
                if el.get("type", "layer") == "layer":
                    orig_x, orig_y = el.get("x", 0), el.get("y", 0)
                    orig_w, orig_h = el.get("width", 0), el.get("height", 0)

                    # [3-1] 좌표 회전 (90도 단위 시계방향)
                    if self.angle == 90:
                        el["x"] = min_x + (bbox_h - (orig_y - min_y + orig_h))
                        el["y"] = min_y + (orig_x - min_x)
                        el["width"], el["height"] = orig_h, orig_w
                    elif self.angle == 180:
                        el["x"] = min_x + (bbox_w - (orig_x - min_x + orig_w))
                        el["y"] = min_y + (bbox_h - (orig_y - min_y + orig_h))
                    elif self.angle == 270:
                        el["x"] = min_x + (orig_y - min_y)
                        el["y"] = min_y + (bbox_w - (orig_x - min_x + orig_w))
                        el["width"], el["height"] = orig_h, orig_w

                    # [3-2] 좌표 반전 (회전된 좌표 기준)
                    if self.flip_h:
                        el["x"] = min_x + (new_bbox_w - (el["x"] - min_x + el["width"]))
                    if self.flip_v:
                        el["y"] = min_y + (new_bbox_h - (el["y"] - min_y + el["height"]))

                    # [3-3] 실제 이미지 변환
                    png_path = os.path.join(self.job_path, el.get("file", ""))
                    if os.path.exists(png_path):
                        with Image.open(png_path) as img:
                            # 회전
                            if self.angle == 90: img = img.transpose(Image.ROTATE_270)
                            elif self.angle == 180: img = img.transpose(Image.ROTATE_180)
                            elif self.angle == 270: img = img.transpose(Image.ROTATE_90)
                            # 반전
                            if self.flip_h: img = img.transpose(Image.FLIP_LEFT_RIGHT)
                            if self.flip_v: img = img.transpose(Image.FLIP_TOP_BOTTOM)
                            img.save(png_path)

            # 4. 수정된 메타데이터 저장
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(metadata, f, indent=4, ensure_ascii=False)

            self.transform_done.emit()
        except Exception as e:
            self.error.emit(f"Transform error: {str(e)}")

# ==========================================
# Preview Generator Worker (UI 멈춤 방지용 비동기 합성기)
# ==========================================
class PreviewGeneratorWorker(QThread):
    preview_ready = Signal(bytes, str) # Added job_id for validation
    preview_failed = Signal(str)

    def __init__(self, job_path, job_id):
        super().__init__()
        self.job_path = job_path
        self.job_id = job_id

    def run(self):
        try:
            # 1. 안전 장치: 작업이 완전히 끝났는지(status_done) 다시 한번 확인
            # 클립보드 감지는 빠르지만 파일 시스템 동기화 지연(Race condition) 방지
            done_file = os.path.join(self.job_path, "status_done.json")
            retry_count = 0
            while not os.path.exists(done_file) and retry_count < 10:
                time.sleep(0.1)
                retry_count += 1
                
            if not os.path.exists(done_file):
                self.preview_failed.emit("작업 완료(status_done) 파일을 찾을 수 없습니다.")
                return

            meta_path = os.path.join(self.job_path, "metadata.json")
            if not os.path.exists(meta_path):
                self.preview_failed.emit("metadata.json not found")
                return

            with open(meta_path, "r", encoding="utf-8") as f:
                metadata = json.load(f)

            elements = metadata.get("elements") or metadata.get("layers", [])
            if metadata.get("frame_mode") in ("folder_frames", "layer_frames"):
                elements = [el for el in elements if int(el.get("frame_index", 0) or 0) == 0]
            if not elements:
                self.preview_failed.emit("표시할 레이어가 없습니다.")
                return

            # 2. 계층 구조 평탄화 (Tree Flattening) 및 렌더 순서(Z-order) 결정
            # 단순히 index만 보면 다른 부모를 가진 형제들끼리 순서가 꼬임.
            # 트리 순회를 통해 Bottom -> Top 렌더링 리스트를 추출해야 함.
            tree_map = {}
            for el in elements:
                p_id = el.get("parent_id") or "root"
                if p_id not in tree_map:
                    tree_map[p_id] = []
                tree_map[p_id].append(el)

            # 형제들끼리 index 오름차순(Bottom->Top) 정렬
            for p_id in tree_map:
                tree_map[p_id].sort(key=lambda x: x.get("index", 0))

            render_list = []
            
            # 깊이 우선 탐색(DFS) 방식으로 Bottom 요소부터 차례대로 평탄화 배열에 담음
            def flatten_tree(parent_id):
                children = tree_map.get(parent_id, [])
                for child in children:
                    if child.get("type") == "group":
                        flatten_tree(child.get("id")) # 폴더면 파고들어 자식들 먼저 수집
                    elif child.get("type", "layer") == "layer" and child.get("visible", True) is not False:
                        render_list.append(child) # 일반 픽셀 레이어면 렌더링 목록에 추가
                        
            flatten_tree("root")

            if not render_list:
                self.preview_failed.emit("표시할 픽셀(visible) 레이어가 없습니다.")
                return

            # 3. 전체 덩어리(Bounding Box) 계산
            min_x = min(l.get("x", 0) for l in render_list)
            min_y = min(l.get("y", 0) for l in render_list)
            max_x = max(l.get("x", 0) + l.get("width", 0) for l in render_list)
            max_y = max(l.get("y", 0) + l.get("height", 0) for l in render_list)

            canvas_w = max_x - min_x
            canvas_h = max_y - min_y

            if canvas_w <= 0 or canvas_h <= 0:
                self.preview_failed.emit("유효하지 않은 캔버스 크기입니다.")
                return

            # 4. 투명 캔버스 생성
            base_canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))

            # 5. 각 레이어를 캔버스에 얹기 (Alpha Composite)
            for l in render_list:
                png_path = os.path.join(self.job_path, l.get("file", ""))
                if not os.path.exists(png_path):
                    continue

                try:
                    with Image.open(png_path) as layer_img:
                        layer_img = layer_img.convert("RGBA")
                        
                        opacity_pct = l.get("opacity", 100)
                        if opacity_pct < 100:
                            alpha = layer_img.split()[3]
                            alpha = alpha.point(lambda p: int(p * (opacity_pct / 100.0)))
                            layer_img.putalpha(alpha)
                        
                        target_x = l.get("x", 0) - min_x
                        target_y = l.get("y", 0) - min_y
                        
                        base_canvas.alpha_composite(layer_img, dest=(target_x, target_y))
                except Exception:
                    pass

            # Fit only at display time. Bound unusually large previews before emitting PNG data.
            base_canvas.thumbnail((1536, 1536), Image.Resampling.NEAREST)

            # 7. 메모리 바이너리로 변환하여 Signal 쏘기
            buf = io.BytesIO()
            base_canvas.save(buf, format="PNG")
            
            self.preview_ready.emit(buf.getvalue(), self.job_id)
            
        except Exception as e:
            self.preview_failed.emit(f"합성 에러: {str(e)}")

# ==========================================
# 실행 환경에 따른 동적 경로 설정 (빌드 배포용)
# ==========================================
if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def get_resource_path(relative_path):
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        bundled_path = os.path.join(sys._MEIPASS, relative_path)
        if os.path.exists(bundled_path):
            return bundled_path
    return os.path.join(BASE_DIR, relative_path)

APPDATA_DIR = os.environ.get('APPDATA', '')
BRIDGE_DATA_DIR = os.path.join(APPDATA_DIR, "Ase-PS-Bridge")
if not os.path.exists(BRIDGE_DATA_DIR):
    try:
        os.makedirs(BRIDGE_DATA_DIR)
    except Exception:
        close_bootloader_on_import_error()
        raise
    
SETTINGS_FILE = os.path.join(BRIDGE_DATA_DIR, "bridge_settings.json")
PRODUCT_NAME = "Photoshop ↔ Aseprite"

WORKSPACE_STYLE = """
QWidget#bridgeWorkspace, QDialog, QScrollArea, QWidget#guidePage {
    background: #151822; color: #f5f3ff;
}
QWidget[uiSurface="true"], QWidget#optionHelp { background: #202432; border: 1px solid #393e51; border-radius: 8px; }
QLabel, QCheckBox, QRadioButton { color: #f5f3ff; }
QLabel[uiHeading="true"] { font-weight: 700; }
QLabel[uiMuted="true"] { color: #b7b9cb; }
QLabel#guideProduct { font-size: 18px; font-weight: 700; }
QLabel#guideKeycap { background: #393e51; border-radius: 5px; font-weight: 700; }
QLabel#guideSeparator { background: #393e51; }
QWidget#warningNote { background: #332a25; border: 1px solid #66543a; border-radius: 6px; }
QLabel#warningHeading { color: #ffd29b; font-weight: 700; }
QPushButton { color: #f5f3ff; background: #202432; border: 1px solid #50566e;
              border-radius: 6px; padding: 4px 8px; }
QPushButton[uiRole="quiet"] { background: transparent; color: #b7b9cb; border-color: transparent; }
QPushButton[uiRole="copy"], QPushButton[uiRole="transform"] { font-weight: 600; }
QPushButton[uiRole="transform"] { padding: 4px; }
QPushButton[uiRole="primary"] { background: #7146bd; border-color: #7146bd; color: #ffffff; font-weight: 700; }
QPushButton:hover:enabled { background: #292d3e; border-color: #9296ac; }
QPushButton:pressed:enabled, QPushButton:checked:enabled { background: #302743; }
QPushButton[uiRole="primary"]:hover:enabled { background: #7b50c9; }
QPushButton[uiRole="primary"]:pressed:enabled { background: #6039a6; }
QPushButton:disabled, QPushButton[uiRole="primary"]:disabled, QPushButton[uiRole="copy"]:disabled {
    background: #1b1e2b; color: #9296ac; border-color: #393e51;
}
QPushButton:focus:enabled, QLineEdit:focus, QComboBox:focus {
    border-color: #c5b6ff;
}
QLabel:disabled, QCheckBox:disabled, QRadioButton:disabled { color: #9296ac; }
QPushButton[uiSegment="true"] {
    background: #202432; border: 1px solid #50566e; border-radius: 6px; padding: 4px 6px;
    text-align: center; font-weight: 600;
}
QPushButton[uiSegment="true"][guideVisited="true"]:!checked { background: #28233b; }
QPushButton[uiSegment="true"]:checked { background: #302743; border-color: #9f87e4; color: #f5f3ff; }
QPushButton[uiSegment="true"]:hover:enabled { border-color: #c5b6ff; }
QPushButton[uiSegment="true"]:focus:enabled { border: 1px dashed #c5b6ff; }
QPushButton[uiSegment="true"]:pressed:enabled { background: #6039a6; }
QPushButton[uiSegment="true"]:disabled { background: #1b1e2b; color: #9296ac; border-color: #393e51; }
QPushButton[uiSegment="true"]:checked:disabled { background: #28233b; border-color: #61577e; }
QLineEdit, QComboBox, QComboBox QAbstractItemView {
    background: #202432; color: #f5f3ff; border: 1px solid #50566e; border-radius: 5px; padding: 4px;
    selection-background-color: #6039a6;
}
QTextEdit#diagnosticConsole { background: #191c2a; color: #f5f3ff; border: 1px solid #393e51;
                             border-radius: 6px; padding: 6px; }
QScrollBar:vertical { background: #1b1e2b; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: #545a74; min-height: 24px; border: 2px solid #1b1e2b; border-radius: 5px; }
QScrollBar::handle:vertical:hover { background: #9296ac; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QToolTip { color: #f5f3ff; background: #202432; border: 1px solid #50566e; padding: 5px; }
"""


def apply_workspace_theme(app):
    if app.platformName() == "windows" and not hasattr(app, "_bridge_caption"):
        try:
            app._bridge_caption = NativeDarkCaption(app)
        except (OSError, AttributeError):
            pass
    font_id = QFontDatabase.addApplicationFont(get_resource_path("assets/fonts/PretendardVariable.ttf"))
    bundled = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    families = QFontDatabase.families()
    candidates = (*bundled, "Segoe UI Variable", "Segoe UI", "Malgun Gothic", "Yu Gothic UI")
    font = QFont(app.font())
    font.setFamilies([name for name in candidates if name in families] or ["sans-serif"])
    font.setPixelSize(13)
    app.setFont(font)
    palette = app.palette()
    for role, color in ((QPalette.Window, "#151822"), (QPalette.Base, "#202432"),
                        (QPalette.Button, "#202432"), (QPalette.Highlight, "#6039a6"),
                        (QPalette.WindowText, "#f5f3ff"), (QPalette.Text, "#f5f3ff"),
                        (QPalette.ButtonText, "#f5f3ff"), (QPalette.HighlightedText, "#ffffff")):
        palette.setColor(QPalette.Active, role, QColor(color))
        palette.setColor(QPalette.Inactive, role, QColor(color))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor("#9296ac"))
    app.setPalette(palette)
    app.setStyleSheet(WORKSPACE_STYLE)


def workspace_section(parent_layout, index=None):
    panel = QWidget()
    panel.setProperty("uiSurface", True)
    panel.setAttribute(Qt.WA_StyledBackground)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(5)
    if index is None:
        parent_layout.addWidget(panel)
    else:
        parent_layout.insertWidget(index, panel)
    return layout

# ==========================================
# 다국어 지원 (Localization)
# ==========================================
LANG = {
    "ko": {
        "title": PRODUCT_NAME,
        "workspace_heading": "작업 공간",
        "clip_empty": "클립보드: 비어 있음",
        "clip_ready": "{src} → {dst} ({count}개 레이어)",
        "align_label": "정렬 기준:",
        "align_center": "중앙 기준",
        "align_abs": "원본 좌표",
        "align_ground_line": "바닥선 기준",
        "frame_mode_label": "PS→Ase 프레임 모드:",
        "frame_mode_normal": "기본",
        "frame_mode_folder_frames": "폴더 → 프레임",
        "frame_mode_layer_frames": "레이어 → 프레임",
        "frame_mode_hint": "다음 복사부터 적용",
        "clipboard_mode_none": "클립보드: 없음",
        "clipboard_mode_unknown": "클립보드: 알 수 없음",
        "clipboard_mode_current": "클립보드: {mode}",
        "clipboard_mode_mismatch": "클립보드: {clip_mode} · 붙여넣기는 클립보드 모드",
        "btn_ps_copy": "복사",
        "btn_ase_paste": "붙여넣기 · F4",
        "btn_ase_copy": "복사 · F5",
        "btn_ps_paste": "붙여넣기",
        "btn_settings": "설정",
        "btn_clean": "임시파일 정리",
        "msg_started": "양방향 UI 시작됨.",
        "msg_detecting": "경로 자동 탐지 중...",
        "msg_detect_fail": "❌ 필수 실행 파일 경로를 찾지 못했습니다.",
        "msg_detect_success": "✅ 프로그램 설치 경로 자동 탐지 완료!",
        "msg_ase_setup_success": "✅ Aseprite 스크립트/단축키(F4/F5) 맵핑 완료! (단축키를 쓰기 전에 메뉴에서 수동 실행하여 Trust 승인 필요)",
        "msg_ase_setup_fail": "⚠️ Aseprite 단축키 맵핑 실패 (수동 설정 필요).",
        "msg_settings_saved": "✅ 설정이 저장되었습니다.",
        "msg_clean_success": "✅ 임시 폴더(Temp)가 깨끗하게 정리되었습니다! 확보된 용량: {size}MB",
        "msg_clean_fail": "❌ 임시 폴더 정리 실패: {error}",
        "msg_ps_copying": "PS: 레이어 추출 중...",
        "msg_ps_pasting": "PS: 레이어 조립 중...",
        "msg_ase_copying": "Aseprite: 레이어 추출 중...",
        "msg_ase_pasting": "Aseprite: 붙여넣기 중...",
        "msg_ps_success": "✅ 포토샵 작업이 성공적으로 완료되었습니다!",
        "msg_clip_update": "클립보드 갱신: {count}개 레이어 준비 완료.",
        "msg_transforming": "변환 적용 중...",
        "msg_transform_success": "✅ 변환 완료 (H:{h}, V:{v}, 각도:{a})",
        "msg_transform_fail": "❌ 변환 실패: {error}",
        "msg_transform_failed": "변환 실패",
        "msg_generating_preview": "미리보기 생성 중...",
        "msg_preview_failed": "미리보기 생성 실패",
        "err_no_ase_clip": "❌ [Error] 클립보드에 Aseprite 데이터가 없습니다.",
        "msg_ase_trust_err": "💡 힌트: 단축키가 작동하지 않거나 엉뚱한 창이 뜬다면, Aseprite 상단 메뉴 [File] ➔ [Scripts] 에서 직접 스크립트를 한 번씩 클릭하여 'Trust' 권한을 승인해 주세요.",
        "set_title": "⚙️ 브릿지 설정",
        "set_ps_path": "Photoshop 경로:",
        "set_ase_path": "Aseprite 경로:",
        "set_find": "찾기",
        "set_align": "기본 정렬 모드:",
        "set_lang": "언어 (Language):",
        "set_hotkey": "Aseprite 단축키 상태:",
        "set_force_reinstall": "Aseprite 스크립트/단축키 강제 재설치",
        "set_show_ase_setup": "Aseprite 초기 설정 다시 보기",
        "ase_setup_title": "Aseprite 초기 설정",
        "ase_setup_content": "<b>[Aseprite 스크립트 Trust 설정]</b><br><br>"
                             "1. Aseprite를 완전히 종료하세요.<br>"
                             "2. 아래 버튼을 눌러 스크립트/단축키를 설치하세요.<br>"
                             "3. Aseprite를 다시 실행하세요.<br>"
                             "4. 상단 메뉴 <b>File &gt; Scripts &gt; aseprite_paste</b>를 실행하고 Trust를 승인하세요.<br>"
                             "5. <b>File &gt; Scripts &gt; aseprite_copy</b>를 실행하고 Trust를 승인하세요.<br>"
                             "6. 완료했다면 아래 체크박스를 체크하세요.<br><br>"
                             "Trust는 Aseprite 보안 단계이므로 앱이 자동 승인할 수 없습니다.",
        "ase_setup_install": "스크립트/단축키 설치",
        "ase_setup_done": "Aseprite에서 두 스크립트를 실행하고 Trust 승인을 완료했습니다.",
        "ase_setup_complete": "완료",
        "ase_setup_later": "나중에",
        "ase_setup_need_check": "완료 체크박스를 먼저 체크해 주세요.",
        "ase_setup_saved": "Aseprite 초기 설정 완료 상태가 저장되었습니다.",
        "btn_tutorial": "튜토리얼",
        "tut_title": "📖 프로그램 사용 방법",
        "tut_content": "<b>[ 💡 Photoshop ↔ Aseprite 사용 가이드 ]</b><br><br>"
                       "<b>1. 정방향 (Photoshop ➔ Aseprite)</b><br>"
                       "① Photoshop에서 옮길 레이어(또는 폴더)들을 다중 선택합니다.<br>"
                       "② 앱에서 <b>[복사]</b> 버튼을 누릅니다.<br>"
                       "③ Aseprite 캔버스로 넘어간 뒤, 앱의 <b>[붙여넣기 · F4]</b> 버튼을 누르거나 키보드 <b>F4</b>를 누르면 완벽하게 붙여넣어집니다.<br><br>"
                       "<b>2. 역방향 (Aseprite ➔ Photoshop)</b><br>"
                       "① Aseprite에서 레이어를 선택한 뒤, 앱의 <b>[복사 · F5]</b> 버튼을 누르거나 키보드 <b>F5</b>를 누릅니다.<br>"
                       "② Photoshop 문서로 넘어가서, 앱의 <b>[붙여넣기]</b> 버튼을 누릅니다.<br><br>"
                       "<b>⭐ 정렬 모드 설명 (Alignment)</b><br>"
                       "• <b>Center (중앙 정렬)</b>: 캔버스 크기가 달라도 캐릭터 덩어리를 화면 정중앙에 맞춰서 붙여넣습니다. (기본/권장)<br>"
                       "• <b>Absolute (절대 좌표)</b>: 중앙 보정 없이 원래 있던 좌표 그대로 꽂아넣습니다. (양쪽 캔버스 사이즈가 똑같을 때만 쓰세요)<br><br>"
                       "<b>⚠️ Warnings</b><br>"
                       "• <b>[필수] 최초 1회 스크립트 권한 승인</b><br>"
                       "  Aseprite의 보안 정책상, 단축키(F4/F5)를 누르기 전에 <b>반드시 상단 메뉴 [File] ➔ [Scripts]</b>에서 <b>aseprite_copy</b>와 <b>aseprite_paste</b>를 각각 수동으로 한 번씩 클릭해야 합니다.<br>"
                       "  경고창이 뜨면 <b>'Give full trust to this script(이 스크립트를 전적으로 신뢰함)'</b>에 체크하고 OK를 누르세요. 이후부터는 단축키가 정상 작동합니다.<br><br>"
                       "• <b>Aseprite의 '최근 파일(Recent Files)' 목록이 지저분해질 수 있습니다</b><br>"
                       "Photoshop ↔ Aseprite는 픽셀 정확성과 레이어 보존을 위해 임시 이미지를 생성하여 Aseprite에 불러옵니다.<br>"
                       "이 과정에서 Aseprite의 '최근 파일(Recent Files)' 목록에 임시 파일들이 추가될 수 있습니다. 이는 정상적인 동작이며, 원본 데이터에는 전혀 영향을 주지 않습니다.<br><br>"
                       "<b>✔ 추천 작업 방식</b><br>"
                       "1. 자주 사용하는 작업 파일을 <b>'즐겨찾기(Favorites)'</b>에 추가하세요.<br>"
                       "2. Recent 목록 대신 Favorites를 기준으로 작업하세요.<br>"
                       "3. 필요 시 Recent 목록은 주기적으로 정리해 주세요.<br>"
                       "👉 이 방법을 사용하면 Recent 목록 문제 없이 쾌적하게 작업할 수 있습니다.",
        "tut_dont_show": "다음 실행부터 이 창을 띄우지 않음",
        "btn_flip_h": "좌우 반전",
        "btn_flip_v": "상하 반전",
        "btn_rotate": "90° 회전",
        "btn_undo": "실행 취소",
        "btn_redo": "다시 실행"
    },
    "en": {
        "title": PRODUCT_NAME,
        "workspace_heading": "Workspace",
        "clip_empty": "Clipboard: Empty",
        "clip_ready": "{src} → {dst} ({count} Layers)",
        "align_label": "Alignment:",
        "align_center": "Center",
        "align_abs": "Absolute",
        "align_ground_line": "Ground Line",
        "frame_mode_label": "PS→Ase Frame Mode:",
        "frame_mode_normal": "Normal",
        "frame_mode_folder_frames": "Folder → Frames",
        "frame_mode_layer_frames": "Layer → Frames",
        "frame_mode_hint": "Applies on next copy",
        "clipboard_mode_none": "Clipboard: None",
        "clipboard_mode_unknown": "Clipboard: Unknown",
        "clipboard_mode_current": "Clipboard: {mode}",
        "clipboard_mode_mismatch": "Clipboard: {clip_mode} · Paste uses clipboard mode",
        "btn_ps_copy": "Copy",
        "btn_ase_paste": "Paste · F4",
        "btn_ase_copy": "Copy · F5",
        "btn_ps_paste": "Paste",
        "btn_settings": "Settings",
        "btn_clean": "Clean Temp",
        "btn_flip_h": "Flip Horizontal",
        "btn_flip_v": "Flip Vertical",
        "btn_rotate": "Rotate 90°",
        "btn_undo": "Undo",
        "btn_redo": "Redo",
        "btn_tutorial": "Tutorial",
        "msg_started": "Bi-directional UI Started.",
        "msg_detecting": "Auto-detecting paths...",
        "msg_detect_fail": "❌ Failed to detect essential executable paths.",
        "msg_detect_success": "✅ Auto-detection of program paths completed!",
        "msg_ase_setup_success": "✅ Aseprite scripts & hotkeys (F4/F5) mapped successfully! (You must run them manually from the menu once to grant Trust permissions)",
        "msg_ase_setup_fail": "⚠️ Failed to map Aseprite hotkeys (Manual setup required).",
        "msg_settings_saved": "✅ Settings saved successfully.",
        "msg_clean_success": "✅ Temp folder cleaned successfully! Freed space: {size}MB",
        "msg_clean_fail": "❌ Failed to clean temp folder: {error}",
        "msg_ps_copying": "PS: Extracting layers...",
        "msg_ps_pasting": "PS: Assembling layers...",
        "msg_ase_copying": "Aseprite: Extracting layers...",
        "msg_ase_pasting": "Aseprite: Pasting layers...",
        "msg_ps_success": "✅ Photoshop task completed successfully!",
        "msg_clip_update": "Clipboard updated: {count} layers ready.",
        "msg_transforming": "Applying transformation...",
        "msg_transform_success": "✅ Transform applied (H:{h}, V:{v}, Angle:{a})",
        "msg_transform_fail": "❌ Transform failed: {error}",
        "msg_transform_failed": "Transform Failed",
        "msg_generating_preview": "Generating Preview...",
        "msg_preview_failed": "Preview Generation Failed",
        "err_no_ase_clip": "❌ [Error] No Aseprite data in clipboard.",
        "msg_ase_trust_err": "💡 Hint: If hotkeys (F4/F5) don't work or open wrong windows, go to Aseprite menu [File] ➔ [Scripts] and click the scripts manually once to grant 'Trust' permissions.",
        "set_title": "⚙️ Bridge Settings",
        "set_ps_path": "Photoshop Path:",
        "set_ase_path": "Aseprite Path:",
        "set_find": "Browse",
        "set_align": "Default Alignment:",
        "set_lang": "Language (언어):",
        "set_hotkey": "Aseprite Hotkey Status:",
        "set_force_reinstall": "Force Reinstall Aseprite Scripts/Hotkeys",
        "set_show_ase_setup": "Show Aseprite First Setup Again",
        "ase_setup_title": "Aseprite First Setup",
        "ase_setup_content": "<b>[Aseprite Script Trust Setup]</b><br><br>"
                             "1. Close Aseprite completely.<br>"
                             "2. Click the button below to install scripts/hotkeys.<br>"
                             "3. Start Aseprite again.<br>"
                             "4. Run <b>File &gt; Scripts &gt; aseprite_paste</b> and approve Trust.<br>"
                             "5. Run <b>File &gt; Scripts &gt; aseprite_copy</b> and approve Trust.<br>"
                             "6. Check the box below when finished.<br><br>"
                             "Trust is an Aseprite security step, so this app cannot approve it automatically.",
        "ase_setup_install": "Install Scripts/Hotkeys",
        "ase_setup_done": "I ran both scripts in Aseprite and approved Trust.",
        "ase_setup_complete": "Complete",
        "ase_setup_later": "Later",
        "ase_setup_need_check": "Please check the completion box first.",
        "ase_setup_saved": "Aseprite first setup completion was saved.",
        "tut_title": "📖 How to use",
        "tut_content": "<b>[ 💡 Photoshop ↔ Aseprite Guide ]</b><br><br>"
                       "<b>1. PS ➔ Aseprite</b><br>"
                       "① Select layers/folders in Photoshop.<br>"
                       "② Click <b>[Copy]</b>.<br>"
                       "③ Go to Aseprite, click <b>[Paste · F4]</b> or press <b>F4</b>.<br><br>"
                       "<b>2. Aseprite ➔ PS</b><br>"
                       "① Select layers in Aseprite, click <b>[Copy · F5]</b> or press <b>F5</b>.<br>"
                       "② Go to Photoshop, click <b>[Paste]</b>.<br><br>"
                       "<b>⭐ Alignment Mode</b><br>"
                       "• <b>Center</b>: Auto-centers the bounding box of copied layers to the target canvas. (Recommended)<br>"
                       "• <b>Absolute</b>: Keeps the exact original X/Y coordinates. (Use only when canvas sizes are identical)<br><br>"
                       "<b>⚠️ Warnings</b><br>"
                       "• <b>[REQUIRED] First-time Script Trust Approval</b><br>"
                       "  Due to Aseprite's security policy, before using hotkeys (F4/F5), you <b>MUST manually click</b> <b>aseprite_copy</b> and <b>aseprite_paste</b> from the top menu: <b>[File] ➔ [Scripts]</b> once.<br>"
                       "  When the warning popup appears, check <b>'Give full trust to this script'</b> and click OK. Hotkeys will work normally afterwards.<br><br>"
                       "• <b>Aseprite 'Recent files' list may get messy</b><br>"
                       "  To ensure perfect pixel transfer, this tool repeatedly opens and closes temporary PNG files in the background, which will leave traces in Aseprite's recent files list.<br><br>"
                       "<b>✔ Recommended workflow</b><br>"
                       "1. Add your working files to <b>'Favorites'</b> in Aseprite.<br>"
                       "2. Always work from the Favorites list instead of Recent files.<br>"
                       "3. Occasionally clean up the Recent files list if needed.<br>"
                       "👉 This workflow avoids the Recent files issue and keeps your workspace stable.",
        "tut_dont_show": "Do not show this window on startup"
    },
    "ja": {
        "title": PRODUCT_NAME,
        "workspace_heading": "ワークスペース",
        "clip_empty": "クリップボード：空",
        "clip_ready": "{src} → {dst} ({count}個のレイヤー)",
        "align_label": "配置の基準:",
        "align_center": "中央基準",
        "align_abs": "元の座標",
        "align_ground_line": "底辺基準",
        "frame_mode_label": "PS→Aseフレームモード:",
        "frame_mode_normal": "標準",
        "frame_mode_folder_frames": "フォルダー → フレーム",
        "frame_mode_layer_frames": "レイヤー → フレーム",
        "frame_mode_hint": "次回コピーから適用",
        "clipboard_mode_none": "クリップボード: なし",
        "clipboard_mode_unknown": "クリップボード: 不明",
        "clipboard_mode_current": "クリップボード: {mode}",
        "clipboard_mode_mismatch": "クリップボード: {clip_mode} · 貼り付けはクリップボードモード",
        "btn_ps_copy": "コピー",
        "btn_ase_paste": "貼り付け · F4",
        "btn_ase_copy": "コピー · F5",
        "btn_ps_paste": "貼り付け",
        "btn_settings": "設定",
        "btn_clean": "一時ファイル整理",
        "msg_started": "双方向UIが起動しました。",
        "msg_detecting": "パスの自動検出中...",
        "msg_detect_fail": "❌ 必須の実行ファイルパスが見つかりませんでした。",
        "msg_detect_success": "✅ プログラムのインストールパス自動検出完了！",
        "msg_ase_setup_success": "✅ Asepriteスクリプト/ショートカット(F4/F5)のマッピング完了！ (ショートカットを使う前に、メニューから1回手動で実行してTrust権限を承認してください)",
        "msg_ase_setup_fail": "⚠️ Asepriteショートカットのマッピング失敗 (手動設定が必要)。",
        "msg_settings_saved": "✅ 設定が保存されました。",
        "msg_clean_success": "✅ 一時フォルダ(Temp)が整理されました！確保された容量: {size}MB",
        "msg_clean_fail": "❌ 一時フォルダの整理失敗: {error}",
        "msg_ps_copying": "PS: レイヤーを抽出中...",
        "msg_ps_pasting": "PS: レイヤーを組み立て中...",
        "msg_ase_copying": "Aseprite: レイヤーを抽出中...",
        "msg_ase_pasting": "Aseprite: ペースト中...",
        "msg_ps_success": "✅ Photoshopの作業が正常に完了しました！",
        "msg_clip_update": "クリップボード更新: {count}個のレイヤーが準備完了。",
        "err_no_ase_clip": "❌ [Error] クリップボードにAsepriteのデータがありません。",
        "msg_ase_trust_err": "💡 ヒント: ショートカットが効かない、または別の機能が開く場合は、Asepriteの上部メニュー [File] ➔ [Scripts] から手動でスクリプトを1回ずつクリックし、「Trust(信頼)」権限を承認してください。",
        "set_title": "⚙️ ブリッジ設定",
        "set_ps_path": "Photoshopのパス:",
        "set_ase_path": "Asepriteのパス:",
        "set_find": "参照",
        "set_align": "デフォルトの配置モード:",
        "set_lang": "言語 (Language):",
        "set_hotkey": "Asepriteのショートカット状態:",
        "set_force_reinstall": "Asepriteスクリプト/ショートカットの強制再インストール",
        "set_show_ase_setup": "Aseprite初期設定をもう一度表示",
        "ase_setup_title": "Aseprite初期設定",
        "ase_setup_content": "<b>[AsepriteスクリプトTrust設定]</b><br><br>"
                             "1. Asepriteを完全に終了してください。<br>"
                             "2. 下のボタンでスクリプト/ショートカットをインストールしてください。<br>"
                             "3. Asepriteを再起動してください。<br>"
                             "4. 上部メニュー <b>File &gt; Scripts &gt; aseprite_paste</b> を実行し、Trustを承認してください。<br>"
                             "5. <b>File &gt; Scripts &gt; aseprite_copy</b> を実行し、Trustを承認してください。<br>"
                             "6. 完了したら下のチェックボックスをオンにしてください。<br><br>"
                             "TrustはAsepriteのセキュリティ手順のため、このアプリでは自動承認できません。",
        "ase_setup_install": "スクリプト/ショートカットをインストール",
        "ase_setup_done": "Asepriteで両方のスクリプトを実行し、Trust承認を完了しました。",
        "ase_setup_complete": "完了",
        "ase_setup_later": "後で",
        "ase_setup_need_check": "先に完了チェックボックスをオンにしてください。",
        "ase_setup_saved": "Aseprite初期設定の完了状態を保存しました。",
        "btn_tutorial": "チュートリアル",
        "tut_title": "📖 プログラムの使い方",
        "tut_content": "<b>[ 💡 Photoshop ↔ Aseprite ガイド ]</b><br><br>"
                       "<b>1. 順方向 (Photoshop ➔ Aseprite)</b><br>"
                       "① Photoshopで転送するレイヤー(またはフォルダ)を複数選択します。<br>"
                       "② アプリの <b>[コピー]</b> ボタンを押します。<br>"
                       "③ Asepriteのキャンバスに移動し、アプリの <b>[貼り付け · F4]</b> ボタンを押すか、キーボードの <b>F4</b> を押すと完璧にペーストされます。<br><br>"
                       "<b>2. 逆方向 (Aseprite ➔ Photoshop)</b><br>"
                       "① Asepriteでレイヤーを選択した後、アプリの <b>[コピー · F5]</b> ボタンを押すか、キーボードの <b>F5</b> を押します。<br>"
                       "② Photoshopのドキュメントに移動し、アプリの <b>[貼り付け]</b> ボタンを押します。<br><br>"
                       "<b>⭐ 配置モードの説明 (Alignment)</b><br>"
                       "• <b>Center (中央揃え)</b>: キャンバスのサイズが異なっても、キャラクター全体を画面の中央に合わせてペーストします。(推奨)<br>"
                       "• <b>Absolute (絶対座標)</b>: 中央補正を行わず、元の座標のままペーストします。(両方のキャンバスサイズが完全に同じ時だけ使用してください)<br><br>"
                       "<b>⚠️ Warnings (注意事項)</b><br>"
                       "• <b>[必須] 初回実行時のスクリプト権限承認</b><br>"
                       "  Asepriteのセキュリティポリシーにより、ショートカット(F4/F5)を使用する前に、<b>必ず上部メニュー [File] ➔ [Scripts]</b> から <b>aseprite_copy</b> と <b>aseprite_paste</b> を手動で1回ずつクリックしてください。<br>"
                       "  警告窓が表示されたら、<b>'Give full trust to this script(このスクリプトを完全に信頼する)'</b> にチェックを入れてOKを押します。以降はショートカットが正常に動作します。<br><br>"
                       "• <b>Asepriteの「最近開いたファイル(Recent files)」リストが汚れる可能性があります</b><br>"
                       "完璧なピクセル転送のため、バックグラウンドで一時的なPNGファイルを開閉します。そのため、Asepriteの「最近開いたファイル(Recent files)」リストに一時ファイルが残る場合があります。これは正常な動作であり、データに影響はありません。<br><br>"
                       "<b>✔ お勧めの作業方法</b><br>"
                       "1. よく使う作業ファイルは<b>「お気に入り(Favorites)」</b>に追加してください。<br>"
                       "2. Recentリストの代わりにお気に入りを基準に作業してください。<br>"
                       "3. 必要に応じてRecentリストを定期的に整理してください。",
        "tut_dont_show": "次回からこのウィンドウを表示しない",
        "btn_flip_h": "左右反転",
        "btn_flip_v": "上下反転",
        "btn_rotate": "90° 回転",
        "btn_undo": "元に戻す",
        "btn_redo": "やり直し",
        "msg_transforming": "変形を適用中...",
        "msg_transform_success": "✅ 変形完了 (H:{h}, V:{v}, 角度:{a})",
        "msg_transform_fail": "❌ 変形失敗: {error}",
        "msg_transform_failed": "変形失敗",
        "msg_generating_preview": "プレビュー生成中...",
        "msg_preview_failed": "プレビュー生成失敗"
    }
}

# ==========================================
# 설정 관리 (Settings Management)
# ==========================================
LANG["ko"].update({
    "ps_versions": "Photoshop 버전 선택", "ps_warning": "스크립트 경고 설정…",
    "ps_warning_title": "Photoshop 실행 경고",
    "ps_warning_info": "대상: {version}\n{exe}\n\n설정 파일: {config}\nWarnRunningScripts: {state}\n\n외부 JSX 실행 시 확인창이 작업을 대기시킬 수 있습니다. 수동으로 실행을 허용하거나, 이 버전의 경고만 비활성화할 수 있습니다. 경고 비활성화는 신뢰할 수 없는 스크립트에도 영향을 줍니다. 기존 파일은 백업하며 다른 설정은 보존합니다. Photoshop을 종료한 뒤 적용하고 다시 시작하세요.\n\n이 버전의 경고를 비활성화할까요?",
    "ps_warning_done": "설정 적용 완료. Photoshop을 다시 시작하세요.\n백업: {backup}",
    "ps_close_first": "설정 변경 전에 모든 Photoshop 프로세스를 종료하세요.",
    "ps_default_warning": "미설정 (Photoshop 기본값)", "ps_no_backup": "변경 없음 또는 새 파일",
    "ps_script_error": "Photoshop 스크립트 오류: ",
    "ps_timeout_pending": "Photoshop 실행 시작 응답이 없습니다. 스크립트 실행 확인창·다른 모달 창과 선택한 버전을 확인하세요. 경고창 존재는 확인되지 않았습니다. 열린 확인창을 취소/닫은 뒤 재시도하세요.",
    "ps_timeout_running": "Photoshop 스크립트 시작은 확인됐으나 완료 응답이 없습니다. 처리 중이거나 내부 대기/오류 상태일 수 있습니다. 작업이 끝나기 전에 재시도하지 마세요.",
    "ps_timeout_closed": "선택한 Photoshop 프로세스가 실행 중이 아닙니다. 실행 실패 또는 종료 여부를 확인하세요.",
    "ps_timeout_unknown": "Photoshop 응답이 없고 프로세스 상태도 확인할 수 없습니다. 실행 확인창과 프로세스 권한을 확인하세요.",
})
LANG["en"].update({
    "ps_versions": "Photoshop version", "ps_warning": "Script warning settings…",
    "ps_warning_title": "Photoshop script warning",
    "ps_warning_info": "Target: {version}\n{exe}\n\nConfig: {config}\nWarnRunningScripts: {state}\n\nAn external JSX confirmation can block the job. Allow it manually, or disable warnings for this version only. Disabling also affects untrusted scripts. Existing files are backed up; other settings are preserved. Close Photoshop before applying, then restart it.\n\nDisable warnings for this version?",
    "ps_warning_done": "Setting applied. Restart Photoshop.\nBackup: {backup}",
    "ps_close_first": "Close all Photoshop processes before changing this setting.",
    "ps_default_warning": "Not set (Photoshop default)", "ps_no_backup": "Unchanged or new file",
    "ps_script_error": "Photoshop script error: ",
    "ps_timeout_pending": "No Photoshop script-start response. Check script confirmations, other modal dialogs and the selected version. A warning dialog has not been verified. Cancel/close pending confirmations before retrying.",
    "ps_timeout_running": "Script start confirmed, but no completion response. Photoshop may still be processing or blocked internally. Do not retry until the operation ends.",
    "ps_timeout_closed": "The selected Photoshop process is not running. Check launch failure or application exit.",
    "ps_timeout_unknown": "No Photoshop response; process status could not be verified. Check confirmation dialogs and process permissions.",
})
LANG["ja"].update({
    "ps_versions": "Photoshop バージョン", "ps_warning": "スクリプト警告設定…",
    "ps_warning_title": "Photoshop 実行警告",
    "ps_warning_info": "対象: {version}\n{exe}\n\n設定: {config}\nWarnRunningScripts: {state}\n\n外部 JSX の確認画面で処理が待機することがあります。手動で許可するか、このバージョンのみ警告を無効化できます。信頼できないスクリプトにも影響します。既存ファイルはバックアップし、他の設定は保持します。適用前に Photoshop を終了し、適用後に再起動してください。\n\nこのバージョンの警告を無効化しますか？",
    "ps_warning_done": "設定を適用しました。Photoshop を再起動してください。\nバックアップ: {backup}",
    "ps_close_first": "設定変更前にすべての Photoshop プロセスを終了してください。",
    "ps_default_warning": "未設定 (Photoshop の既定値)", "ps_no_backup": "変更なし、または新規ファイル",
    "ps_script_error": "Photoshop スクリプトエラー: ",
    "ps_timeout_pending": "スクリプト開始応答がありません。実行確認画面、他のダイアログ、対象バージョンを確認してください。警告画面の存在は未確認です。再試行前に保留中の確認をキャンセルしてください。",
    "ps_timeout_running": "開始は確認できましたが完了応答がありません。処理中または内部待機の可能性があります。終了前に再試行しないでください。",
    "ps_timeout_closed": "対象の Photoshop プロセスがありません。起動失敗または終了を確認してください。",
    "ps_timeout_unknown": "応答がなくプロセス状態も確認できません。実行確認画面と権限を確認してください。",
})

for _language, _labels in {
    "ko": ("DEBUG", "로그 복사", "로그 폴더 열기", "화면 로그만 지우기", "작업 진행 중: {reason}", "작업이 정리 중입니다. 잠시 후 다시 시도하세요."),
    "en": ("DEBUG", "Copy logs", "Open log folder", "Clear displayed logs only", "Job blocked: {reason}", "A job is still being cleaned up. Retry shortly."),
    "ja": ("DEBUG", "ログをコピー", "ログフォルダー", "表示ログのみ消去", "処理中: {reason}", "処理の終了待ちです。少し待って再試行してください。"),
}.items():
    LANG[_language].update(zip(("diag_debug", "diag_copy", "diag_folder", "diag_clear", "diag_blocked", "diag_wait"), _labels))

LANG["ko"]["diag_cancelled"] = "Bridge 작업을 취소했습니다. Photoshop 프로세스는 종료하지 않았습니다."
LANG["en"]["diag_cancelled"] = "Bridge operation cancelled; Photoshop was not terminated."
LANG["ja"]["diag_cancelled"] = "Bridge の処理を中止しました。Photoshop は終了していません。"

for _language, _labels in {
    "ko": ("시작 중...", "설정 불러오는 중...", "환경 확인 중...", "프로그램 준비 중...", "프로그램 초기화에 실패했습니다."),
    "en": ("Starting...", "Loading settings...", "Checking environment...", "Preparing application...", "Application initialization failed."),
    "ja": ("起動中...", "設定を読み込み中...", "環境を確認中...", "アプリを準備中...", "アプリの初期化に失敗しました。"),
}.items():
    LANG[_language].update(zip(("startup_starting", "startup_settings", "startup_environment", "startup_ui", "startup_failed"), _labels))

for _language, _messages in {
    "ko": ("새 복사 진행 중 · 이전 클립보드 미리보기", "Photoshop 복사 진행 중", "새 복사 실패 · 이전 클립보드 유지", "복사 실패 · 새 미리보기 없음", "복사 완료 · 새 클립보드/미리보기 대기"),
    "en": ("Copying · preview of previous clipboard", "Photoshop copy in progress", "Copy failed · previous clipboard retained", "Copy failed · no new preview", "Copy complete · awaiting new clipboard/preview"),
    "ja": ("コピー中 · 前のクリップボードを表示", "Photoshop コピー中", "コピー失敗 · 前のデータを保持", "コピー失敗 · 新しいプレビューなし", "コピー完了 · 新しいデータの反映待ち"),
}.items():
    LANG[_language].update(zip(("copy_previous_preview", "copy_pending", "copy_failed_retained", "copy_failed_empty", "copy_preview_pending"), _messages))


for _language, _guide in {
    "ko": {
        "guide_title": "초기 설정 가이드", "guide_reopen": "초기 설정 가이드 다시 보기",
        "guide_steps": ("1. Photoshop 연결", "2. Photoshop 실행 경고", "3. Aseprite 설정", "4. 확인 및 마침"),
        "guide_ps_title": "사용할 Photoshop",
        "guide_ps_intro": "버전과 경로를 확인할 때는 Photoshop을 종료하지 않아도 됩니다.",
        "guide_ps_edit": "버전 및 경로 변경",
        "guide_ps_missing": "Photoshop 미확인",
        "guide_ps_version": "버전 {version}",
        "guide_ps_build": "상세 빌드: {version}",
        "guide_ps_path": "실행 파일 경로",
        "guide_ps_no_path": "지정되지 않음",
        "guide_ase_title": "Aseprite",
        "guide_warning_status": "스크립트 실행 경고",
        "guide_warning_keep_title": "경고 유지 · 권장",
        "guide_warning_keep_tradeoff": "외부 JSX 실행을 직접 승인할 수 있습니다. Photoshop에서 복사하거나 Photoshop으로 붙여넣을 때마다 승인창이 나타날 수 있습니다.",
        "guide_warning_off_title": "경고 끄기",
        "guide_warning_off_tradeoff": "반복 승인 없이 주고받을 수 있습니다. 해당 Photoshop 버전의 모든 외부 JSX에 적용됩니다.",
        "guide_warning_caution": "변경 조건",
        "guide_warning_optional": "Photoshop을 모두 종료하고 대상을 확인한 뒤 동의하세요. 기존 설정 백업 후 Photoshop을 다시 시작하세요.",
        "guide_warning_edit": "실행 경고 변경 검토…",
        "guide_warning_keep": "기본값 또는 경고 유지",
        "guide_warning_disabled": "설정 파일에서 경고 끔 확인 · 적용하려면 재시작 필요",
        "guide_warning_unknown": "설정 파일 확인 불가",
        "guide_ase_intro": "1. Aseprite를 종료하고 스크립트와 단축키를 설치한 뒤 다시 여세요.\n2. File > Scripts에서 aseprite_paste와 aseprite_copy를 각각 실행해 Trust를 직접 승인하세요.\n3. 테스트 문서에서 F5로 복사하고 유효한 Photoshop 복사 데이터로 F4 붙여넣기를 확인하세요. 파일 설치만으로 권한이나 키 동작이 확인되지는 않습니다.",
        "guide_ase_open": "Aseprite 설치 / Trust 안내…", "guide_hotkeys_check": "F4 / F5 동작을 직접 확인했습니다.",
        "guide_files_ok": "Aseprite 스크립트: 설치본이 내장 스크립트와 일치",
        "guide_files_pending": "Aseprite 스크립트: 설치 또는 갱신 확인 필요",
        "guide_keys_ok": "단축키 설정 파일: F4 Paste / F5 Copy 등록 확인",
        "guide_keys_pending": "단축키 설정 파일: 미확인 또는 재설치 필요",
        "guide_trust_yes": "Trust: 기존 사용자 완료 확인 기록 있음 (앱에서 직접 검증하지 않음)",
        "guide_trust_no": "Trust: 사용자 완료 확인 없음 · Aseprite에서 직접 승인 필요",
        "guide_keys_tested": "단축키 실제 동작: 사용자 확인 기록 있음",
        "guide_keys_untested": "단축키 실제 동작: 미확인",
        "guide_summary_intro": "아래 상태를 확인하세요. 가이드를 닫는 것은 외부 프로그램의 권한 승인이나 연결 테스트 완료를 의미하지 않습니다. 미확인 항목은 나중에 설정에서 다시 확인할 수 있습니다.",
        "guide_dont_show": "시작 시 이 가이드 숨기기",
        "guide_back": "이전", "guide_next": "다음", "guide_finish": "가이드 닫기", "guide_later": "나중에 설정",
        "guide_tutorial": "프로그램 사용 방법 열기", "guide_close": "확인",
        "guide_ps_continue": "이 버전으로 계속",
        "guide_ps_running": "실행 중",
        "guide_ps_closed": "종료됨",
        "guide_ps_other": "다른 Photoshop이 실행 중입니다. 작업 전에 다른 버전을 종료하세요.",
        "guide_ps_runtime_unknown": "확인 불가",
        "guide_warning_continue": "경고 설정을 바꾸지 않고 계속",
        "diag_toggle": "진단",
        "preview_empty": "복사된 레이어 없음",
        "preview_edit_heading": "복사 레이어 편집",
        "tut_content": "<b>Photoshop → Aseprite</b><br>프레임 모드와 Photoshop 레이어/폴더를 선택한 뒤 이 방향의 복사를 누릅니다. Aseprite 대상 문서에서 붙여넣기 · F4를 실행합니다.<br><br>"
                       "<b>Aseprite → Photoshop</b><br>Aseprite에서 레이어를 선택하고 이 방향의 복사 · F5를 실행한 뒤, Photoshop 대상 문서에서 붙여넣기를 누릅니다.<br><br>"
                       "<b>Copy Mode (다음 Photoshop 복사부터 적용)</b><br>Normal: 기존 레이어/폴더 구조로 붙여넣기.<br>Folder → Frames: 선택 폴더별로 연속 프레임에 배치합니다. 선택한 하위 폴더도 개별 프레임이 됩니다. 같은 순번의 레이어는 선택 Aseprite 레이어 포함 아래쪽의 같은 row를 재사용합니다.<br>Layer → Frames: 선택한 픽셀 레이어 하나당 한 프레임, 선택 Aseprite 레이어 한 row에 순차 배치합니다. 폴더 선택은 지원하지 않습니다.<br>프레임 순서는 Photoshop 패널 위→아래이며 Aseprite 현재 프레임부터 시작합니다. 현재 클립보드 모드 표시는 실제 복사된 모드입니다. 라디오를 바꿔도 기존 복사 데이터의 모드는 바뀌지 않습니다.<br><br>"
                       "<b>Alignment (붙여넣기 시 적용)</b><br>Ground Line: 기본값. Aseprite에서 X축 중앙, 이미지 바닥을 캔버스 중앙 가로선 바로 위에 맞춥니다.<br>Center: 이미지 덩어리를 캔버스 중앙에 배치합니다.<br>Absolute: 원본 좌표를 유지합니다.<br>복사 후에도 정렬을 변경할 수 있습니다. Ground Line의 바닥 정렬은 Aseprite Paste용입니다.<br><br>"
                       "<b>Preview / 변환</b><br>여러 프레임은 첫 프레임만 미리 봅니다. 좌우/상하 반전, 90° 회전, Undo/Redo는 복사한 작업 데이터와 Preview에 반영됩니다.<br><br>"
                       "<b>작업상 주의</b><br>대상 문서와 프레임/레이어를 확인하세요. Aseprite Recent Files에 임시 이미지가 추가될 수 있습니다. 작업 파일은 Favorites로 관리할 수 있습니다. 환경 및 권한 준비는 Settings의 초기 설정 가이드에서 확인하세요.",
    },
    "en": {
        "guide_title": "Initial Setup Guide", "guide_reopen": "Reopen Initial Setup Guide",
        "guide_steps": ("1. Photoshop connection", "2. Photoshop script warning", "3. Aseprite permissions", "4. Review and close"),
        "guide_ps_title": "Photoshop to use",
        "guide_ps_intro": "Photoshop can stay open while you check the version and path.",
        "guide_ps_edit": "Change version and path",
        "guide_ps_missing": "Photoshop unverified",
        "guide_ps_version": "Version {version}",
        "guide_ps_build": "Full build: {version}",
        "guide_ps_path": "Executable path",
        "guide_ps_no_path": "Not set",
        "guide_ase_title": "Aseprite",
        "guide_warning_status": "Script warnings",
        "guide_warning_keep_title": "Keep warnings · Recommended",
        "guide_warning_keep_tradeoff": "Approve external JSX yourself. Photoshop may prompt each time you copy from it or paste into it.",
        "guide_warning_off_title": "Turn warnings off",
        "guide_warning_off_tradeoff": "Transfer without repeated script approval prompts. This applies to all external JSX in the selected Photoshop version.",
        "guide_warning_caution": "Before changing",
        "guide_warning_optional": "Close all Photoshop instances, review the target and impact, then confirm. The existing preferences file is backed up. Restart Photoshop to apply.",
        "guide_warning_edit": "Review script warning change…",
        "guide_warning_keep": "Default or warnings kept",
        "guide_warning_disabled": "Disabled in preferences · restart to apply",
        "guide_warning_unknown": "Preferences could not be verified",
        "guide_ase_intro": "1. Close Aseprite, install the scripts and shortcuts, then reopen it.\n2. Run aseprite_paste and aseprite_copy separately from File > Scripts and approve Trust yourself.\n3. In a test document, try F5 Copy and F4 Paste with valid Photoshop copy data. Installed files do not prove Trust or shortcut operation.",
        "guide_ase_open": "Aseprite installation / Trust guide…", "guide_hotkeys_check": "I tested F4 and F5.",
        "guide_files_ok": "Aseprite scripts: installed files match the bundled files",
        "guide_files_pending": "Aseprite scripts: installation or update needs checking",
        "guide_keys_ok": "Hotkey file: F4 Paste / F5 Copy registered",
        "guide_keys_pending": "Hotkey file: unverified or reinstall required",
        "guide_trust_yes": "Trust: user completion recorded (not independently verified by Bridge)",
        "guide_trust_no": "Trust: no user completion recorded · approve manually in Aseprite",
        "guide_keys_tested": "Actual hotkey operation: user confirmation recorded",
        "guide_keys_untested": "Actual hotkey operation: unverified",
        "guide_summary_intro": "Review the status below. Closing this guide does not approve external permissions or certify a connection test. You can revisit unchecked items later in Settings.",
        "guide_dont_show": "Don't show this guide on startup",
        "guide_back": "Back", "guide_next": "Next", "guide_finish": "Close guide", "guide_later": "Set up later",
        "guide_tutorial": "Open How to Use", "guide_close": "OK",
        "guide_ps_continue": "Continue with this version",
        "guide_ps_running": "Running",
        "guide_ps_closed": "Closed",
        "guide_ps_other": "A different Photoshop is running. Close the other version before transferring.",
        "guide_ps_runtime_unknown": "Unknown",
        "guide_warning_continue": "Continue without changing warnings",
        "diag_toggle": "Diagnostics",
        "preview_empty": "No copied layers",
        "preview_edit_heading": "Edit Copied Layers",
        "tut_content": "<b>Photoshop → Aseprite</b><br>Choose the frame mode and select Photoshop layers/folders, then click Copy in this row. Switch to the target Aseprite canvas and use Paste · F4.<br><br>"
                       "<b>Aseprite → Photoshop</b><br>Select layers in Aseprite and use Copy · F5 in this row, then click Paste in the target Photoshop document.<br><br>"
                       "<b>Copy Mode (applies to the next Photoshop copy)</b><br>Normal: paste the existing layer/folder structure.<br>Folder → Frames: paste folders into consecutive frames, including directly selected nested folders. Matching layer positions reuse the same rows, starting at the active Aseprite layer and continuing downward.<br>Layer → Frames: each selected pixel layer becomes a frame on one active Aseprite layer row. Selecting groups is not supported.<br>Frames follow Photoshop panel top-to-bottom order and start at the active Aseprite frame. The clipboard mode shows how the data was copied; changing a radio does not reinterpret existing data.<br><br>"
                       "<b>Alignment (applies at paste time)</b><br>Ground Line: default. In Aseprite, center horizontally and put the image bottom just above the canvas horizontal center line.<br>Center: center the content bounding box on the canvas.<br>Absolute: keep original coordinates.<br>Alignment can change after copying. Ground Line bottom alignment is for Aseprite Paste.<br><br>"
                       "<b>Preview / transforms</b><br>Multi-frame data previews the first frame only. Flip Horizontal/Vertical, Rotate 90°, Undo and Redo update copied job data and Preview.<br><br>"
                       "<b>Working notes</b><br>Check the target document, frame and layer. Temporary images may appear in Aseprite Recent Files; Favorites can help organize your work files. For environment and permissions, open the Initial Setup Guide in Settings.",
    },
    "ja": {
        "guide_title": "初期設定ガイド", "guide_reopen": "初期設定ガイドを再表示",
        "guide_steps": ("1. Photoshop の接続", "2. Photoshop の実行警告", "3. Aseprite の権限", "4. 確認と終了"),
        "guide_ps_title": "使用する Photoshop",
        "guide_ps_intro": "バージョンとパスの確認だけなら Photoshop を終了する必要はありません。",
        "guide_ps_edit": "バージョンとパスを変更",
        "guide_ps_missing": "Photoshop 未確認",
        "guide_ps_version": "バージョン {version}",
        "guide_ps_build": "詳細ビルド: {version}",
        "guide_ps_path": "実行ファイルのパス",
        "guide_ps_no_path": "未指定",
        "guide_ase_title": "Aseprite",
        "guide_warning_status": "スクリプト実行警告",
        "guide_warning_keep_title": "警告を維持 · 推奨",
        "guide_warning_keep_tradeoff": "外部 JSX の実行を手動で承認できます。Photoshop からのコピーや Photoshop への貼り付けのたびに承認画面が表示される場合があります。",
        "guide_warning_off_title": "警告をオフ",
        "guide_warning_off_tradeoff": "繰り返し承認せずに転送できます。選択した Photoshop バージョンのすべての外部 JSX に適用されます。",
        "guide_warning_caution": "変更条件",
        "guide_warning_optional": "Photoshop をすべて終了し、対象と影響を確認して同意してください。既存の設定ファイルはバックアップされます。適用には Photoshop の再起動が必要です。",
        "guide_warning_edit": "実行警告の変更を確認…",
        "guide_warning_keep": "既定値または警告を維持",
        "guide_warning_disabled": "設定ファイルで警告オフを確認 · 適用には再起動が必要",
        "guide_warning_unknown": "設定ファイルは確認不可",
        "guide_ase_intro": "1. Aseprite を終了し、スクリプトとキーをインストールして再起動します。\n2. File > Scripts から aseprite_paste と aseprite_copy を個別に実行し、自分で Trust を承認します。\n3. テスト文書で F5 コピーと、有効な Photoshop データで F4 貼り付けを確認します。インストールだけでは権限やキー動作は確認できません。",
        "guide_ase_open": "Aseprite インストール / Trust 案内…", "guide_hotkeys_check": "F4 / F5 の動作を確認しました。",
        "guide_files_ok": "Aseprite スクリプト: インストール済みファイルが同梱ファイルと一致",
        "guide_files_pending": "Aseprite スクリプト: インストールまたは更新の確認が必要",
        "guide_keys_ok": "キー設定ファイル: F4 貼り付け / F5 コピーの登録を確認",
        "guide_keys_pending": "キー設定ファイル: 未確認または再インストールが必要",
        "guide_trust_yes": "Trust: ユーザーの完了記録あり (Bridge による直接検証ではありません)",
        "guide_trust_no": "Trust: ユーザーの完了記録なし · Aseprite で手動承認が必要",
        "guide_keys_tested": "実際のキー動作: ユーザーの確認記録あり",
        "guide_keys_untested": "実際のキー動作: 未確認",
        "guide_summary_intro": "以下の状態を確認してください。ガイドを閉じても外部権限の承認や接続テストの完了にはなりません。未確認の項目は後で設定から確認できます。",
        "guide_dont_show": "起動時にこのガイドを表示しない",
        "guide_back": "戻る", "guide_next": "次へ", "guide_finish": "ガイドを閉じる", "guide_later": "後で設定",
        "guide_tutorial": "使い方を開く", "guide_close": "確認",
        "guide_ps_continue": "このバージョンで続ける",
        "guide_ps_running": "実行中",
        "guide_ps_closed": "終了済み",
        "guide_ps_other": "別の Photoshop が実行中です。作業前に終了してください。",
        "guide_ps_runtime_unknown": "確認不可",
        "guide_warning_continue": "警告を変更せず続ける",
        "diag_toggle": "診断",
        "preview_empty": "コピーされたレイヤーなし",
        "preview_edit_heading": "コピーしたレイヤーの編集",
        "tut_content": "<b>Photoshop → Aseprite</b><br>フレームモードと Photoshop のレイヤー/フォルダーを選択し、この行のコピーを押します。Aseprite の対象キャンバスで貼り付け · F4 を実行します。<br><br>"
                       "<b>Aseprite → Photoshop</b><br>Aseprite でレイヤーを選択し、この行のコピー · F5 を実行してから、対象の Photoshop 文書で貼り付けを押します。<br><br>"
                       "<b>Copy Mode (次の Photoshop コピーから適用)</b><br>Normal: 既存のレイヤー/フォルダー構造で貼り付けます。<br>Folder → Frames: 選択したフォルダーごとに連続フレームへ配置します。直接選択した下位フォルダーにも対応します。同じ順番のレイヤーは、選択した Aseprite レイヤーを含む下方向の同じ行を再利用します。<br>Layer → Frames: 選択したピクセルレイヤーごとに一つのフレームへ配置し、選択中の Aseprite レイヤー一行を使います。グループの選択には対応しません。<br>フレーム順は Photoshop パネルの上から下で、Aseprite の現在のフレームから始まります。クリップボードのモードは実際にコピーした方式です。ラジオを変更しても既存データのモードは変わりません。<br><br>"
                       "<b>Alignment (貼り付け時に適用)</b><br>Ground Line: 既定値。Aseprite で横方向を中央にし、画像の底をキャンバスの中央横線のすぐ上に合わせます。<br>Center: 画像全体の範囲をキャンバス中央に配置します。<br>Absolute: 元の座標を維持します。<br>コピー後でも変更できます。Ground Line の接地配置は Aseprite Paste 用です。<br><br>"
                       "<b>Preview / 変形</b><br>複数フレームでは最初のフレームだけ表示します。左右/上下反転、90° 回転、Undo/Redo はコピーした作業データと Preview に反映されます。<br><br>"
                       "<b>作業上の注意</b><br>対象文書とフレーム/レイヤーを確認してください。Aseprite Recent Files に一時画像が追加されることがあります。作業ファイルの管理には Favorites を利用できます。環境と権限の準備は設定の初期設定ガイドで確認してください。",
    },
}.items():
    LANG[_language].update(_guide)

GUIDE_FLOW = {
    "ko": {
        "name": '초기 설정',
        "switch": '다른 버전으로 전환하려면 먼저 Photoshop을 종료하는 것을 권장합니다.',
        "refresh": '상태 다시 확인',
        "stop": '작업을 저장하고 Photoshop 종료 후 다시 확인하세요.',
        "disabled": '설정 파일에서 경고 끔 확인',
        "live": '실제 적용 여부 미확인',
        "restart": '이 세션에서 변경했습니다. 적용하려면 Photoshop을 다시 시작하세요.',
        "connection": '실제 연결: 이 가이드에서는 검증하지 않음',
        "choose_ase": 'Aseprite 실행 파일 선택',
        "test": '단축키 테스트 시작',
        "f4_record": 'F4 결과 기록',
        "probe_intro": '연습 문서를 Aseprite에서 여세요. 작업 문서에서는 시험하지 마세요.',
        "probe_folder": '테스트 파일 폴더 열기',
        "f5_wait": 'F5: Aseprite의 테스트 문서에서 F5를 누르세요. 새 복사 결과 대기 중입니다.',
        "f5_seen": 'F5: 새 결과 확인 (키 입력은 미검증)',
        "f4_question": '테스트 문서에서 F4로 새 레이어 또는 셀이 붙여넣어지는 것을 직접 봤나요?',
        "f4_no_copy": 'F4: 복사본 없음 · Photoshop에서 연습 문서의 픽셀 레이어를 선택한 뒤 Photoshop ↔ Aseprite 메인 창에서 Photoshop → Aseprite ‘복사’를 누르거나 F4를 건너뛰세요.',
        "ase_missing": 'Aseprite 실행 파일 미확인',
        "trust_ready": 'Trust 승인 안내',
        "trust_safe": '스크립트 실행 권한은 Aseprite가 확인합니다. 이 안내의 연습 문서에서 File > Scripts의 aseprite_copy를 실행하고, Trust 창이 나오면 직접 승인하세요. 붙여넣기 스크립트의 권한은 유효한 Photoshop 복사본을 갖춘 뒤 이 연습 문서에서만 확인하세요. 안내를 열어도 단축키 테스트는 시작되지 않습니다.',
        "review_titles": ('Photoshop 버전', '실제 연결', '실행 경고', '스크립트', '단축키 설정', 'Trust', 'F4 동작', 'F5 결과'),
        "review_states": ('이 가이드에서 미검증', '설치본 일치', '등록 확인', '사용자 기록 있음', '미확인', '사용자 확인', '새 결과 확인 · 키 입력 미검증'),
        "ase_stop": '설치하려면 작업을 저장하고 Aseprite를 종료한 뒤 상태를 다시 확인하세요.',
        "install": '스크립트와 단축키 설치',
        "install_confirm": 'F4/F5에 기존 단축키가 있으면 새 바인딩으로 변경될 수 있습니다. 설치할까요?',
        "probe_cancel": '테스트 취소',
        "test_heading": '단축키 테스트',
        "test_safe": '가이드가 만든 테스트 문서에서만 진행합니다.',
        "probe_wait": '테스트 문서를 열고 준비 완료',
        "f4_ready": 'F4: 기존 Photoshop 복사본 준비됨 · 테스트 문서에서 F4를 누르세요.',
        "review_open": '이동',
        "warning_choose": '선택한 Photoshop을 연결 단계에서 확인하세요.',
        "warning_unverified": '설정 파일이나 실행 상태를 확인할 수 없습니다. 상태를 다시 확인하세요.',
        "warning_optional_ready": '현재 설정으로 계속할 수 있습니다. 변경이 필요하면 대상과 영향을 확인하세요.',
        "warning_keep_hint": '경고를 유지해도 다음 단계로 진행할 수 있습니다.',
        "scripts_title": '스크립트 설치',
        "keys_title": 'F4 / F5 단축키 등록',
        "trust_title": '스크립트 실행 권한',
        "verified": '확인됨',
        "action_required": '조치 필요',
        "user_confirmed": '사용자 확인',
        "user_required": '사용자 확인 필요',
        "not_verified": '미검증',
        "optional": '선택 사항',
        "copy_function": 'Aseprite에서 복사',
        "paste_function": 'Aseprite에 붙여넣기',
        "open_test": 'Aseprite에서 복사 연습 파일 열기',
        "open_requested": '연습 문서 열기를 요청했습니다. Aseprite에서 열린 것을 확인하세요.',
        "use_running": 'Aseprite가 실행 중이면 기존 창에서 Copy practice 파일을 여세요.',
        "open_failed": '직접 열지 못했습니다. 표시된 Copy practice 파일을 Aseprite에서 여세요.',
        "finish_test": '테스트 마치기',
        "test_close_note": '테스트 문서는 저장하지 않고 닫아도 됩니다.',
        "finish_next": '테스트 마치고 다음',
        "skip_test_next": '테스트 건너뛰고 다음',
        "retry_test": '다시 테스트',
        "preparing": '준비 중',
        "waiting": '새 결과 대기',
        "observed": '새 결과 관찰',
        "paste_ready": '복사본 준비됨',
        "paste_missing": '복사본 없음',
        "connection_help": '실제 연결을 확인하려면 사용 방법을 참고해 연습 문서로 양방향 전송을 시험하세요.',
    },
    "en": {
        "name": 'Initial setup',
        "switch": 'Close Photoshop before switching to a different version.',
        "refresh": 'Refresh status',
        "stop": 'Save your work, close all Photoshop versions, then refresh.',
        "disabled": 'Disabled in the preferences file',
        "live": 'Live policy not verified',
        "restart": 'Changed in this session. Restart Photoshop to apply it.',
        "connection": 'Live connection: not tested by this guide',
        "choose_ase": 'Choose Aseprite executable',
        "test": 'Start shortcut test',
        "f4_record": 'Record F4 result',
        "probe_intro": 'Open the practice document in Aseprite. Do not test in a work document.',
        "probe_folder": 'Open test file folder',
        "f5_wait": 'F5: Press F5 in the test document in Aseprite. Waiting for a fresh copy result.',
        "f5_seen": 'F5: Fresh result found (key input unverified)',
        "f4_question": 'Did you see F4 paste a new layer or cel in the test document?',
        "f4_no_copy": 'F4: No copy. In Photoshop select a pixel layer in a practice document, then click Copy in the Photoshop → Aseprite row of the Photoshop ↔ Aseprite main window, or skip F4.',
        "ase_missing": 'Aseprite executable not verified',
        "trust_ready": 'Trust instructions',
        "trust_safe": "Aseprite controls script permissions. In this guide's practice document, use File > Scripts to run aseprite_copy and approve Trust yourself if prompted. Check the paste script only in this practice document after preparing a valid Photoshop copy. Opening these instructions does not start the shortcut test.",
        "review_titles": ('Photoshop version', 'Live connection', 'Script warnings', 'Scripts', 'Shortcut bindings', 'Trust', 'F4 behavior', 'F5 result'),
        "review_states": ('Not tested by this guide', 'Installed files match', 'Bindings found', 'User record on file', 'Not verified', 'User confirmed', 'Fresh result · key unverified'),
        "ase_stop": 'To install, save your work, close Aseprite, and refresh the status.',
        "install": 'Install scripts and shortcuts',
        "install_confirm": 'Installation can replace existing F4/F5 bindings. Proceed?',
        "probe_cancel": 'Cancel test',
        "test_heading": 'Shortcut test',
        "test_safe": 'Use only the test document created by the guide.',
        "probe_wait": 'Test document is open · ready',
        "f4_ready": 'F4: Photoshop copy ready · press F4 in the test document.',
        "review_open": 'Go',
        "warning_choose": 'Check the selected Photoshop in the Connection step.',
        "warning_unverified": 'The preferences file or runtime state could not be verified. Refresh the status.',
        "warning_optional_ready": 'You can continue with this setting. If a change is needed, review the target and impact.',
        "warning_keep_hint": 'You can keep warnings enabled and continue.',
        "scripts_title": 'Script installation',
        "keys_title": 'F4 / F5 bindings',
        "trust_title": 'Script permissions',
        "verified": 'Verified',
        "action_required": 'Action needed',
        "user_confirmed": 'User confirmed',
        "user_required": 'User confirmation needed',
        "not_verified": 'Not verified',
        "optional": 'Optional',
        "copy_function": 'Copy from Aseprite',
        "paste_function": 'Paste into Aseprite',
        "open_test": 'Open copy practice in Aseprite',
        "open_requested": 'Open requested. Check that the practice document opened in Aseprite.',
        "use_running": 'If Aseprite is running, open Copy practice in its existing window.',
        "open_failed": 'Could not open directly. Open the selected Copy practice file in Aseprite.',
        "finish_test": 'Finish test',
        "test_close_note": 'You can close the test document without saving.',
        "finish_next": 'Finish and continue',
        "skip_test_next": 'Skip test and continue',
        "retry_test": 'Test again',
        "preparing": 'Preparing',
        "waiting": 'Waiting for a fresh result',
        "observed": 'Fresh result observed',
        "paste_ready": 'Photoshop copy ready',
        "paste_missing": 'No Photoshop copy',
        "connection_help": 'To check the live connection, follow the tutorial and use practice documents for both transfer directions.',
    },
    "ja": {
        "name": '初期設定',
        "switch": '別のバージョンに切り替える前に Photoshop を終了してください。',
        "refresh": '状態を再確認',
        "stop": '作業を保存してすべての Photoshop を終了し、再確認してください。',
        "disabled": '設定ファイルで警告オフを確認',
        "live": '実際の適用は未確認',
        "restart": 'このセッションで変更しました。適用するには Photoshop を再起動してください。',
        "connection": '実際の接続: このガイドでは未検証',
        "choose_ase": 'Aseprite の実行ファイルを選択',
        "test": 'ショートカットを試す',
        "f4_record": 'F4 の結果を記録',
        "probe_intro": '練習ドキュメント を Aseprite で開いてください。作業文書ではテストしないでください。',
        "probe_folder": 'テストファイルのフォルダーを開く',
        "f5_wait": 'F5: Aseprite のテスト文書で F5 を押してください。新しいコピー結果を待機中です。',
        "f5_seen": 'F5: 新しい結果を捕捉 (キー入力は未検証)',
        "f4_question": 'テスト文書で F4 を押し、新しいレイヤーまたはセルが貼り付けられたことを確認しましたか？',
        "f4_no_copy": 'F4: コピーなし。練習用 Photoshop 文書でピクセルレイヤーを選び、Photoshop ↔ Aseprite のメイン画面の Photoshop → Aseprite 行で「コピー」を押すか、F4 をスキップしてください。',
        "ase_missing": 'Aseprite の実行ファイルを確認できません',
        "trust_ready": 'Trust の手順',
        "trust_safe": 'スクリプト権限は Aseprite が管理します。このガイドの練習ドキュメント で File > Scripts から aseprite_copy を実行し、Trust が表示されたら自分で承認してください。貼り付け用スクリプトは有効な Photoshop コピーを用意してから、この練習ドキュメント だけで確認してください。この案内を開いてもショートカットテストは始まりません。',
        "review_titles": ('Photoshop バージョン', '実際の接続', '実行警告', 'スクリプト', 'キー設定', 'Trust', 'F4 の動作', 'F5 の結果'),
        "review_states": ('ガイドでは未検証', 'インストール済み', '登録を確認', 'ユーザーの記録あり', '未確認', 'ユーザー確認済み', '新しい結果 · キー未検証'),
        "ase_stop": 'インストールするには作業を保存して Aseprite を終了し、状態を再確認してください。',
        "install": 'スクリプトとキーをインストール',
        "install_confirm": '既存の F4/F5 の割り当てが置き換わる場合があります。続けますか？',
        "probe_cancel": 'テストを中止',
        "test_heading": 'ショートカットテスト',
        "test_safe": 'ガイドが作成したテスト文書だけを使用します。',
        "probe_wait": 'テスト文書を開いた · 準備完了',
        "f4_ready": 'F4: Photoshop コピーあり · テスト文書で F4 を押してください。',
        "review_open": '移動',
        "warning_choose": '接続ステップで対象の Photoshop を確認してください。',
        "warning_unverified": '設定ファイルまたは実行状態を確認できません。状態を再確認してください。',
        "warning_optional_ready": '現在の設定で続けられます。変更する場合は対象と影響を確認してください。',
        "warning_keep_hint": '警告を維持して次へ進めます。',
        "scripts_title": 'スクリプトのインストール',
        "keys_title": 'F4 / F5 の登録',
        "trust_title": 'スクリプトの実行権限',
        "verified": '確認済み',
        "action_required": '要対応',
        "user_confirmed": 'ユーザー確認済み',
        "user_required": 'ユーザー確認が必要',
        "not_verified": '未検証',
        "optional": '任意',
        "copy_function": 'Aseprite からコピー',
        "paste_function": 'Aseprite に貼り付け',
        "open_test": 'Aseprite でコピー練習ファイルを開く',
        "open_requested": '練習ドキュメントを開くよう要求しました。Aseprite で開いたことを確認してください。',
        "use_running": 'Aseprite が起動中の場合は、既存のウィンドウで Copy practice を開いてください。',
        "open_failed": '直接開けませんでした。選択した Copy practice を Aseprite で開いてください。',
        "finish_test": 'テストを終了',
        "test_close_note": 'テスト文書は保存せずに閉じて構いません。',
        "finish_next": '終了して次へ',
        "skip_test_next": 'テストをスキップ',
        "retry_test": '再テスト',
        "preparing": '準備中',
        "waiting": '新しい結果を待機',
        "observed": '新しい結果を確認',
        "paste_ready": 'Photoshop コピーあり',
        "paste_missing": 'Photoshop コピーなし',
        "connection_help": '実際の接続を確認するには、使い方を参照し、練習用文書で双方向の転送を試してください。',
    },
}
for _language, _flow in GUIDE_FLOW.items():
    LANG[_language].update({f"guide_flow_{key}": value for key, value in _flow.items()})

for _key, _ko, _en, _ja in (
    ("ase_close_work", "업데이트하려면 작업을 저장하고 Aseprite를 종료해 주세요.",
     "Save your work and close Aseprite before updating.", "更新するには作業を保存して Aseprite を終了してください。"),
    ("ase_close_unknown", "Aseprite가 종료됐는지 확인할 수 없습니다. 작업을 저장하고 종료한 뒤 상태를 다시 확인해 주세요.",
     "Aseprite's status is unknown. Save your work, close it, then check again.", "Aseprite の終了を確認できません。作業を保存して終了し、状態を再確認してください。"),
    ("ase_check_closed", "Aseprite 종료 여부 다시 확인", "Check whether Aseprite is closed", "Aseprite の終了を再確認"),
    ("ase_approval_preview", "연습 중 스크립트 실행 승인창이 나타날 수 있습니다.", "A script permission prompt may appear during practice.",
     "練習中にスクリプト実行の許可画面が表示されることがあります。"),
    ("ase_manual_run", "메뉴에서 직접 실행", "Run from the menu", "メニューから実行"),
    ("ase_approval_title", "파일 접근 승인", "File access approval", "ファイルアクセスの許可"),
    ("ase_execution", "스크립트 실행", "Script execution", "スクリプト実行"),
    ("ase_both_observed", "복사·붙여넣기 결과 수신", "Copy and paste results received", "コピーと貼り付けの結果を受信"),
    ("ase_copy_observed", "복사 스크립트 실행 확인", "Copy script executed", "コピースクリプトの実行を確認"),
    ("ase_execution_optional", "연습에서 확인할 수 있음", "Can be checked in practice", "練習で確認できます"),
    ("f5_open_location", "연습 파일 위치 열기", "Open practice file location", "練習ファイルの場所を開く"),
    ("f5_pick", "타임라인에서 Layer 1의 1번 셀을 선택하세요. 3번 프레임도 사용할 수 있고 2번은 비어 있습니다.",
     "Select the Layer 1 cel in frame 1. Frame 3 also works; frame 2 is empty.",
     "Layer 1 のフレーム 1 のセルを選びます。3 も使用でき、2 は空です。"),
    ("f5_press", "Aseprite 창에서 F5를 누르세요.", "Press F5 in the Aseprite window.", "Aseprite で F5 を押します。"),
    ("f5_new_file", "새 연습 파일 준비", "Prepare a fresh practice file", "新しい練習ファイルを用意"),
    ("welcome_step", "초기 설정 시작", "Welcome", "初期設定を始める"),
    ("welcome_intro", "레이어와 프레임을 Photoshop과 Aseprite 사이에서 주고받으세요.",
     "Move layers and frames between Photoshop and Aseprite.", "Photoshop と Aseprite の間でレイヤーとフレームをやり取りできます。"),
    ("welcome_items", ("사용할 Photoshop 연결", "Aseprite 스크립트와 단축키 준비", "복사와 붙여넣기 연습"),
     ("Connect Photoshop", "Prepare Aseprite scripts and shortcuts", "Practise copy and paste"),
     ("Photoshop に接続", "Aseprite のスクリプトとキーを準備", "コピーと貼り付けを練習")),
    ("warning_observe", "실제 승인창이 뜨는지는 Photoshop 연습 복사에서 확인할 수 있습니다.",
     "Check whether a confirmation appears during the Photoshop practice copy.",
     "確認画面が表示されるかは Photoshop の練習コピーで確認できます。"),
    ("warning_on_short", "경고 켜기 · 권장", "Warnings on · recommended", "警告オン · 推奨"),
    ("warning_off_short", "경고 끄기", "Warnings off", "警告オフ"),
    ("practice_open_copy", "복사 연습 파일 표시", "Show the copy practice file", "コピー練習ファイルを表示"),
    ("practice_steps_f5", "Aseprite에서 복사 연습 파일을 열고, 타임라인의 1번 프레임에서 Layer 1 셀을 클릭한 뒤 F5를 누르세요. 3번도 사용할 수 있고, 2번은 비어 있습니다.",
     "Open the copy practice file in Aseprite, click the Layer 1 cel in frame 1, and press F5. Frame 3 also works; frame 2 is empty.",
     "Aseprite でコピー練習ファイルを開き、フレーム 1 の Layer 1 のセルを選び、F5 を押します。フレーム 3 も使えます。2 は空です。"),
    ("practice_trust_note", "파일 접근을 묻는 창이 뜨면 이 도구의 스크립트가 맞는지 확인하고 직접 허용하세요. 이미 승인했다면 창이 뜨지 않을 수 있습니다.",
     "If asked for file access, confirm it is this tool’s script and allow it yourself. Already approved scripts may not prompt.",
     "ファイルアクセスを求められたら、このツールのスクリプトか確認して許可してください。許可済みの場合は表示されないことがあります。"),
    ("practice_menu_help", "F5: 복사 연습 파일에서 그림이 있는 셀을 선택한 뒤 File → Scripts → aseprite_copy를 실행합니다.\nF4: 가이드에서 Photoshop 연습 복사를 준비한 뒤, 빈 붙여넣기 연습 파일에서 File → Scripts → aseprite_paste를 실행합니다.",
     "F5: In the copy practice file, select a painted cel, then use File → Scripts → aseprite_copy.\nF4: Prepare the Photoshop copy in the guide, then use File → Scripts → aseprite_paste in the blank paste practice file.",
     "F5：コピー練習ファイルで絵のあるセルを選び、File → Scripts → aseprite_copy を実行します。\nF4：ガイドで Photoshop のコピーを準備し、空の練習ファイルで File → Scripts → aseprite_paste を実行します。"),
    ("practice_f5_delayed", "결과가 없으면 Copy practice 탭, 프레임 1 또는 3의 그림이 있는 셀과 승인창을 확인한 뒤 F5를 다시 누르세요.",
     "No result? Check the Copy practice tab, a painted cel in frame 1 or 3, and any permission prompt. Then press F5 again.",
     "結果が出ない場合は、Copy practice タブ、フレーム 1 または 3 の絵があるセル、許可画面を確認して F5 を押し直してください。"),
    ("practice_f4_safety", "F4를 누르기 전에 Paste practice 탭이 활성화됐는지 확인하세요. 업무 탭에서는 일반 붙여넣기가 실행됩니다.",
     "Before pressing F4, check that Paste practice is the active tab. F4 in a work tab runs a regular paste.",
     "F4 の前に Paste practice タブが選択されていることを確認してください。作業タブでは通常の貼り付けになります。"),
    ("practice_f4_delayed", "자동 결과가 아직 없습니다. 대상 탭과 승인창을 확인하고 다시 시도하세요. 그림이 실제로 보이면 아래 버튼으로 기록할 수 있습니다.",
     "No result received yet. Check the target tab and any permission prompt, then retry. If you see the image, you can record that below.",
     "結果はまだ受信していません。対象タブと許可画面を確認して再試行してください。画像が見えた場合は下のボタンで記録できます。"),
    ("update_scripts", "Aseprite 스크립트 업데이트 확인", "Review Aseprite script update", "Aseprite スクリプトの更新を確認"),
    ("trust_history", "이전 사용자 확인 기록 · 현재 권한은 별도", "Previous user confirmation · current permission is separate",
     "以前のユーザー確認 · 現在の許可状態とは別"),
    ("visual_layers", ("레이어 패널", "픽셀 레이어", "폴더"), ("Layers panel", "Pixel layer", "Folder"), ("レイヤーパネル", "ピクセルレイヤー", "フォルダー")),
    ("visual_edit", ("원본", "좌우 반전", "90° 회전"), ("Original", "Flip", "Rotate 90°"), ("元の画像", "左右反転", "90° 回転")),
    ("visual_transfer", ("복사", "붙여넣기 · F4", "복사 · F5", "붙여넣기"), ("Copy", "Paste · F4", "Copy · F5", "Paste"),
     ("コピー", "貼り付け · F4", "コピー · F5", "貼り付け")),
    ("visual_paste", ("빈 셀", "붙여넣기 후"), ("Blank cel", "After paste"), ("空のセル", "貼り付け後")),
    ("remember_alignment", "선택한 정렬 기억하기", "Remember alignment", "選択した整列を記憶"),
    ("rescan_paths", "설치 경로 다시 찾기", "Find installations again", "インストール先を再検索"),
    ("path_not_found", "설치 경로를 찾지 못했습니다.", "No installation was found.", "インストール先が見つかりませんでした。"),
    ("select_install", "사용할 설치 경로를 선택하세요.", "Choose an installation.", "使用するインストール先を選んでください。"),
    ("warning_edit", "경고 켜기 / 끄기", "Turn warnings on / off", "警告のオン / オフ"),
    ("warning_confirm", "선택한 버전의 모든 외부 JSX에 적용됩니다. 기존 설정은 백업됩니다. 이 설정으로 변경할까요?",
     "This affects all external JSX scripts for the selected version. Existing settings are backed up. Apply this choice?",
     "選択したバージョンの外部 JSX すべてに適用されます。既存の設定はバックアップされます。変更しますか？"),
    ("ase_files_old", "스크립트: 업데이트 필요", "Scripts: update available", "スクリプト：更新が必要"),
    ("ase_files_missing", "스크립트: 설치 필요", "Scripts: installation needed", "スクリプト：インストールが必要"),
    ("ase_binds_conflict", "이미 사용 중인 단축키: {keys}", "Shortcuts already in use: {keys}", "使用中のショートカット：{keys}"),
    ("ase_replace_binds", "{keys}의 기존 할당을 백업한 뒤 이 도구에 다시 할당할까요?",
     "Back up the current assignments for {keys} and reassign them to this tool?",
     "{keys} の割り当てをバックアップし、このツールに割り当て直しますか？"),
    ("ase_install_ok", "파일을 확인했습니다. Aseprite를 열어 단축키를 테스트할 수 있습니다.",
     "Files are ready. Open Aseprite to test the shortcuts.", "準備ができました。Aseprite を開いてショートカットを試せます。"),
    ("ase_trust_action", "스크립트 실행 승인 방법", "How to approve scripts", "スクリプト実行の許可方法"),
    ("ase_trust_steps", ("연습 문서에서 File → Scripts를 여세요.\n"
                         "aseprite_copy와 aseprite_paste를 각각 실행하세요. 처음 실행하면 파일 읽기·쓰기를 묻는 승인창이 나타날 수 있습니다.\n"
                         "이 도구의 스크립트가 맞는지 확인한 뒤 허용하세요. 이미 허용했다면 창이 나오지 않을 수 있습니다. 이후 가이드에서 F5와 F4를 시험하세요."),
     ("In the practice document, open File → Scripts.\n"
      "Run aseprite_copy and aseprite_paste. The first run may ask for permission to read or write files.\n"
      "Allow only after identifying the installed scripts. Already approved scripts may not show a prompt. Then test F5 and F4 in the guide."),
     ("練習ドキュメントで File → Scripts を開きます。\n"
      "aseprite_copy と aseprite_paste を実行します。初回はファイルの読み書きの許可を求められることがあります。\n"
      "インストールしたスクリプトだと確認して許可してください。許可済みの場合は表示されないことがあります。そのあと F5 と F4 を試します。")),
    ("f5_lesson", "1. Aseprite에서 연습 문서를 엽니다.\n2. 타임라인에서 그림이 있는 셀을 선택합니다.\n3. 준비되면 Aseprite에서 F5를 누릅니다. 최초에는 스크립트 승인창이 뜰 수 있습니다.",
     "1. Open the practice document in Aseprite.\n2. Select its painted cel in the timeline.\n3. When ready, press F5 in Aseprite. A first-run script prompt may appear.",
     "1. Aseprite で練習ドキュメント を開きます。\n2. タイムラインの絵があるセルを選びます。\n3. 準備ができたら F5 を押します。初回は許可画面が表示されることがあります。"),
    ("f4_next", "F4 붙여넣기 연습으로", "Continue to F4 practice", "F4 の練習へ"),
    ("f4_open_ps", "Photoshop에서 연습 문서 열기", "Open the practice document in Photoshop", "Photoshop で練習ドキュメントを開く"),
    ("practice_open_failed", "연습 문서를 열지 못했습니다. Photoshop에 실행 확인창이 있는지 확인하고 다시 열어 주세요.", "Could not open the practice document. Check for a Photoshop approval prompt, then try opening it again.", "練習ドキュメントを開けませんでした。Photoshop の実行確認を確認して開き直してください。"),
    ("practice_source_changed", "이 실습에서 연 Photoshop 탭을 선택하거나 연습 문서를 다시 열어 주세요. 현재 문서는 복사하지 않았습니다.", "Select the Photoshop tab opened for this exercise, or reopen the practice document. The current document was not copied.", "この練習で開いた Photoshop のタブを選ぶか、練習ドキュメントを開き直してください。現在の文書はコピーしていません。"),
    ("ps_open_document", "Photoshop에서 복사할 문서를 열고 레이어를 선택한 뒤 다시 복사해 주세요.", "Open a document in Photoshop, select your layers, then copy again.", "Photoshop で文書を開いてレイヤーを選び、コピーし直してください。"),
    ("practice_opening", "Photoshop에서 연습 문서를 여는 중…", "Opening the practice document in Photoshop…", "Photoshop で練習ドキュメントを開いています…"),
    ("practice_open_first", "Photoshop에서 이 실습 전용 문서를 먼저 열어 주세요.", "Open this exercise’s document in Photoshop first.", "最初に Photoshop でこの練習用のドキュメントを開いてください。"),
    ("practice_select_psd", "Photoshop 레이어 패널에서 01을 클릭한 뒤 Shift를 누른 채 04를 클릭하세요. 01~04가 모두 선택되면 여기서 복사하세요.", "In Photoshop’s Layers panel, click 01, then Shift-click 04. Once all four layers are selected, copy from here.", "Photoshop のレイヤーパネルで 01 をクリックし、Shift を押しながら 04 をクリックします。4 枚すべてを選んだらここでコピーします。"),
    ("practice_count_required", "연습 레이어 {count}개를 모두 선택한 뒤 다시 복사해 주세요.", "Select all {count} practice layers and copy again.", "練習レイヤー {count} 枚をすべて選んでコピーし直してください。"),
    ("practice_copied_count", "레이어 {count}개 복사됨", "Layers copied: {count}", "コピーしたレイヤー: {count} 枚"),
    ("practice_pasted_count", "레이어 {count}개 붙여넣기 확인됨", "Layers pasted: {count}", "貼り付けを確認: {count} 枚"),
    ("practice_help", "결과가 오지 않나요?", "No result yet?", "結果が届かない場合"),
    ("practice_f5_failure", "복사가 완료되지 않았습니다. Aseprite의 오류 안내를 확인하고, 1번 또는 3번 프레임의 그림이 있는 셀에서 다시 시도해 주세요.", "Copy did not complete. Check the Aseprite message and try a painted cel in frame 1 or 3.", "コピーが完了しませんでした。Aseprite の案内を確認し、フレーム 1 または 3 の絵があるセルで再試行してください。"),
    ("practice_f5_success", "복사 연습에 성공했습니다. 작업을 보호하기 위해 연습 복사본은 메인 클립보드나 미리보기에 표시하지 않습니다.", "Copy practice succeeded. To protect your work, the practice copy is not shown in the main clipboard or preview.", "コピー練習に成功しました。作業を保護するため、練習用コピーはメインのクリップボードやプレビューに表示されません。"),
    ("connection_welcome", "먼저 사용할 Photoshop을 확인해 볼게요. 아래 버전과 경로가 맞는지 확인해 주세요.", "First, check the Photoshop version and path you want to use.", "最初に、使用する Photoshop のバージョンとパスを確認してください。"),
    ("connection_continue", "이 버전으로 계속", "Use this version", "このバージョンで続ける"),
    ("connection_continue_ase", "Aseprite 설정 계속", "Continue to Aseprite setup", "Aseprite の設定へ"),
    ("connection_without_ps", "Photoshop을 찾지 못해도 Aseprite 스크립트와 단축키를 먼저 설정할 수 있습니다.", "You can set up Aseprite scripts and shortcuts even if Photoshop was not found.", "Photoshop が見つからなくても Aseprite のスクリプトとキーを設定できます。"),
    ("practice_timeline_tab", "타임라인이 보이지 않으면 Aseprite에서 Tab을 눌러 표시하세요.", "If the timeline is hidden, press Tab in Aseprite to show it.", "タイムラインが非表示の場合は、Aseprite で Tab を押してください。"),
    ("practice_prompt_behind", "승인창이 보이지 않으면 Bridge를 최소화하고 작업 표시줄에서 Aseprite를 선택하세요.", "If the approval prompt is hidden, minimize Bridge and select Aseprite on the taskbar.", "許可画面が隠れている場合は Bridge を最小化し、タスクバーから Aseprite を選択してください。"),
    ("ase_binds_review_unknown", "F4/F5 충돌을 확인할 수 없습니다. Aseprite 단축키 설정 파일을 먼저 확인해 주세요.", "F4/F5 conflicts could not be checked. Review the Aseprite shortcut settings file first.", "F4/F5 の競合を確認できません。先に Aseprite のショートカット設定ファイルを確認してください。"),
    ("ase_install_no_conflict", "현재 F4/F5 단축키 충돌은 없습니다. Bridge 스크립트와 단축키를 설치할까요?", "No F4/F5 shortcut conflicts were found. Install the Bridge scripts and shortcuts?", "F4/F5 の競合は見つかりませんでした。スクリプトとショートカットをインストールしますか？"),
    ("ase_install_backup", "교체하는 기존 파일은 Aseprite 설정 폴더에 .bak 파일로 보관됩니다:\n{path}", "Existing files that are replaced are backed up as .bak files in the Aseprite settings folder:\n{path}", "置き換える既存ファイルは Aseprite の設定フォルダーに .bak として保存されます：\n{path}"),
    ("intro_setup", "초기 설정 시작", "Start setup", "初期設定を始める"),
    ("intro_work", "바로 작업하기", "Go to workspace", "作業画面へ"),
    ("intro_photoshop_ready", "Photoshop 설치 확인: {name}", "Photoshop installation found: {name}", "Photoshop のインストールを確認: {name}"),
    ("intro_scripts_ready", "Aseprite 스크립트 최신 상태 · 실제 실행은 아직 확인하지 않음", "Aseprite scripts are current; execution is not yet verified", "Aseprite スクリプトは最新版です。実行は未確認です"),
    ("intro_keys_registered", "F4/F5 등록 확인 · 실제 키 동작은 아직 확인하지 않음", "F4/F5 are registered; key operation is not yet verified", "F4/F5 の登録を確認しました。実際のキー動作は未確認です"),
    ("intro_keys_missing", "F4/F5 등록을 가이드에서 확인할 수 있습니다.", "Check F4/F5 registration in the setup guide.", "初期設定ガイドで F4/F5 の登録を確認できます"),
    ("intro_normal", "기본 · 레이어 유지", "Normal · Keep layers", "基本 · レイヤーを保持"),
    ("intro_frames", "레이어 → 프레임", "Layer → Frames", "レイヤー → フレーム"),
    ("intro_edit_alignment", "복사 레이어를 반전·회전하거나, 붙여넣을 위치를 정렬 기준으로 정합니다.", "Flip or rotate copied layers, and choose how to align them when pasting.", "コピーしたレイヤーを反転・回転し、貼り付け時の整列基準を選べます。"),
    ("intro_original", "원본", "Original", "元の画像"),
    ("intro_forward", "Photoshop → Aseprite", "Photoshop → Aseprite", "Photoshop → Aseprite"),
    ("intro_reverse", "Aseprite → Photoshop", "Aseprite → Photoshop", "Aseprite → Photoshop"),
    ("practice_menu_capture", "Aseprite 1.3.18.6 실제 메뉴 · 보라색 테두리: File, Scripts, 복사·붙여넣기 스크립트", "Aseprite 1.3.18.6 menu · outlines show File, Scripts, and the copy/paste scripts", "Aseprite 1.3.18.6 の実際のメニュー · 紫枠は File、Scripts、コピー・貼り付けスクリプト"),
    ("practice_access_capture", "Aseprite의 실제 읽기 권한 안내 예시 (로컬 경로 가림)", "Example of Aseprite’s actual read-access prompt (local paths redacted)", "Aseprite の実際の読み取り許可画面の例 (ローカルパスは非表示)"),
    ("f4_open_ase", "Aseprite에서 연습 문서 열기", "Open the practice document in Aseprite", "Aseprite で練習ドキュメントを開く"),
    ("f4_open_manually", "탐색기에 표시된 파일을 Aseprite에서 열고 연습 탭을 선택해 주세요.", "Open the highlighted file in Aseprite and select its tab.", "選択されたファイルを Aseprite で開き、そのタブを選んでください。"),
    ("f4_paste_button", "연습 그림 붙여넣기", "Paste the practice image", "練習画像を貼り付ける"),
    ("f4_button_only", "붙여넣기 성공 · F4 단축키는 미확인", "Paste succeeded · F4 shortcut not verified", "貼り付け成功 · F4 キーは未確認"),
    ("f4_verify_key", "단축키도 확인하려면 같은 연습 탭에서 F4를 직접 눌러 보세요.", "To verify the shortcut too, press F4 directly in the same practice tab.", "ショートカットも確認するには、同じ練習タブで F4 を直接押してください。"),
    ("f4_button_select", "Aseprite에서 연습 탭을 먼저 선택해 주세요. 열린 탭과 F4 등록을 확인한 후 다시 시도하세요.", "Select the practice tab in Aseprite first. Check the open tab and F4 registration, then try again.", "先に Aseprite の練習タブを選んでください。タブと F4 の登録を確認して再試行してください。"),
    ("f4_copy_practice", "Photoshop에서 연습 그림 복사", "Copy the Photoshop practice image", "Photoshop の練習画像をコピー"),
    ("f4_lesson", "Photoshop에서 연습 PNG를 열어 픽셀 레이어를 선택한 다음 이 화면에서 복사하세요. 업무 문서는 복사하지 않습니다.",
     "Open the practice PNG in Photoshop, select its pixel layer, then copy from this guide. Work documents are not copied.",
     "Photoshop で練習用 PNG を開き、ピクセルレイヤーを選んでこの画面からコピーします。作業中の文書はコピーしません。"),
    ("f4_wait_practice", "연습 문서를 열고 첫 프레임의 일반 레이어 셀을 선택하세요. Aseprite에서 F4를 누르거나 아래 버튼으로 붙여넣으세요.",
     "Open the practice document and select a regular layer’s cel in frame 1. Press F4 in Aseprite or use the paste button below.",
     "練習文書を開き、フレーム 1 の通常レイヤーのセルを選びます。Aseprite で F4 を押すか、下のボタンを使ってください。"),
    ("practice_copy_busy", "연습 그림을 복사하는 중…", "Copying the practice image…", "練習画像をコピーしています…"),
    ("practice_wrong_source", "Photoshop에서 연습 문서 탭을 선택한 다음 다시 복사해 주세요. 현재 문서는 복사하지 않았습니다.",
     "Activate the practice document in Photoshop and try again. The current document was not copied.",
     "Photoshop で練習ドキュメントを選んで再試行してください。現在のドキュメントはコピーしていません。"),
    ("practice_expired", "연습 복사본이 만료되었습니다. 다시 복사해 주세요.",
     "The practice copy expired. Copy it again.", "練習用のコピーが期限切れです。コピーし直してください。"),
    ("f4_observed", "붙여넣기 결과 수신", "Paste result received", "貼り付け結果を受信"),
    ("f4_eye", "연습 문서에 그림이 보입니다", "I can see the image in the practice document", "練習ドキュメントに画像が表示されています"),
    ("usage_topics", ("PS → Aseprite", "Aseprite → PS", "프레임 모드", "정렬", "편집", "주의"),
     ("PS → Aseprite", "Aseprite → PS", "Frame modes", "Alignment", "Editing", "Notes"),
     ("PS → Aseprite", "Aseprite → PS", "フレームモード", "整列", "編集", "注意")),
    ("usage_select", "레이어 선택", "Select layers", "レイヤーを選択"),
    ("usage_target", "대상 문서와 셀 선택", "Select the destination cel", "貼り付け先のセルを選択"),
    ("ase_practice_doc", "연습 문서 열기", "Open the practice document", "練習ドキュメントを開く"),
):
    for _language, _value in zip(("ko", "en", "ja"), (_ko, _en, _ja)):
        LANG[_language][_key] = _value


def diagnostic_event(job_id, component, state, **details):
    return {"timestamp": datetime.datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "job_id": job_id or "-", "component": component, "state": state, "details": details}


def redact_diagnostic(value):
    if isinstance(value, dict):
        return {str(k): redact_diagnostic(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_diagnostic(v) for v in value]
    if isinstance(value, str):
        value = re.sub(r"[A-Za-z]:[\\/][^\r\n\"<>]*", "<local-path>", value)
        value = re.sub(r"\\\\[^\r\n\"<>]+", "<network-path>", value)
        value = re.sub(r"[^\s\"<>]+\.(?:psd|psb)\b", "<document>", value, flags=re.I)
    return value


class DiagnosticLog:
    def __init__(self, directory):
        self.directory = directory
        self.listener = None
        self.handler = None
        self.logger = logging.Logger("bridge-" + uuid.uuid4().hex)
        self.logger.addHandler(logging.NullHandler())
        try:
            os.makedirs(directory, exist_ok=True)
            class SafeFileHandler(logging.handlers.RotatingFileHandler):
                def handleError(self, record):
                    pass
            self.handler = SafeFileHandler(os.path.join(directory, "bridge.log"),
                                           maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
            self.handler.setFormatter(logging.Formatter("%(message)s"))
            self.queue = queue.SimpleQueue()
            self.logger.addHandler(logging.handlers.QueueHandler(self.queue))
            self.listener = logging.handlers.QueueListener(self.queue, self.handler)
            self.listener.start()
        except Exception:
            if self.handler:
                self.handler.close()

    def write(self, event):
        try:
            self.logger.info(json.dumps(redact_diagnostic(event), ensure_ascii=False))
        except Exception:
            pass

    def close(self):
        try:
            if self.listener:
                self.listener.stop()
            if self.handler:
                self.handler.close()
        except Exception:
            pass


def load_settings():
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            pass
    return {} # 빈 딕셔너리 반환

def save_settings(settings):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=4, ensure_ascii=False)
    except Exception as e:
        print(f"설정 저장 실패: {e}")

# ==========================================
# 설치 경로 탐색 및 환경 구성 함수들
# ==========================================
def _photoshop_query(command):
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; " + command],
        capture_output=True, encoding="utf-8-sig", errors="strict", timeout=10,
        creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout) if result.stdout.strip() else None


def photoshop_exe_info(path):
    if not path or not os.path.isfile(path) or os.path.basename(path).lower() != "photoshop.exe":
        raise ValueError("Photoshop.exe path is invalid: " + str(path))
    literal = os.path.abspath(path).replace("'", "''")
    info = _photoshop_query(
        f"(Get-Item -LiteralPath '{literal}').VersionInfo | "
        "Select-Object ProductName,FileVersion,FileMajorPart | ConvertTo-Json -Compress")
    if not info or "photoshop" not in (info.get("ProductName") or "").lower() or not info.get("FileMajorPart"):
        raise ValueError("Cannot verify Photoshop executable version: " + path)
    return {"path": os.path.abspath(path), "version": info["FileVersion"],
            "major": int(info["FileMajorPart"]), "product": info["ProductName"]}


def running_photoshops():
    items = _photoshop_query(
        "@(Get-Process -Name Photoshop -ErrorAction SilentlyContinue | "
        "Select-Object Id,Path) | ConvertTo-Json -Compress") or []
    if isinstance(items, dict):
        items = [items]
    if any(not item.get("Path") for item in items):
        raise RuntimeError("Cannot read a running Photoshop path (check process permissions).")
    return items


def installed_photoshops(extra_path=""):
    paths = {extra_path} if extra_path else set()
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Photoshop.exe",
                                    0, winreg.KEY_READ | view) as key:
                    paths.add(winreg.QueryValueEx(key, "")[0].strip('"'))
            except OSError:
                pass
            try:
                with winreg.OpenKey(root, r"SOFTWARE\Adobe\Photoshop", 0, winreg.KEY_READ | view) as key:
                    for i in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            with winreg.OpenKey(key, winreg.EnumKey(key, i)) as version_key:
                                paths.add(os.path.join(winreg.QueryValueEx(version_key, "ApplicationPath")[0], "Photoshop.exe"))
                        except OSError:
                            pass
            except OSError:
                pass
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        adobe = os.path.join(base, "Adobe") if base else ""
        if os.path.isdir(adobe):
            for name in os.listdir(adobe):
                if "photoshop" in name.lower():
                    paths.add(os.path.join(adobe, name, "Photoshop.exe"))
    result = {}
    for path in sorted(paths):
        if os.path.isfile(path):
            try:
                info = photoshop_exe_info(path)
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
                continue
            result[os.path.normcase(info["path"])] = info
    return list(result.values())


def resolve_photoshop_target(configured, running, installed):
    # Never substitute a different running version for an explicitly saved path.
    if configured:
        target = photoshop_exe_info(configured)
    elif len(running) == 1:
        target = photoshop_exe_info(running[0]["Path"])
    elif not running and len(installed) == 1:
        target = installed[0]
    else:
        raise ValueError("Select a Photoshop.exe version in Settings before sending a script.")
    expected = os.path.normcase(target["path"])
    if any(os.path.normcase(os.path.abspath(p["Path"])) != expected for p in running):
        raise ValueError("A different Photoshop version is running. Select its executable in Settings, "
                         "or close other Photoshop versions before retrying. Target: " + target["path"])
    return target


def photoshop_config_path(info, appdata=None):
    # A verified EXE's product name is authoritative, not its install folder.
    known_year = {20: 2019, 21: 2020, 22: 2021, 23: 2022, 24: 2023,
                  25: 2024, 26: 2025, 27: 2026}.get(info["major"])
    match = re.fullmatch(r"Adobe Photoshop (20\d{2})", info["product"].strip(), re.IGNORECASE)
    year = int(match.group(1)) if match else known_year
    if known_year and year != known_year:
        raise ValueError("Photoshop product name and executable version disagree.")
    if not year or "beta" in (info["path"] + info["product"]).lower():
        raise ValueError("Cannot identify this Photoshop preferences version safely.")
    adobe = os.path.join(appdata or os.environ["APPDATA"], "Adobe")
    matches = []
    if os.path.isdir(adobe):
        name = f"Adobe Photoshop {year}"
        for entry in os.scandir(adobe):
            if entry.is_dir() and entry.name == name:
                settings = os.path.join(entry.path, name + " Settings")
                if os.path.isdir(settings):
                    matches.append(os.path.join(settings, "PSUserConfig.txt"))
    if len(matches) != 1:
        raise ValueError("Open this Photoshop version once first; its preferences folder was not found uniquely.")
    return matches[0]


def photoshop_warning_config(path):
    raw = b""
    if os.path.isfile(path):
        with open(path, "rb") as stream:
            raw = stream.read()
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    text = raw.decode(encoding)
    values = re.findall(r"(?mi)^\s*WarnRunningScripts\s+([01])\s*(?:#.*)?$", text)
    return raw, encoding, text, values


def set_photoshop_warning(path, enabled):
    # Called only after explicit consent, with Photoshop closed. Preserve all other bytes.
    raw, encoding, text, values = photoshop_warning_config(path)
    option_count = len(re.findall(r"(?mi)^\s*WarnRunningScripts\b", text))
    if option_count > 1:
        raise ValueError("Duplicate WarnRunningScripts options; resolve these manually first.")
    desired = "1" if enabled else "0"
    if values == [desired] or (enabled and not option_count):
        return None
    if option_count and not values:
        raise ValueError("Unrecognized WarnRunningScripts option; edit manually.")
    backup = None
    if os.path.exists(path):
        backup = path + "." + uuid.uuid4().hex + ".bak"
        shutil.copy2(path, backup)
    if values:
        # Change only the option's value; preserve comments, encoding and line endings.
        text = re.sub(r"(?mi)^([^\S\r\n]*WarnRunningScripts[^\S\r\n]+)[01]\b",
                      lambda match: match[1] + desired, text)
        data = text.encode(encoding)
        if encoding == "utf-16":
            data = raw[:2] + text.encode("utf-16-le" if raw.startswith(b"\xff\xfe") else "utf-16-be")
        if encoding == "utf-8-sig" and not raw.startswith(b"\xef\xbb\xbf"):
            data = data[3:]
    else:
        suffix = ("" if not text or text.endswith(("\n", "\r")) else "\r\n") + "WarnRunningScripts 0\r\n"
        encoded = suffix.encode(encoding)
        if encoding == "utf-16":
            encoded = suffix.encode("utf-16-le" if raw.startswith(b"\xff\xfe") else "utf-16-be")
        elif encoding == "utf-8-sig":
            encoded = suffix.encode("utf-8")
        data = raw + encoded
    temporary = path + "." + uuid.uuid4().hex + ".tmp"
    try:
        with open(temporary, "xb") as stream:
            stream.write(data)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
    return backup


def disable_photoshop_warning(path):
    return set_photoshop_warning(path, False)


def configure_photoshop_warning(parent, lang, settings, target_path, *, enabled=None):
    from PySide6.QtWidgets import QInputDialog

    try:
        info = photoshop_exe_info(target_path())
        path = photoshop_config_path(info)
        _, _, text, values = photoshop_warning_config(path)
        option_count = len(re.findall(r"(?mi)^\s*WarnRunningScripts\b", text))
        if option_count and (option_count != 1 or not values):
            raise ValueError("Resolve duplicate or invalid WarnRunningScripts options first.")
        choices = (lang["guide_warning_keep_title"], lang["guide_warning_off_title"])
        title = lang["ps_warning_title"]
        runtime = "guide_ps_runtime_unknown"
        try:
            running = running_photoshops()
            runtime = ("guide_ps_running" if any(os.path.normcase(p["Path"]) == os.path.normcase(info["path"])
                                                 for p in running) else "guide_ps_closed")
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
            pass
        if enabled is None:
            label = f"{info['product']} · {info['version']}\n{lang[runtime]}\n{lang['warning_observe']}\n\n{lang['guide_warning_optional']}"
            choice, ok = QInputDialog.getItem(parent, title, label, choices, int(values == ["0"]), False)
            if not ok:
                return
            enabled = choice == choices[0]
        else:
            choice = choices[0 if enabled else 1]
        if enabled == (values != ["0"]):
            return
        prompt = lang["ps_warning_info"].format(
            version=info["version"], exe=info["path"], config=path,
            state=", ".join(values) if values else lang["ps_default_warning"])
        prompt = f"{choice}\n\n" + "\n\n".join(prompt.split("\n\n")[:2])
        prompt += f"\n\n{lang['warning_confirm']}\n{lang['guide_warning_optional']}"
        answer = QMessageBox.question(parent, lang["ps_warning_title"], prompt,
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        if running_photoshops():
            QMessageBox.warning(parent, lang["ps_warning_title"], lang["ps_close_first"])
            return
        # Revalidate the selected version/path after consent; never touch another version.
        current = photoshop_exe_info(target_path())
        if (os.path.normcase(current["path"]) != os.path.normcase(info["path"])
                or current["version"] != info["version"] or photoshop_config_path(current) != path):
            raise ValueError("Photoshop preferences target changed.")
        if photoshop_warning_config(path)[2:] != (text, values):
            raise ValueError("Photoshop preferences changed while confirming. Review them again.")
        backup = set_photoshop_warning(path, enabled)
        settings["photoshop_warning_choice"] = {"exe": info["path"], "disabled": not enabled}
        save_settings(settings)
        QMessageBox.information(parent, lang["ps_warning_title"],
                                lang["ps_warning_done"].format(backup=backup or lang["ps_no_backup"]))
        return path
    except Exception as e:
        QMessageBox.warning(parent, lang["ps_warning_title"], str(e))


def find_photoshop_exe() -> str:
    try:
        running = running_photoshops()
        installed = installed_photoshops()
        return resolve_photoshop_target("", running, installed)["path"]
    except Exception:
        return ""


def exe_picker_start(saved, candidates=()):
    if saved and os.path.isfile(saved):
        return os.path.dirname(os.path.abspath(saved))
    return next((os.path.dirname(path) for path in candidates if os.path.isfile(path)),
                os.environ.get("ProgramFiles", os.path.expanduser("~")))


def installed_aseprites(saved=""):
    roots = [os.environ.get(key) for key in ("ProgramFiles", "ProgramFiles(x86)") if os.environ.get(key)]
    steam = {os.path.join(path, "Steam") for path in roots}
    candidates = [saved, shutil.which("aseprite")]
    try:
        items = _photoshop_query("@(Get-Process -Name aseprite -ErrorAction SilentlyContinue | "
                                 "Select-Object Path) | ConvertTo-Json -Compress") or []
        candidates.extend(item.get("Path") for item in ([items] if isinstance(items, dict) else items)
                          if isinstance(item, dict))
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        pass
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            value = winreg.QueryValueEx(key, "SteamPath")[0]
            if isinstance(value, str) and value:
                steam.add(value)
    except (ImportError, OSError):
        pass
    libraries = set(steam)
    for root in steam:
        try:
            with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8-sig") as stream:
                libraries.update(p.replace("\\\\", "\\") for p in
                                 re.findall(r'(?mi)^\s*"path"\s*"([^"]+)"', stream.read(1024 * 1024)))
        except (OSError, UnicodeError):
            pass
    candidates.extend(os.path.join(root, "Aseprite", "aseprite.exe") for root in roots)
    candidates.extend(os.path.join(root, "steamapps", "common", "Aseprite", "aseprite.exe") for root in sorted(libraries))
    unique = {}
    for path in candidates:
        if path and os.path.basename(path).casefold() == "aseprite.exe" and os.path.isfile(path):
            path = os.path.normpath(os.path.abspath(path))
            unique.setdefault(os.path.normcase(path), path)
    return list(unique.values())


def find_aseprite_exe() -> str:
    paths = installed_aseprites()
    return paths[0] if len(paths) == 1 else ""


def bridge_key_match(node, script_path):
    return node.get("command") == "RunScript" and any(
        p.get("name") == "filename" and p.get("value")
        and os.path.normcase(os.path.abspath(p.get("value"))) == os.path.normcase(os.path.abspath(script_path))
        for p in node.findall("param"))


def aseprite_key_conflicts(root, scripts_dir):
    return [hotkey for name, hotkey in (("aseprite_paste.lua", "F4"), ("aseprite_copy.lua", "F5"))
            if any(not bridge_key_match(node, os.path.join(scripts_dir, name))
                   for node in root.iter("key") if node.get("shortcut", "").upper() == hotkey)]


def setup_aseprite_environment(orig_paste_lua, orig_copy_lua, *, replace_conflicts=False):
    import filecmp

    appdata = os.environ.get("APPDATA")
    if not appdata:
        return False, "APPDATA environment variable not found."
    ase_dir = os.path.join(appdata, "Aseprite")
    scripts_dir = os.path.join(ase_dir, "scripts")
    keys_file = os.path.join(ase_dir, "user.aseprite-keys")
    pairs = (("aseprite_paste.lua", "F4", orig_paste_lua), ("aseprite_copy.lua", "F5", orig_copy_lua))
    try:
        if os.path.isfile(keys_file):
            root = ET.parse(keys_file).getroot()
        else:
            root = ET.Element("keyboard", {"version": "1"})
        if root.tag != "keyboard":
            raise ValueError("Unexpected keyboard settings format.")
        conflicts = aseprite_key_conflicts(root, scripts_dir)
        if conflicts and not replace_conflicts:
            return False, "Shortcut conflict: " + ", ".join(conflicts)
        commands = root.find("commands")
        if commands is None:
            commands = ET.SubElement(root, "commands")
        modified = False
        updates = []
        for name, hotkey, source in pairs:
            dest = os.path.join(scripts_dir, name)
            if not os.path.isfile(source):
                raise FileNotFoundError(source)
            if not os.path.isfile(dest) or not filecmp.cmp(source, dest, shallow=False):
                updates.append((source, dest))
            existing = None
            for node in root.iter("key"):
                if node.get("shortcut", "").upper() == hotkey:
                    if existing is None and node in commands and bridge_key_match(node, dest):
                        existing = node
                    else:
                        node.attrib.pop("shortcut")
                        modified = True
            if existing is None:
                node = ET.SubElement(commands, "key", {"command": "RunScript", "shortcut": hotkey})
                ET.SubElement(node, "param", {"name": "filename", "value": dest})
                modified = True

        os.makedirs(scripts_dir, exist_ok=True)

        def replace_file(dest, write):
            if os.path.isfile(dest):
                shutil.copy2(dest, os.path.join(ase_dir, os.path.basename(dest) + "." + uuid.uuid4().hex + ".bak"))
            temporary = dest + "." + uuid.uuid4().hex + ".tmp"
            try:
                write(temporary)
                os.replace(temporary, dest)
            finally:
                if os.path.isfile(temporary):
                    os.unlink(temporary)

        for source, dest in updates:
            replace_file(dest, lambda path: shutil.copy2(source, path))
        if modified:
            replace_file(keys_file, lambda path: ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True))
    except (OSError, ET.ParseError, ValueError) as error:
        return False, str(error)
    return True, ""


# ==========================================
# Worker Threads & Status Pollers
# ==========================================
def make_photoshop_wrapper(target, body_path, attempt_path, token, started_path, result_path, job_path):
    values = [os.path.dirname(target["path"]), str(target["major"]), body_path,
              attempt_path, token, started_path, result_path, job_path]
    args = ", ".join(json.dumps(value, ensure_ascii=True) for value in values)
    return "#target photoshop\n" + r'''
(function(expectedPath, expectedMajor, body, attempt, token, started, result, job) {
    function read(path) {
        var f = new File(path); f.encoding = "UTF-8";
        if (!f.exists || !f.open("r")) return "";
        var s = f.read(); f.close(); return s;
    }
    function write(path, text) {
        var f = new File(path); f.encoding = "UTF-8";
        if (!f.open("w")) throw new Error("Cannot write status: " + path);
        f.write(text); f.close();
    }
    function normalize(path) { return path.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase(); }
    if (read(attempt) !== token) return; // Expired queued launch, not a new success.
    try {
        if (normalize(app.path.fsName) !== normalize(expectedPath) ||
                app.version.split(".")[0] !== expectedMajor) {
            throw new Error("Photoshop target mismatch: " + app.version + " / " + app.path.fsName);
        }
        write(started, app.version + "\n" + app.path.fsName);
        var done = new File(job + "/status_done.json");
        var error = new File(job + "/status_error.txt");
        if (done.exists) done.remove();
        if (error.exists) error.remove();
        $.evalFile(new File(body));
        if (read(attempt) !== token) return;
        if (error.exists) write(result, "error\n" + read(error.fsName));
        else if (done.exists) write(result, "done");
        else write(result, "error\nScript returned without a completion response.");
    } catch (e) {
        if (read(attempt) === token) write(result, "error\n" + e.toString());
    }
})(ARGS);
'''.replace("ARGS", args)


class PhotoshopCLIWorker(QThread):
    RESPONSE_TIMEOUT = 30
    POLL_INTERVAL = 0.5
    result_ready = Signal(bool, str)
    log = Signal(str)
    diagnostic = Signal(object)

    def __init__(self, jsx_template_path, ps_exe_path, job_id, temp_dir, align_mode, frame_mode="normal",
                 language="ko", debug=False, practice_source=None, practice_open=False):
        super().__init__()
        self.jsx_template_path = jsx_template_path
        self.ps_exe_path = ps_exe_path
        self.job_id = job_id
        self.temp_dir = temp_dir
        self.align_mode = align_mode
        self.frame_mode = frame_mode
        self.debug = bool(debug)
        self.practice_source = practice_source
        self.practice_open = practice_open
        self.messages = LANG.get(language, LANG["ko"])
        self.job_path = os.path.join(self.temp_dir, self.job_id)
        self.outcome = None
        self.event_offset = 0

    def trace(self, state, **details):
        try:
            self.diagnostic.emit(diagnostic_event(self.job_id, "PhotoshopWorker", state, **details))
        except Exception:
            pass

    def complete(self, success, message, state):
        self.outcome = (success, message)
        self.trace(state)
        self.result_ready.emit(success, message)

    def read_script_events(self, path):
        try:
            if not os.path.isfile(path):
                return
            with open(path, "rb") as stream:
                stream.seek(self.event_offset)
                for _ in range(100):
                    line = stream.readline(65536)
                    if not line.endswith(b"\n"):
                        break
                    self.event_offset = stream.tell()
                    try:
                        event = json.loads(line.decode("utf-8-sig"))
                        if event.get("attempt") != self.attempt_token:
                            continue
                        self.diagnostic.emit(diagnostic_event(
                            self.job_id, "PhotoshopJSX", event["state"],
                            script_timestamp_ms=event.get("timestamp_ms"), data=event.get("details")))
                    except Exception:
                        self.trace("DIAGNOSTIC_READ_FAILED")
        except Exception:
            self.trace("DIAGNOSTIC_READ_FAILED")

    def trace_render_outputs(self):
        try:
            layers = os.path.join(self.job_path, "layers")
            files = sorted(p for p in os.listdir(layers) if p.lower().endswith(".png")) if os.path.isdir(layers) else []
            samples = []
            for filename in files[:8]:
                try:
                    with Image.open(os.path.join(layers, filename)) as image:
                        sample = {"file": filename, "size": list(image.size)}
                        if image.width * image.height <= 4_000_000:
                            sample["alpha_bbox"] = image.getchannel("A").getbbox() if "A" in image.getbands() else [0, 0, image.width, image.height]
                        else:
                            sample["alpha_measurement"] = "skipped_size_limit"
                        samples.append(sample)
                except Exception:
                    samples.append({"file": filename, "alpha_measurement": "unavailable"})
            self.trace("RENDER_OUTPUT_CHECK", png_count=len(files), samples=samples,
                       alpha_measurement="sampled_pngs" if files else "no_exported_pngs")
        except Exception:
            self.trace("DIAGNOSTIC_READ_FAILED")

    def run(self):
        attempt_path = None
        try:
            self.trace("STARTING")
            running = running_photoshops()
            target = resolve_photoshop_target(
                self.ps_exe_path, running, installed_photoshops() if not self.ps_exe_path else [])
            self.ps_exe_path = target["path"]
            self.trace("TARGET_VALIDATED", version=target["version"], executable=target["path"],
                       was_running=any(os.path.normcase(p["Path"]) == os.path.normcase(self.ps_exe_path)
                                       for p in running))
            self.log.emit(f"[Photoshop] {target['version']} | {self.ps_exe_path}")
            if not os.path.exists(self.job_path):
                os.makedirs(self.job_path)

            done_file = os.path.join(self.job_path, "status_done.json")
            error_file = os.path.join(self.job_path, "status_error.txt")
            if os.path.exists(done_file): os.remove(done_file)
            if os.path.exists(error_file): os.remove(error_file)

            with open(self.jsx_template_path, "r", encoding="utf-8") as f:
                script_content = f.read()

            safe_job_path = self.job_path.replace("\\", "\\\\")
            script_content = script_content.replace('"REPLACE_ME_JOB_PATH"', f'"{safe_job_path}"')
            script_content = script_content.replace('"REPLACE_ME_ALIGN_MODE"', f'"{self.align_mode}"')
            script_content = script_content.replace('"REPLACE_ME_FRAME_MODE"', f'"{self.frame_mode}"')
            script_content = script_content.replace('"REPLACE_ME_DEBUG_ENABLED"', "true" if self.debug else "false")
            script_content = script_content.replace('"REPLACE_ME_PRACTICE_SOURCE"', json.dumps(self.practice_source or ""))
            is_open = getattr(self, "practice_open", False)
            script_content = script_content.replace('"REPLACE_ME_PRACTICE_OPEN"', "true" if is_open else "false")
            exports_layers = not is_open and os.path.basename(self.jsx_template_path) == "photoshop_copy.jsx"

            token = uuid.uuid4().hex
            self.attempt_token = token
            attempt_path = os.path.join(self.job_path, "active_ps_attempt.txt")
            started_path = os.path.join(self.job_path, "ps_started_" + token + ".txt")
            result_path = os.path.join(self.job_path, "ps_result_" + token + ".txt")
            body_path = os.path.join(self.job_path, "ps_body_" + token + ".jsx")
            wrapper_jsx_path = os.path.join(self.job_path, "run_bridge_" + token + ".jsx")
            events_path = os.path.join(self.job_path, "ps_events_" + token + ".jsonl")
            script_content = script_content.replace('"REPLACE_ME_DIAGNOSTICS_PATH"', json.dumps(events_path))
            script_content = script_content.replace('"REPLACE_ME_ATTEMPT_TOKEN"', json.dumps(token))
            with open(attempt_path, "w", encoding="utf-8") as f:
                f.write(token)
            with open(body_path, "w", encoding="utf-8") as f:
                f.write(re.sub(r"(?m)^\s*#target[^\r\n]*", "", script_content))
            with open(wrapper_jsx_path, "w", encoding="utf-8") as f:
                f.write(make_photoshop_wrapper(target, body_path, attempt_path, token,
                                               started_path, result_path, self.job_path))
            self.trace("COMMAND_PREPARED", frame_mode=self.frame_mode, align_mode=self.align_mode, debug=self.debug)

            self.log.emit("🔄 [CLI] 전송 중... (Sending command...)")

            subprocess.Popen([self.ps_exe_path, wrapper_jsx_path], creationflags=subprocess.CREATE_NO_WINDOW)
            self.trace("PROCESS_LAUNCHED")
            
            timeout = self.RESPONSE_TIMEOUT
            start_time = time.time()
            script_started = False
            
            while time.time() - start_time < timeout:
                if getattr(self, "isInterruptionRequested", lambda: False)():
                    self.complete(False, self.messages["diag_cancelled"], "CANCELLED")
                    return
                if not script_started and os.path.exists(started_path):
                    script_started = True
                    self.trace("SCRIPT_STARTED")
                self.read_script_events(events_path)
                if os.path.exists(result_path):
                    with open(result_path, "r", encoding="utf-8-sig") as f:
                        response = f.read()
                    if response == "done":
                        self.trace("RESPONSE_RECEIVED", response="done")
                        if exports_layers:
                            self.trace_render_outputs()
                            with open(os.path.join(self.job_path, "ps_copy_accepted.txt"), "w", encoding="utf-8") as f:
                                f.write(token)
                        self.complete(True, "Success", "COMPLETED")
                        return
                    if response.startswith("error\n"):
                        self.trace("RESPONSE_RECEIVED", response="error", script_error=response[6:])
                        if exports_layers:
                            self.trace_render_outputs()
                        reason = response[6:]
                        key = {"PS2ASE_NO_ACTIVE_DOCUMENT": "ps_open_document",
                               "PS2ASE_PRACTICE_OPEN_FAILED": "practice_open_failed",
                               "PS2ASE_PRACTICE_SOURCE_MISMATCH": "practice_source_changed"}.get(reason)
                        self.complete(False, self.messages[key] if key else self.messages["ps_script_error"] + reason,
                                      "FAILED")
                        return
                    
                time.sleep(self.POLL_INTERVAL)

            try:
                remaining = running_photoshops()
                alive = any(os.path.normcase(p["Path"]) == os.path.normcase(self.ps_exe_path)
                            for p in remaining)
                reason = "ps_timeout_running" if os.path.exists(started_path) else "ps_timeout_pending"
                if not alive:
                    reason = "ps_timeout_closed"
            except Exception:
                reason = "ps_timeout_unknown"
            self.complete(False, self.messages[reason], "TIMEOUT")

        except Exception as e:
            self.trace("PYTHON_EXCEPTION", traceback=traceback.format_exc())
            self.complete(False, f"시스템 에러 (System error): {str(e)}", "FAILED")
        finally:
            self.trace("CLEANUP_STARTED")
            if attempt_path:
                try:
                    with open(attempt_path, "w", encoding="utf-8") as f:
                        f.write("")
                except Exception:
                    self.trace("CLEANUP_WARNING", traceback=traceback.format_exc())
            self.trace("CLEANUP_COMPLETED")

def guide_paste_request_path():
    return os.path.join(BRIDGE_DATA_DIR, "guide_paste_request.json")


def read_guide_paste_request(path):
    try:
        with open(path, encoding="utf-8") as stream:
            request = json.load(stream)
        if isinstance(request, dict):
            return request
    except (OSError, ValueError):
        pass
    return {}


def clear_guide_paste_request(token, *, expired_only=False):
    path = guide_paste_request_path()
    lock = QLockFile(path + ".lock")
    if not lock.tryLock(250):
        return
    try:
        request = read_guide_paste_request(path)
        if request.get("nonce") == token and (not expired_only or request.get("expires", 0) <= time.time()):
            os.unlink(path)
    except (OSError, TypeError):
        pass
    finally:
        lock.unlock()


class AsepriteWorker(QThread):
    finished = Signal()
    error = Signal(str)
    log = Signal(str)

    def __init__(self, ase_exe, lua_path=None, trigger_hotkey=False, practice_request=None):
        super().__init__()
        self.ase_exe = ase_exe
        self.lua_path = lua_path
        self.trigger_hotkey = trigger_hotkey
        self.practice_request = practice_request

    def run(self):
        try:
            if self.trigger_hotkey:
                import win32gui
                import win32con
                import time
                hwnd = self.practice_window() if self.practice_request else win32gui.FindWindow("Aseprite", None)
                if hwnd == 0 and not self.practice_request:
                    def callback(h, hwnds):
                        title = win32gui.GetWindowText(h)
                        if "Aseprite" in title: hwnds.append(h)
                        return True
                    hwnds = []
                    win32gui.EnumWindows(callback, hwnds)
                    if hwnds: hwnd = hwnds[0]

                if hwnd == 0:
                    raise Exception("Aseprite가 실행 중이 아닙니다. (Aseprite is not running)")

                if win32gui.IsIconic(hwnd):
                    win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
                    
                win32gui.SetForegroundWindow(hwnd)
                time.sleep(0.1)
                if self.practice_request:
                    if win32gui.GetForegroundWindow() != hwnd or not self.is_practice_window_title(win32gui.GetWindowText(hwnd)):
                        raise RuntimeError("Practice window did not receive focus")
                    self.publish_practice_request()

                import ctypes
                VK_F4 = 0x73
                VK_F5 = 0x74
                KEYEVENTF_KEYUP = 0x0002
                
                vk_code = VK_F5 if "copy" in (self.lua_path or "") else VK_F4
                hotkey_name = "F5" if "copy" in (self.lua_path or "") else "F4"
                if self.practice_request and (self.isInterruptionRequested()
                                              or win32gui.GetForegroundWindow() != hwnd):
                    raise RuntimeError("Practice dispatch cancelled")
                ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
                time.sleep(0.05)
                ctypes.windll.user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)
                
                self.log.emit(f"단축키({hotkey_name}) 전송 완료. (Hotkey sent)")
            else:
                cmd = f'start "" "{self.ase_exe}" --script "{self.lua_path}"'
                subprocess.run(cmd, shell=True)
            self.finished.emit()
        except Exception as e:
            if self.practice_request and getattr(self, "_published_practice_request", False):
                clear_guide_paste_request(self.practice_request["nonce"])
            self.error.emit(str(e))

    def publish_practice_request(self):
        path = guide_paste_request_path()
        lock = QLockFile(path + ".lock")
        if not lock.tryLock(250):
            raise RuntimeError("Practice request is busy")
        try:
            if self.isInterruptionRequested() or not os.path.isfile(self.practice_request["target"] + ".ps2ase.json"):
                raise RuntimeError("Practice session ended")
            current = read_guide_paste_request(path)
            expires = current.get("expires")
            if current.get("nonce") != self.practice_request["nonce"] and isinstance(expires, (int, float)) \
                    and expires > time.time():
                raise RuntimeError("A different practice request is still active")
            request = dict(self.practice_request, expires=int(time.time()) + 12)
            temporary = path + "." + request["nonce"] + ".tmp"
            try:
                with open(temporary, "w", encoding="utf-8") as stream:
                    json.dump(request, stream)
                os.replace(temporary, path)
            finally:
                if os.path.isfile(temporary):
                    os.unlink(temporary)
            self._published_practice_request = True
        finally:
            lock.unlock()

    def practice_window(self):
        import win32gui
        import win32process
        matches = []
        items = _photoshop_query("@(Get-Process -Name aseprite -ErrorAction SilentlyContinue | "
                                 "Select-Object Id,Path) | ConvertTo-Json -Compress") or []
        items = [items] if isinstance(items, dict) else items
        expected = os.path.normcase(os.path.realpath(self.ase_exe))
        pids = {item["Id"] for item in items if item.get("Path")
                and os.path.normcase(os.path.realpath(item["Path"])) == expected}
        if len(pids) != 1:
            return 0
        def collect(hwnd, _):
            title = win32gui.GetWindowText(hwnd)
            if (win32gui.IsWindowVisible(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] in pids
                    and self.is_practice_window_title(title)):
                matches.append(hwnd)
            return True

        win32gui.EnumWindows(collect, None)
        return matches[0] if len(matches) == 1 else 0

    def is_practice_window_title(self, title):
        name = os.path.basename(self.practice_request["target"])
        return title.removeprefix("*").startswith(name + " - Aseprite")

# ==========================================
# Settings Dialog
# ==========================================
SETTINGS_SECTIONS = {
    "ko": ("Photoshop 연결", "Aseprite 설치 및 단축키", "기본 설정", "도움말", "취소"),
    "en": ("Photoshop connection", "Aseprite installation and shortcuts", "Preferences", "Help", "Cancel"),
    "ja": ("Photoshop 接続", "Aseprite のインストールとショートカット", "基本設定", "ヘルプ", "キャンセル"),
}


def aseprite_installation_status(orig_paste_lua, orig_copy_lua):
    """Inspect files and key bindings, not host Trust or runtime behavior."""
    import filecmp
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return False, False
    folder = os.path.join(appdata, "Aseprite")
    pairs = [(orig_paste_lua, "aseprite_paste.lua", "F4"),
             (orig_copy_lua, "aseprite_copy.lua", "F5")]
    try:
        scripts_current = all(filecmp.cmp(source, os.path.join(folder, "scripts", name), shallow=False)
                              for source, name, _ in pairs)
    except OSError:
        scripts_current = False
    try:
        root = ET.parse(os.path.join(folder, "user.aseprite-keys")).getroot()
        keys_registered = True
        for _, name, shortcut in pairs:
            expected = os.path.normcase(os.path.abspath(os.path.join(folder, "scripts", name)))
            matches = root.findall("./commands/key[@shortcut='" + shortcut + "']")
            keys_registered = keys_registered and len(matches) == 1 and matches[0].get("command") == "RunScript" and any(
                p.get("name") == "filename" and os.path.normcase(os.path.abspath(p.get("value", ""))) == expected
                for p in matches[0].findall("param"))
    except (OSError, ET.ParseError):
        keys_registered = False
    return scripts_current, keys_registered


def aseprite_setup_details(lang, files_current):
    folder = os.path.join(os.environ.get("APPDATA", ""), "Aseprite")
    scripts = os.path.join(folder, "scripts")
    present = all(os.path.isfile(os.path.join(scripts, name)) for name in ("aseprite_copy.lua", "aseprite_paste.lua"))
    try:
        root = ET.parse(os.path.join(folder, "user.aseprite-keys")).getroot()
        conflicts = aseprite_key_conflicts(root, scripts) if root.tag == "keyboard" else None
    except FileNotFoundError:
        conflicts = []
    except (OSError, ET.ParseError):
        conflicts = None
    file_key = "guide_files_ok" if files_current else "ase_files_old" if present else "ase_files_missing"
    return lang[file_key], conflicts


def confirm_aseprite_install(parent, lang, exe, paste_src, copy_src):
    from PySide6.QtWidgets import QMessageBox

    title = lang["guide_flow_install"]
    if aseprite_runtime(exe) != (True, "guide_ps_closed"):
        QMessageBox.warning(parent, title, lang["guide_flow_ase_stop"])
        return False
    _, conflicts = aseprite_setup_details(lang, False)
    if conflicts is None:
        QMessageBox.warning(parent, title, lang["ase_binds_review_unknown"])
        return False
    question = (lang["ase_replace_binds"].format(keys=", ".join(conflicts)) if conflicts
                else lang["ase_install_no_conflict"])
    question += "\n\n" + lang["ase_install_backup"].format(path=os.path.join(os.environ.get("APPDATA", ""), "Aseprite"))
    if QMessageBox.question(parent, title, question, QMessageBox.Yes | QMessageBox.No,
                            QMessageBox.No) != QMessageBox.Yes:
        return False
    if aseprite_runtime(exe) != (True, "guide_ps_closed") or aseprite_setup_details(lang, False)[1] != conflicts:
        return False
    ok, message = setup_aseprite_environment(paste_src, copy_src, replace_conflicts=bool(conflicts))
    if ok:
        QMessageBox.information(parent, title, lang["ase_install_ok"])
    else:
        QMessageBox.warning(parent, title, message)
    return ok


def select_aseprite_installation(parent, lang, saved):
    from PySide6.QtWidgets import QInputDialog

    paths = installed_aseprites(saved)
    if not paths:
        QMessageBox.information(parent, lang["rescan_paths"], lang["path_not_found"])
        return ""
    current = os.path.normcase(os.path.abspath(saved)) if saved else ""
    default = next((i for i, item in enumerate(paths) if os.path.normcase(item) == current), 0)
    chosen, ok = QInputDialog.getItem(parent, lang["rescan_paths"], lang["select_install"],
                                     paths, default, False)
    return chosen if ok and chosen in paths else ""


def shortcut_observations(parent, photoshop, aseprite):
    saved = getattr(parent, "guide_shortcut_results", None)
    targets = tuple(os.path.normcase(os.path.abspath(path)) if path else "" for path in (photoshop, aseprite))
    if not saved or targets[1] != saved[0][1]:
        return False, False
    return saved[1] and targets[0] == saved[0][0], saved[2]


def aseprite_runtime(path):
    if not path or not os.path.isfile(path) or os.path.basename(path).casefold() != "aseprite.exe":
        return False, "guide_ps_runtime_unknown"
    try:
        items = _photoshop_query(
            "@(Get-Process -Name aseprite -ErrorAction SilentlyContinue | "
            "Select-Object Path) | ConvertTo-Json -Compress") or []
        items = [items] if isinstance(items, dict) else items
        expected = os.path.normcase(os.path.abspath(path))
        if any(isinstance(item, dict) and item.get("Path")
               and os.path.normcase(item["Path"]) == expected for item in items):
            return True, "guide_ps_running"
        return True, "guide_ps_runtime_unknown" if items else "guide_ps_closed"
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        return True, "guide_ps_runtime_unknown"


def setup_probe_name(payload):
    summary = payload.get("summary")
    name = summary.get("document_name") if isinstance(summary, dict) else None
    if payload.get("signature") == "ase_ps_bridge_payload" and payload.get("source_app") == "aseprite" and isinstance(name, str):
        name = name.replace("\\", "/").rsplit("/", 1)[-1]
        if re.fullmatch(r"ps2ase-setup-[a-f0-9]{32}\.png", name):
            return name
    return None


class SettingsDialog(QDialog):
    def __init__(self, current_settings, lang_dict, parent=None, photoshop_only=False):
        super().__init__(parent)
        self.lang = lang_dict
        self.setWindowTitle(self.lang["set_title"].removeprefix("⚙️ "))
        self.setStyleSheet(WORKSPACE_STYLE)
        self.setMinimumSize(390, 280)
        available = self.screen().availableGeometry()
        self.resize(min(520, available.width() - 24), min(615 if not photoshop_only else 280, available.height() - 64))
        self.current_settings = current_settings
        self.photoshop_only = photoshop_only
        self.open_guide_requested = False
        language = next((key for key, labels in LANG.items() if labels is self.lang), "en")
        photoshop_title, aseprite_title, preferences_title, help_title, cancel = SETTINGS_SECTIONS[language]
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 9, 8, 9)
        content = QWidget()
        content.setObjectName("guidePage")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(1, 1, 1, 1)
        scroll = QScrollArea()
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        def section(title):
            panel = workspace_section(content_layout)
            heading = QLabel(title)
            heading.setWordWrap(True)
            heading.setProperty("uiHeading", True)
            panel.addWidget(heading)
            return panel

        def form(panel):
            fields = QFormLayout()
            fields.setRowWrapPolicy(QFormLayout.WrapLongRows)
            fields.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            panel.addLayout(fields)
            return fields

        form_layout = form(section(photoshop_title))
        
        # Photoshop 경로
        self.ps_path_input = QLineEdit(self.current_settings.get("photoshop_exe", ""))
        ps_btn = QPushButton(self.lang["set_find"])
        ps_btn.clicked.connect(lambda: self.browse_exe(self.ps_path_input))
        ps_layout = QHBoxLayout()
        ps_layout.addWidget(self.ps_path_input)
        ps_layout.addWidget(ps_btn)
        form_layout.addRow(self.lang["set_ps_path"], ps_layout)

        self.ps_versions = QComboBox()
        self.ps_versions.setMinimumContentsLength(18)
        self.ps_versions.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.rescan_photoshop()
        self.ps_path_input.textChanged.connect(self.sync_photoshop_version_selection)
        self.sync_photoshop_version_selection()
        self.ps_versions.activated.connect(self.select_photoshop_version)
        form_layout.addRow(self.lang["ps_versions"], self.ps_versions)
        ps_rescan = QPushButton(self.lang["rescan_paths"])
        ps_rescan.clicked.connect(lambda: self.rescan_photoshop(notify=True))
        form_layout.addRow(ps_rescan)
        self.button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.button_box.button(QDialogButtonBox.Ok).setText(self.lang["guide_close"])
        self.button_box.button(QDialogButtonBox.Ok).setProperty("uiRole", "primary")
        self.button_box.button(QDialogButtonBox.Cancel).setText(cancel)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        layout.addWidget(self.button_box)
        if photoshop_only:
            self.setWindowTitle(self.lang["guide_steps"][0].removeprefix("1. "))
            content_layout.addStretch()
            return
        ps_warning_btn = QPushButton(self.lang["warning_edit"])
        ps_warning_btn.clicked.connect(self.configure_photoshop_warning)
        form_layout.addRow(ps_warning_btn)
        
        # Aseprite 경로
        self.ase_path_input = QLineEdit(self.current_settings.get("aseprite_exe", ""))
        ase_btn = QPushButton(self.lang["set_find"])
        ase_btn.clicked.connect(lambda: self.browse_exe(self.ase_path_input))
        ase_layout = QHBoxLayout()
        ase_layout.addWidget(self.ase_path_input)
        ase_layout.addWidget(ase_btn)
        aseprite_panel = section(aseprite_title)
        form(aseprite_panel).addRow(self.lang["set_ase_path"], ase_layout)
        ase_rescan = QPushButton(self.lang["rescan_paths"])
        ase_rescan.clicked.connect(self.rescan_aseprite)
        ase_refresh = QPushButton(self.lang["guide_flow_refresh"])
        ase_refresh.clicked.connect(self.refresh_aseprite_status)
        ase_actions = QHBoxLayout()
        ase_actions.addWidget(ase_rescan)
        ase_actions.addWidget(ase_refresh)
        aseprite_panel.addLayout(ase_actions)
        self.hotkey_status = QLabel()
        self.hotkey_status.setTextFormat(Qt.PlainText)
        self.hotkey_status.setWordWrap(True)
        self.hotkey_status.setProperty("uiMuted", True)
        aseprite_panel.addWidget(self.hotkey_status)
        self.btn_reconfigure = QPushButton(self.lang["guide_flow_install"])
        self.btn_reconfigure.clicked.connect(self.force_reconfigure)
        aseprite_panel.addWidget(self.btn_reconfigure)
        self.ase_path_input.editingFinished.connect(self.refresh_aseprite_status)
        self.refresh_aseprite_status()

        form_layout = form(section(preferences_title))
        

        # 언어 설정 (Language)
        self.lang_combo = QButtonGroup(self)
        lang_hlayout = QHBoxLayout()
        self.rb_ko = SegmentButton("한국어")
        self.rb_en = SegmentButton("English")
        self.rb_ja = SegmentButton("日本語")
        self.lang_combo.addButton(self.rb_ko, 1)
        self.lang_combo.addButton(self.rb_en, 2)
        self.lang_combo.addButton(self.rb_ja, 3)
        
        current_lang = self.current_settings.get("language", "ko")
        if current_lang == "en":
            self.rb_en.setChecked(True)
        elif current_lang == "ja":
            self.rb_ja.setChecked(True)
        else:
            self.rb_ko.setChecked(True)
            
        for button in (self.rb_ko, self.rb_en, self.rb_ja):
            lang_hlayout.addWidget(button, 1)
        form_layout.addRow(self.lang["set_lang"], lang_hlayout)

        self.btn_setup_guide = QPushButton(self.lang["guide_reopen"])
        self.btn_setup_guide.clicked.connect(self.show_initial_setup)
        section(help_title).addWidget(self.btn_setup_guide)
        content_layout.addStretch()

    def refresh_aseprite_status(self):
        files, keys = aseprite_installation_status(
            get_resource_path(os.path.join("scripts", "aseprite_paste.lua")),
            get_resource_path(os.path.join("scripts", "aseprite_copy.lua")))
        settings = self.current_settings
        file_detail, conflicts = aseprite_setup_details(self.lang, files)
        key_detail = (self.lang["ase_binds_review_unknown"] if conflicts is None else
                      self.lang["ase_binds_conflict"].format(keys=", ".join(conflicts)) if conflicts else
                      self.lang["guide_keys_ok" if keys else "guide_keys_pending"])
        f4, f5 = shortcut_observations(self.parent(), self.ps_path_input.text(), self.ase_path_input.text())
        trust = self.lang["trust_history" if settings.get("aseprite_trust_confirmed") is True else "guide_trust_no"]
        received = getattr(self.parent(), "guide_shortcut_results", ()) or ()
        f4_key = "f4_observed" if len(received) > 3 and received[3] else "guide_flow_user_confirmed"
        observed = [line for verified, line in ((f5, "F5 · " + self.lang["guide_flow_observed"]),
                                                (f4, "F4 · " + self.lang[f4_key])) if verified]
        valid, runtime = aseprite_runtime(self.ase_path_input.text())
        self.hotkey_status.setText("\n".join([self.lang[runtime] if valid else self.lang["guide_flow_ase_missing"],
                                              file_detail, key_detail, trust] +
                                             (observed or [self.lang["guide_keys_untested"]])))
        self.btn_reconfigure.setText(self.lang["set_force_reinstall" if files and keys and not conflicts else "guide_flow_install"])
        self.btn_reconfigure.setProperty("uiRole", "quiet")

    def browse_exe(self, line_edit):
        photoshop = line_edit is self.ps_path_input
        candidates = ([self.ps_versions.itemData(i) for i in range(1, self.ps_versions.count())]
                      if photoshop else installed_aseprites(line_edit.text()) if not os.path.isfile(line_edit.text()) else ())
        exe = "Photoshop.exe" if photoshop else "aseprite.exe"
        path, _ = QFileDialog.getOpenFileName(self, self.lang["set_find"],
                                              exe_picker_start(line_edit.text(), candidates), f"{exe} ({exe})")
        if path and os.path.basename(path).casefold() == exe.casefold():
            line_edit.setText(path)
            if not photoshop:
                self.refresh_aseprite_status()

    def rescan_photoshop(self, *, notify=False):
        self.ps_versions.clear()
        self.ps_versions.addItem(self.lang["ps_versions"], "")
        try:
            running = running_photoshops()
            infos = {os.path.normcase(info["path"]): info for info in installed_photoshops(self.ps_path_input.text())}
            for item in running:
                if os.path.normcase(item["Path"]) not in infos:
                    try:
                        info = photoshop_exe_info(item["Path"])
                        infos[os.path.normcase(info["path"])] = info
                    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
                        continue
            for info in infos.values():
                pids = [str(p["Id"]) for p in running if os.path.normcase(p["Path"]) == os.path.normcase(info["path"])]
                label = f"{info['product']} ({info['version']})"
                if pids:
                    label += " [PID " + ", ".join(pids) + "]"
                self.ps_versions.addItem(label, info["path"])
                self.ps_versions.setItemData(self.ps_versions.count() - 1, info["path"], Qt.ToolTipRole)
        except Exception as e:
            self.ps_versions.setToolTip(str(e))
        self.sync_photoshop_version_selection()
        if notify:
            if self.ps_versions.count() == 1:
                QMessageBox.information(self, self.lang["rescan_paths"], self.lang["path_not_found"])
            else:
                self.ps_versions.showPopup()

    def rescan_aseprite(self):
        path = select_aseprite_installation(self, self.lang, self.ase_path_input.text())
        if path:
            self.ase_path_input.setText(path)
            self.refresh_aseprite_status()

    def sync_photoshop_version_selection(self):
        path = self.ps_path_input.text()
        matches = []
        if path and os.path.isfile(path):
            expected = os.path.normcase(os.path.abspath(path))
            for index in range(1, self.ps_versions.count()):
                candidate = self.ps_versions.itemData(index)
                if candidate and os.path.normcase(os.path.abspath(candidate)) == expected:
                    matches.append(index)
        self.ps_versions.setCurrentIndex(matches[0] if len(matches) == 1 else 0)

    def select_photoshop_version(self, index):
        path = self.ps_versions.itemData(index)
        if path:
            self.ps_path_input.setText(path)
        self.sync_photoshop_version_selection()

    def configure_photoshop_warning(self):
        changed = configure_photoshop_warning(self, self.lang, self.current_settings, self.ps_path_input.text)
        if changed and hasattr(self.parent(), "guide_warning_changes"):
            self.parent().guide_warning_changes.add(changed)

    def force_reconfigure(self):
        ase_paste_lua_orig = get_resource_path(os.path.join("scripts", "aseprite_paste.lua"))
        ase_copy_lua_orig = get_resource_path(os.path.join("scripts", "aseprite_copy.lua"))
        confirm_aseprite_install(self, self.lang, self.ase_path_input.text(), ase_paste_lua_orig, ase_copy_lua_orig)
        self.refresh_aseprite_status()

    def show_aseprite_setup(self):
        parent_app = self.parent()
        if parent_app and hasattr(parent_app, "show_aseprite_setup"):
            parent_app.show_aseprite_setup()

    def show_initial_setup(self):
        self.open_guide_requested = True
        self.reject()

    def get_settings(self):
        settings = dict(self.current_settings)
        if self.photoshop_only:
            settings["photoshop_exe"] = self.ps_path_input.text()
            return settings
        lang = "ko"
        if self.rb_en.isChecked():
            lang = "en"
        elif self.rb_ja.isChecked():
            lang = "ja"
            
        settings.update({
            "photoshop_exe": self.ps_path_input.text(),
            "aseprite_exe": self.ase_path_input.text(),
            "language": lang,
            "aseprite_trust_confirmed": self.current_settings.get("aseprite_trust_confirmed", False)
        })
        return settings

# ==========================================
# Tutorial Dialog
# ==========================================
from PySide6.QtWidgets import QCheckBox


class ScriptMenuImage(QWidget):
    def __init__(self, path, description):
        super().__init__()
        self.image = QPixmap(path)
        self.setAccessibleName(description)
        policy = QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def heightForWidth(self, width):
        return round(min(510, width) * self.image.height() / max(1, self.image.width()))

    def sizeHint(self):
        return QSize(390, self.heightForWidth(390))

    def paintEvent(self, event):
        from PySide6.QtGui import QPainter
        from PySide6.QtCore import QRect

        width = min(510, self.width())
        height = self.heightForWidth(width)
        if self.image.isNull() or not width or not height:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(QRect((self.width() - width) // 2, 0, width, height), self.image)

class DialogInputTrace(QObject):
    """Observe input without consuming events or moving focus; log through the async sink."""
    def __init__(self, dialog, app):
        super().__init__(dialog)
        self.dialog = dialog
        self.app = app
        self.shown_ns = None
        self.native_window = None
        self.paint_seen = False
        self.expose_seen = False
        self.buttons = set()
        self.heartbeat = QTimer(self)
        self.heartbeat.setInterval(50)
        self.heartbeat.timeout.connect(self.tick)
        self.last_tick_ns = None
        self.native_clock = None
        if sys.platform == "win32":
            import ctypes
            self.native_clock = ctypes.WinDLL("kernel32").GetTickCount64
            self.native_clock.restype = ctypes.c_ulonglong
        dialog.installEventFilter(self)
        dialog.finished.connect(lambda result: self.mark("FINISHED", result=result))
        self.watch_buttons()

    def watch_buttons(self):
        for button in self.dialog.findChildren(QPushButton):
            if button not in self.buttons:
                self.buttons.add(button)
                button.installEventFilter(self)
                button.clicked.connect(lambda checked=False, b=button: self.mark("CLICKED", button=b.text()))

    def mark(self, phase, **details):
        try:
            now = time.perf_counter_ns()
            self.app.trace_job("-", "STARTUP_DIALOG_INPUT", dialog_type=type(self.dialog).__name__,
                               phase=phase, monotonic_ms=now // 1_000_000,
                               since_show_ms=round((now - self.shown_ns) / 1_000_000, 3) if self.shown_ns else None,
                               active=self.dialog.isActiveWindow(), enabled=self.dialog.isEnabled(),
                               active_modal=QApplication.activeModalWidget() is self.dialog,
                               modality=str(self.dialog.windowModality()), **details)
        except Exception:
            pass

    def tick(self):
        now = time.perf_counter_ns()
        gap = (now - self.last_tick_ns) / 1_000_000
        self.last_tick_ns = now
        if gap > 150:
            self.mark("GUI_STALL", gap_ms=round(gap, 3))

    def eventFilter(self, watched, event):
        kind = event.type()
        if watched is self.dialog:
            if kind == QEvent.Show:
                self.shown_ns = self.last_tick_ns = time.perf_counter_ns()
                self.paint_seen = self.expose_seen = False
                self.native_window = self.dialog.windowHandle()
                if self.native_window:
                    self.native_window.installEventFilter(self)
                self.watch_buttons()
                self.heartbeat.start()
                self.mark("SHOWN", flags=int(self.dialog.windowFlags()))
            elif kind == QEvent.Paint and not self.paint_seen:
                self.paint_seen = True
                self.mark("FIRST_PAINT")
            elif kind == QEvent.Hide:
                self.heartbeat.stop()
                self.mark("HIDDEN")
            elif kind in (QEvent.WindowActivate, QEvent.WindowDeactivate):
                self.mark("ACTIVATE" if kind == QEvent.WindowActivate else "DEACTIVATE")
        elif watched is self.native_window and kind == QEvent.Expose:
            if watched.isExposed() and not self.expose_seen:
                self.expose_seen = True
                self.mark("FIRST_EXPOSED")
        elif watched in self.buttons and kind in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease):
            native_now = self.native_clock() if self.native_clock else None
            native_age = ((native_now - event.timestamp()) & 0xffffffff) if native_now is not None else None
            self.mark("PRESS" if kind == QEvent.MouseButtonPress else "RELEASE", button=watched.text(),
                      spontaneous=event.spontaneous(), native_timestamp_ms=event.timestamp(),
                      native_now_ms=native_now, native_event_age_ms=native_age)
        return False


def instruction_strip(items):
    panel = QWidget()
    panel.setProperty("uiSurface", True)
    panel.setAttribute(Qt.WA_StyledBackground)
    row = QHBoxLayout(panel)
    row.setContentsMargins(8, 6, 8, 6)
    for index, item in enumerate(items):
        if index:
            row.addWidget(QLabel("→"))
        label = QLabel(item)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignCenter)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(label, 1)
    return panel


class AsepriteSetupDialog(QDialog):
    """Manual menu help, not a separate exercise or a permission grant."""

    def __init__(self, lang_dict, parent=None, app=None):
        super().__init__(parent)
        self.setWindowTitle(lang_dict["ase_trust_action"])
        self.setMinimumSize(320, 280)
        self.setStyleSheet(WORKSPACE_STYLE)
        layout = QVBoxLayout(self)
        content = QWidget()
        rows = QVBoxLayout(content)
        for title, message in ((lang_dict["ase_manual_run"], lang_dict["practice_menu_help"]),
                               (lang_dict["ase_approval_title"], lang_dict["practice_trust_note"] + "\n"
                                + lang_dict["practice_prompt_behind"])):
            heading = QLabel(title)
            heading.setProperty("uiHeading", True)
            rows.addWidget(heading)
            line = QLabel(message)
            line.setWordWrap(True)
            rows.addWidget(line)
            if title == lang_dict["ase_manual_run"]:
                menu = ScriptMenuImage(get_resource_path("assets/practice/aseprite-scripts-menu.png"),
                                       lang_dict["practice_menu_capture"])
                rows.addWidget(menu)
            else:
                caption = QLabel(lang_dict["practice_access_capture"])
                caption.setWordWrap(True)
                caption.setProperty("uiMuted", True)
                rows.addWidget(caption)
                rows.addWidget(ScriptMenuImage(get_resource_path("assets/practice/aseprite-access-prompt.png"),
                                                lang_dict["practice_access_capture"]))
        rows.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        layout.addWidget(scroll)
        self.btn_later = QPushButton(lang_dict["guide_close"])
        self.btn_later.clicked.connect(self.reject)
        layout.addWidget(self.btn_later)
        self.resize(435, min(535, self.screen().availableGeometry().height() - 40))


class GuidePhotoshopCard:
    def __init__(self, layout, lang, add_text, *, connection=False, warnings=False):
        self.lang = lang
        if connection:
            heading = add_text(layout, lang["guide_ps_title"])
            heading.setProperty("uiHeading", True)
        panel = workspace_section(layout)
        header = QGridLayout()
        header.setHorizontalSpacing(8)
        header.setVerticalSpacing(2)
        header.setColumnStretch(1, 1)
        self.icon = QLabel()
        self.icon.setFixedSize(32, 32)
        header.addWidget(self.icon, 0, 0, 2, 1, Qt.AlignTop)
        identity = QVBoxLayout()
        self.product = add_text(identity, "")
        self.product.setObjectName("guideProduct")
        header.addLayout(identity, 0, 1, 1, 2)
        version = QVBoxLayout()
        self.version = add_text(version, "")
        self.version.setProperty("uiMuted", True)
        header.addLayout(version, 1, 1)
        state = QHBoxLayout()
        state.setSpacing(5)
        self.dot = QWidget()
        self.dot.setFixedSize(7, 7)
        self.runtime = QLabel()
        state.addWidget(self.dot, alignment=Qt.AlignVCenter)
        state.addWidget(self.runtime)
        header.addLayout(state, 1, 2, Qt.AlignRight | Qt.AlignVCenter)
        panel.addLayout(header)

        rule = QLabel()
        rule.setObjectName("guideSeparator")
        rule.setFixedHeight(1)
        panel.addWidget(rule)
        path_label = add_text(panel, lang["guide_ps_path"])
        path_label.setProperty("uiHeading", True)
        self.path = add_text(panel, "")
        self.path.setProperty("uiMuted", True)
        path_label.setVisible(connection)
        self.path.setVisible(connection)
        self.other = add_text(panel, lang["guide_ps_other"])
        self.other.setObjectName("warningHeading")
        if connection:
            note = add_text(panel, lang["guide_ps_intro"])
            note.setProperty("uiMuted", True)
        self.warning = None
        if warnings:
            self.warning = add_text(panel, "")
            self.warning.setProperty("uiHeading", True)
            self.warning_live = add_text(panel, "")
            self.warning_live.setProperty("uiMuted", True)

    def set_status(self, info, path, runtime, other_running, warning, icon):
        self.icon.setPixmap(icon)
        self.product.setText(info["product"] if info else self.lang["guide_ps_missing"])
        full = str(info.get("version") or "") if info else ""
        short = re.match(r"\s*(\d+(?:\.\d+)?)", full)
        self.version.setText(self.lang["guide_ps_version"].format(version=short[1] if short else full) if full else "")
        self.version.setVisible(bool(full))
        tooltip = self.lang["guide_ps_build"].format(version=full) if full else ""
        self.version.setToolTip(tooltip)
        self.version.setAccessibleDescription(tooltip)
        self.path.setText(path or self.lang["guide_ps_no_path"])
        self.path.setToolTip(path)
        self.runtime.setText(self.lang[runtime])
        color = "#8ed4b4" if runtime == "guide_ps_running" else "#b7b9cb"
        self.dot.setStyleSheet(f"background: {color}; border-radius: 3px;")
        self.runtime.setStyleSheet(f"color: {color};")
        self.other.setVisible(other_running)
        if self.warning is not None:
            self.warning.setText(warning)


class FirstRunIntroduction(QDialog):
    def __init__(self, app):
        super().__init__(app)
        lang = app.t
        self.setWindowTitle(PRODUCT_NAME)
        self.setWindowModality(Qt.WindowModal)
        self.setStyleSheet(WORKSPACE_STYLE)
        outer = QVBoxLayout(self)
        content = QWidget()
        rows = QVBoxLayout(content)
        add_text = InitialSetupDialog.add_text
        add_text(rows, PRODUCT_NAME).setObjectName("guideProduct")
        add_text(rows, lang["welcome_intro"])
        sprite = QPixmap(get_resource_path("assets/practice/character.png"))
        parts = QPixmap(get_resource_path("assets/practice/photoshop-parts.png"))
        add_text(rows, lang["intro_forward"]).setProperty("uiHeading", True)
        rows.addWidget(PracticeDiagram("introduction", parts, (lang["intro_normal"], lang["intro_frames"])))
        add_text(rows, lang["intro_reverse"]).setProperty("uiHeading", True)
        rows.addWidget(PracticeDiagram("introduce_reverse", sprite, ("Aseprite", "Photoshop")))
        add_text(rows, lang["intro_edit_alignment"])
        rows.addWidget(PracticeDiagram("edit", sprite, (lang["intro_original"], lang["btn_flip_h"], "90°")))
        info = None
        try:
            info = photoshop_exe_info(app.settings.get("photoshop_exe", ""))
        except Exception:
            pass
        add_text(rows, lang["intro_photoshop_ready"].format(name=info["product"]) if info and info.get("product")
                 else lang["guide_ps_missing"])
        ase_exe = app.settings.get("aseprite_exe", "")
        if os.path.isfile(ase_exe) and os.path.basename(ase_exe).casefold() == "aseprite.exe":
            current, keys = aseprite_installation_status(app.ase_paste_lua_orig, app.ase_copy_lua_orig)
            add_text(rows, lang["intro_scripts_ready"] if current else lang["update_scripts"])
            add_text(rows, lang["intro_keys_registered" if keys else "intro_keys_missing"])
        else:
            add_text(rows, lang["guide_flow_ase_missing"])
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        buttons = QHBoxLayout()
        InitialSetupDialog.add_action(buttons, lang["intro_work"], self.reject)
        InitialSetupDialog.add_action(buttons, lang["intro_setup"], self.accept).setProperty("uiRole", "primary")
        outer.addLayout(buttons)
        area = self.screen().availableGeometry()
        self.resize(min(500, area.width() - 16), min(662, area.height() - 40))


class GuideScratchDirectory:
    def __init__(self):
        self.name = tempfile.mkdtemp(prefix="ps2ase-guide-", dir=os.path.realpath(tempfile.gettempdir()))
        self.revocations = set()

    def revoke(self, document):
        folder = os.path.dirname(document)
        marker = self.name + "." + os.path.basename(folder) + ".closed"
        self.revocations.add(marker)
        with open(marker, "w", encoding="ascii"):
            pass

    def cleanup(self):
        try:
            shutil.rmtree(self.name)
        except FileNotFoundError:
            if os.path.exists(self.name):
                raise
        for marker in self.revocations:
            try:
                os.unlink(marker)
            except FileNotFoundError:
                pass


class InitialSetupDialog(QDialog):
    CONNECTION, WARNING, ASEPRITE, REVIEW = range(4)
    """Guide completion, auto-display, and external security confirmations stay independent."""

    probe_runtime_checked = Signal(object, object)
    install_runtime_checked = Signal(str, object)
    def __init__(self, lang_dict, app, parent=None):
        super().__init__(parent or app)
        self.lang = lang_dict
        self.app = app
        self.open_tutorial_requested = False
        self.setWindowTitle(self.flow("name"))
        self.setStyleSheet(WORKSPACE_STYLE)
        self.setMinimumSize(320, 280)
        self._guide_icons = {}
        self._confirmed_icon = tool_icon("check", ink="#8ed4b4")
        self._probe_dir = None
        self._done_started = False
        self._probe_name = None
        self._probe_path = None
        self._practice_f5_issue = False
        self._probe_open_requested = False
        self._probe_open_failed = False
        self._probe_runtime_request = None
        self._practice_source = self._practice_target = self._practice_job = None
        self._practice_open_job = None
        self._practice_opened = False
        self._practice_count = 1
        self._practice_help = False
        self._practice_status = ""
        self.f4_received = False
        self.f4_button_received = False
        self._practice_button_unacknowledged = False
        self._trust_dialog = None
        self.f5_seen = False
        self.f4_seen = False
        self._probe_targets = self.shortcut_targets()
        previous = getattr(self.app, "guide_shortcut_results", None)
        if previous and previous[0][1] == self._probe_targets[1]:
            self.f4_seen = previous[1] and previous[0][0] == self._probe_targets[0]
            self.f5_seen = previous[2]
            self.f4_received = self.f4_seen and len(previous) > 3 and previous[3]
            self.f4_button_received = previous[0][0] == self._probe_targets[0] and len(previous) > 4 and previous[4]
        self.practice_timer = QTimer(self)
        self.practice_timer.setInterval(400)
        self.practice_timer.timeout.connect(self.poll_practice)
        self.probe_runtime_checked.connect(self.apply_probe_runtime, Qt.QueuedConnection)
        self._install_runtime_pending = None
        self.install_runtime_timer = QTimer(self)
        self.install_runtime_timer.setInterval(1800)
        self.install_runtime_timer.timeout.connect(self.request_install_runtime)
        self.install_runtime_checked.connect(self.apply_install_runtime, Qt.QueuedConnection)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(6)
        self.step_title = self.add_text(layout, "")
        self.step_title.setStyleSheet("font-weight: bold; font-size: 15px;")
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)

        character = QPixmap(get_resource_path("assets/practice/character.png"))
        self._practice_sprite = character
        self._practice_composite = QPixmap(get_resource_path("assets/practice/photoshop-paste-preview.png"))
        for step in range(self.REVIEW + 1):
            page = QWidget()
            page.setObjectName("guidePage")
            content = QVBoxLayout(page)
            content.setContentsMargins(4, 2, 4, 4)
            content.setSpacing(6)
            if step == self.CONNECTION:
                self.add_text(content, self.lang["connection_welcome"])
                self.ps_status = GuidePhotoshopCard(content, self.lang, self.add_text, connection=True)
                self.ps_continue_note = self.add_text(content, self.lang["connection_without_ps"])
                self.ps_edit = self.add_action(content, self.lang["guide_ps_edit"], self.edit_photoshop)
                self.add_text(content, self.flow("switch")).setProperty("uiMuted", True)
            elif step == self.WARNING:
                self.warning_status = GuidePhotoshopCard(content, self.lang, self.add_text, warnings=True)
                self.warning_live = self.warning_status.warning_live
                controls = QHBoxLayout()
                self.warning_modes = QButtonGroup(self)
                self.warning_buttons = []
                for key, enabled in (("warning_on_short", True), ("warning_off_short", False)):
                    button = SegmentButton(self.lang[key])
                    button.clicked.connect(lambda checked=False, desired=enabled: self.edit_warning(desired))
                    self.warning_modes.addButton(button)
                    self.warning_buttons.append(button)
                    controls.addWidget(button, 1)
                content.addLayout(controls)
                choices = QVBoxLayout()
                choices.setSpacing(1)
                for choice in ("keep", "off"):
                    heading = self.add_text(choices, self.lang[f"guide_warning_{choice}_title"])
                    heading.setProperty("uiHeading", True)
                    self.add_text(choices, self.lang[f"guide_warning_{choice}_tradeoff"])
                content.addLayout(choices)
                note = QWidget()
                note.setObjectName("warningNote")
                note.setAttribute(Qt.WA_StyledBackground)
                note_layout = QVBoxLayout(note)
                note_layout.setContentsMargins(8, 5, 8, 5)
                note_layout.setSpacing(2)
                self.add_text(note_layout, self.lang["guide_warning_caution"]).setObjectName("warningHeading")
                self.add_text(note_layout, self.lang["guide_warning_optional"])
                content.addWidget(note)
                self.warning_hint = self.add_text(content, "")
                self.add_action(content, self.flow("refresh"), self.refresh_status)
            elif step == self.ASEPRITE:
                identity = workspace_section(content)
                self.ase_identity = identity.parentWidget()
                ase_header = QHBoxLayout()
                self.ase_icon = QLabel()
                self.ase_icon.setFixedSize(32, 32)
                ase_header.addWidget(self.ase_icon, alignment=Qt.AlignTop)
                ase_title = QVBoxLayout()
                self.add_text(ase_title, "Aseprite").setObjectName("guideProduct")
                self.ase_path = self.add_text(ase_title, "")
                ase_header.addLayout(ase_title, 1)
                identity.addLayout(ase_header)
                self.ase_path_detail = self.add_text(identity, "")
                self.ase_path_detail.setProperty("uiMuted", True)
                path_actions = QHBoxLayout()
                self.ase_browse = self.add_action(path_actions, self.flow("choose_ase"), self.choose_aseprite)
                self.ase_refresh = QPushButton()
                self.ase_refresh.setAutoDefault(False)
                self.ase_refresh.setIcon(tool_icon("btn_rotate"))
                self.ase_refresh.setFixedWidth(32)
                self.ase_refresh.setToolTip(self.flow("refresh"))
                self.ase_refresh.setAccessibleName(self.flow("refresh"))
                self.ase_refresh.clicked.connect(self.request_install_runtime)
                path_actions.addWidget(self.ase_refresh)
                identity.addLayout(path_actions)
                self.add_action(identity, self.lang["rescan_paths"], self.rescan_aseprite)
                self.ase_status = []
                self.ase_status_icons = []
                for title in (self.flow("scripts_title"), self.flow("keys_title"), self.lang["ase_execution"]):
                    row = QHBoxLayout()
                    icon, name = self.add_status_name(row, title)
                    status = self.add_text(None, "")
                    status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    row.addWidget(status, 2)
                    identity.addLayout(row)
                    self.ase_status.append(status)
                    self.ase_status_icons.append(icon)
                self.ase_install = self.add_action(identity, self.flow("install"), self.install_aseprite)
                self.ase_hint = self.add_text(identity, "")
                self.ase_hint.setProperty("uiMuted", True)
                self.ase_check_close = self.add_action(identity, self.lang["ase_check_closed"], self.request_install_runtime)
                self.ase_approval_intro = self.add_text(identity, self.lang["ase_approval_preview"])
                test = workspace_section(content)
                test.parentWidget().setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
                self.add_text(test, self.flow("test_heading")).setProperty("uiHeading", True)
                self.add_text(test, self.flow("test_safe")).setProperty("uiMuted", True)
                self.key_status = []
                results = QVBoxLayout()
                for key, function in (("F5", "copy_function"), ("F4", "paste_function")):
                    row = QHBoxLayout()
                    cap = QLabel(key)
                    cap.setObjectName("guideKeycap")
                    cap.setAlignment(Qt.AlignCenter)
                    cap.setFixedSize(32, 24)
                    row.addWidget(cap)
                    row.addWidget(self.add_text(None, self.flow(function)), 2)
                    label = self.add_text(None, "")
                    label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    row.addWidget(label, 2)
                    results.addLayout(row)
                    self.key_status.append(label)
                self.ase_test = self.add_action(test, self.flow("test"), self.start_probe)
                self.ase_test.setProperty("uiRole", "primary")
                probe = test
                self.probe_open = self.add_action(probe, self.flow("open_test"), self.open_probe_document)
                self.probe_folder = self.add_action(probe, self.lang["f5_open_location"], self.open_probe_folder)
                self.probe_open.setProperty("uiRole", "primary")
                self.probe_folder.setProperty("uiRole", "primary")
                self.probe_intro = self.add_text(probe, "")
                self.practice_open_ase = self.add_action(probe, self.lang["f4_open_ase"], self.open_paste_target)
                self.practice_paste_button = self.add_action(probe, self.lang["f4_paste_button"], self.paste_practice)
                self.practice_status = self.add_text(probe, "")
                self.probe_f5_diagram = PracticeDiagram("timeline", character)
                probe.addWidget(self.probe_f5_diagram)
                self.probe_f4_diagram = PracticeDiagram("paste", character, self.lang["visual_paste"])
                probe.addWidget(self.probe_f4_diagram)
                self.probe_press = self.add_text(probe, self.lang["f5_press"])
                self.probe_trust_note = self.add_text(probe, self.lang["practice_trust_note"] + "\n"
                                                      + self.lang["practice_prompt_behind"])
                self.probe_open_note = self.add_text(probe, "")
                self.probe_trust = self.add_action(probe, self.lang["ase_trust_action"], self.edit_aseprite)
                self.probe_retry_file = self.add_action(probe, self.lang["f5_new_file"], self.restart_probe)
                probe.addLayout(results)
                self.probe_next = self.add_action(probe, self.lang["f4_next"], self.start_paste_practice)
                self.practice_open_ps = self.add_action(probe, self.lang["f4_open_ps"],
                                                        self.open_photoshop_practice)
                parts = QPixmap(get_resource_path("assets/practice/photoshop-parts.png"))
                self.practice_layers_diagram = PracticeDiagram("psd_selection", parts, ("01–04",))
                probe.addWidget(self.practice_layers_diagram)
                self.practice_copy = self.add_action(probe, self.lang["f4_copy_practice"], self.copy_practice)
                self.practice_help = self.add_action(probe, self.lang["practice_help"], self.toggle_practice_help)
                self.f4_record = self.add_action(probe, self.lang["f4_eye"], self.record_f4)
                self.probe_cancel = self.add_action(probe, self.flow("probe_cancel"), self.finish_probe)
                self.probe_finish = self.add_action(probe, self.flow("finish_test"), self.finish_probe)
                for action in (self.probe_next, self.practice_copy):
                    action.setProperty("uiRole", "primary")
            else:
                self.add_text(content, self.lang["guide_summary_intro"])
                panel = workspace_section(content)
                checklist = QGridLayout()
                checklist.setColumnStretch(1, 1)
                checklist.setVerticalSpacing(6)
                self.review_lines = []
                self.review_actions = []
                self.review_icons = []
                review_steps = (self.CONNECTION, self.CONNECTION, self.WARNING, *([self.ASEPRITE] * 5))
                titles = self.flow("review_titles")
                titles = (*titles[:5], self.lang["ase_execution"], *titles[6:])
                metrics = self.fontMetrics()
                checklist.setColumnMinimumWidth(0, min(126, max(metrics.horizontalAdvance(title) + 22 for title in titles)))
                for row, title in enumerate(titles):
                    name = QHBoxLayout()
                    name.setSpacing(4)
                    icon, _ = self.add_status_name(name, title)
                    label = self.add_text(None, "")
                    jump = QPushButton(self.flow("review_open"))
                    jump.setAccessibleName(f"{title} · {self.flow('review_open')}")
                    jump.setAutoDefault(False)
                    jump.clicked.connect(lambda checked=False, index=review_steps[row]: self.set_step(index))
                    checklist.addLayout(name, row, 0)
                    checklist.addWidget(label, row, 1)
                    checklist.addWidget(jump, row, 2, Qt.AlignTop)
                    self.review_lines.append(label)
                    self.review_actions.append(jump)
                    self.review_icons.append(icon)
                panel.addLayout(checklist)
                self.add_text(content, self.flow("connection_help")).setProperty("uiMuted", True)
                self.btn_tutorial = self.add_action(content, self.lang["guide_tutorial"], self.finish_with_tutorial)
                self.cb_dont_show = QCheckBox(self.lang["guide_dont_show"])
                self.cb_dont_show.setChecked(self.app.settings.get("show_initial_setup") is False)
                content.addWidget(self.cb_dont_show)
            content.addStretch()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidget(page)
            self.pages.addWidget(scroll)

        buttons = QHBoxLayout()
        self.btn_later = self.add_action(buttons, self.lang["guide_later"], self.reject)
        buttons.addStretch()
        self.btn_back = self.add_action(buttons, self.lang["guide_back"],
                                        lambda: self.set_step(self.pages.currentIndex() - 1))
        self.btn_next = self.add_action(buttons, "", self.next_step)
        self.btn_next.setObjectName("setup_guide_next")
        self.btn_next.setProperty("uiRole", "primary")
        layout.addLayout(buttons)
        self.input_trace = DialogInputTrace(self, app)
        self.refresh_status()
        self.set_step(0)
        available = self.screen().availableGeometry()
        width = min(520, available.width() - 24)
        connection_height = self.pages.currentWidget().widget().layout().totalHeightForWidth(width - 40)
        self.resize(width, min(max(590, connection_height + 100), available.height() - 52))

    @staticmethod
    def add_action(layout, text, callback):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def flow(self, name):
        return self.lang[f"guide_flow_{name}"]

    @staticmethod
    def add_text(layout, text):
        label = QLabel(text)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        policy = QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Maximum)
        policy.setHeightForWidth(True)
        label.setSizePolicy(policy)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if layout is not None:
            layout.addWidget(label)
        return label

    def add_status_name(self, row, title):
        icon = QLabel()
        icon.setFixedSize(15, 15)
        row.addWidget(icon, alignment=Qt.AlignVCenter)
        name = self.add_text(None, title)
        name.setProperty("uiHeading", True)
        row.addWidget(name, 2)
        return icon, name

    def show_check(self, label, checked):
        pixmap = (self._confirmed_icon.pixmap(QSize(15, 15), self.devicePixelRatioF())
                  if checked else QPixmap())
        label.setPixmap(pixmap)

    def guide_app_icon(self, path):
        if path not in self._guide_icons:
            icon = tool_icon("app_window")
            if path:
                try:
                    candidate = QFileIconProvider().icon(QFileInfo(path))
                    if not candidate.isNull():
                        icon = candidate
                except (OSError, RuntimeError):
                    pass
            self._guide_icons[path] = icon
        return self._guide_icons[path].pixmap(QSize(30, 30), self.devicePixelRatioF())

    def shortcut_targets(self):
        return tuple(os.path.normcase(os.path.abspath(path)) if path else ""
                     for path in (self.app.settings.get("photoshop_exe"), self.app.settings.get("aseprite_exe")))

    def sync_shortcut_targets(self):
        targets = self.shortcut_targets()
        if targets != self._probe_targets:
            same_aseprite = targets[1] == self._probe_targets[1]
            self._probe_targets = targets
            self.f4_seen = False
            self.f4_received = False
            self.f4_button_received = False
            if not same_aseprite:
                self.f5_seen = False
            self.finish_probe(refresh=False)

    def set_ase_runtime(self, valid, state):
        self.ase_path_valid, self.ase_state = valid, state
        self.ase_path.setText(self.lang[state] if valid else self.flow("ase_missing"))
        self.ase_path.setStyleSheet("color: #8ed4b4;" if state == "guide_ps_running" else "color: #b7b9cb;")

    def refresh_status(self):
        self.sync_shortcut_targets()
        path = self.app.settings.get("photoshop_exe", "")
        warning = self.lang["guide_warning_unknown"]
        config = None
        warning_known = False
        configured_off = False
        warning_detail = ""
        runtime = "guide_ps_runtime_unknown"
        other_running = False
        info = None
        try:
            info = photoshop_exe_info(path)
            config = photoshop_config_path(info)
            _, _, text, values = photoshop_warning_config(config)
            warning_detail = "WarnRunningScripts: " + (", ".join(values) if values else self.lang["ps_default_warning"])
            count = len(re.findall(r"(?mi)^\s*WarnRunningScripts\b", text))
            if values == ["0"] and count == 1:
                warning_known = configured_off = True
                warning = self.flow("disabled")
            elif count == 0 or (values == ["1"] and count == 1):
                warning_known = True
                warning = self.lang["guide_warning_keep"]
        except Exception:
            pass
        if info:
            try:
                running = running_photoshops()
                selected = os.path.normcase(info["path"])
                paths = {os.path.normcase(p["Path"]) for p in running}
                runtime = "guide_ps_running" if selected in paths else "guide_ps_closed"
                other_running = bool(paths - {selected})
            except Exception:
                pass
        self.ps_target_valid = info is not None
        self.ps_continue_note.setVisible(not self.ps_target_valid)
        icon = self.guide_app_icon(info["path"] if info else None)
        for card in (self.ps_status, self.warning_status):
            card.set_status(info, path, runtime, other_running, warning, icon)
        self.warning_status.warning.setToolTip(warning_detail)
        self.warning_live.setText(self.lang["warning_observe"])
        session_changed = config in self.app.guide_warning_changes
        self.can_change_warning = bool(info and warning_known)
        self.warning_modes.setExclusive(False)
        for index, button in enumerate(self.warning_buttons):
            button.setEnabled(self.can_change_warning)
            button.setChecked(self.can_change_warning and index == int(configured_off))
        self.warning_modes.setExclusive(True)
        if not info:
            hint = "warning_choose"
        elif session_changed:
            hint = "restart"
        elif configured_off:
            hint = "warning_optional_ready"
        elif runtime == "guide_ps_running" or other_running:
            hint = "stop"
        elif not self.can_change_warning:
            hint = "warning_unverified"
        else:
            hint = "warning_keep_hint"
        self.warning_hint.setText(self.flow(hint))
        self.review_photoshop = info["product"] + " · " + self.ps_status.version.text() if info else self.lang["guide_ps_missing"]
        self.review_warning = warning

        self.ase_scripts_current, self.ase_keys_registered = aseprite_installation_status(
            self.app.ase_paste_lua_orig, self.app.ase_copy_lua_orig)
        ase = self.app.settings.get("aseprite_exe", "")
        self.set_ase_runtime(*aseprite_runtime(ase))
        self.ase_icon.setPixmap(self.guide_app_icon(ase if self.ase_path_valid else None))
        self.ase_path_detail.setText(ase)
        self.ase_path_detail.setToolTip(ase)
        self.ase_path_detail.setVisible(bool(ase))
        typical, conflicts = aseprite_setup_details(self.lang, self.ase_scripts_current)
        self._ase_install_details = [typical] + (
            [self.lang["ase_binds_review_unknown"]] if conflicts is None else
            [self.lang["ase_binds_conflict"].format(keys=", ".join(conflicts))] if conflicts else [])
        self.update_summary()

    def update_install_state(self):
        needed = self.ase_path_valid and not (self.ase_scripts_current and self.ase_keys_registered)
        close_needed = needed and self.ase_state != "guide_ps_closed"
        detail = list(self._ase_install_details)
        if close_needed:
            key = "ase_close_work" if self.ase_state == "guide_ps_running" else "ase_close_unknown"
            detail.insert(0, self.lang[key])
        self.ase_hint.setText("\n".join(detail))
        self.ase_hint.setVisible(needed)
        self.ase_install.setVisible(needed)
        self.ase_install.setEnabled(needed and not close_needed)
        self.ase_check_close.setVisible(close_needed)
        self.ase_approval_intro.setVisible(not needed and self.ase_path_valid)
        should_watch = close_needed and self.pages.currentIndex() == self.ASEPRITE and self.isVisible() and not self._probe_path
        if should_watch and not self.install_runtime_timer.isActive():
            self.install_runtime_timer.start()
        elif not should_watch:
            self.install_runtime_timer.stop()

    def request_install_runtime(self):
        exe = self.app.settings.get("aseprite_exe", "")
        if self._install_runtime_pending is not None:
            return
        self._install_runtime_pending = exe
        publish = self.install_runtime_checked

        def read():
            result = aseprite_runtime(exe)
            try:
                publish.emit(exe, result)
            except RuntimeError:
                pass

        QThreadPool.globalInstance().start(read)

    def apply_install_runtime(self, exe, result):
        if self._install_runtime_pending != exe:
            return
        self._install_runtime_pending = None
        if exe == self.app.settings.get("aseprite_exe", ""):
            self.set_ase_runtime(*result)
            self.update_summary()

    def update_summary(self):
        if not hasattr(self, "ase_scripts_current"):
            return
        trust_key = "guide_trust_yes" if self.app.settings.get("aseprite_trust_confirmed") is True else "guide_trust_no"
        trust_confirmed = trust_key == "guide_trust_yes"
        self.update_install_state()
        execution = self.lang["ase_both_observed" if self.f5_seen and self.f4_received else
                              "ase_copy_observed" if self.f5_seen else "ase_execution_optional"]
        flags = (self.ase_scripts_current, self.ase_keys_registered, self.f5_seen)
        details = (self.lang["guide_files_ok" if flags[0] else "guide_files_pending"],
                   self.lang["guide_keys_ok" if flags[1] else "guide_keys_pending"],
                   self.lang["trust_history"] if trust_confirmed else self.lang["ase_approval_preview"])
        entries = ("verified" if flags[0] else "action_required",
                   "verified" if flags[1] else "action_required",
                   None)
        for label, icon, checked, state, detail in zip(self.ase_status, self.ase_status_icons, flags, entries, details):
            label.setText(self.flow(state) if state else execution)
            label.setToolTip(detail)
            self.show_check(icon, checked)
        self.refresh_probe()
        connection, installed, registered, trust, unknown, confirmed, copied = self.flow("review_states")
        optional_warning = self.review_warning == self.lang["guide_warning_keep"]
        lines = (self.review_photoshop,
                 connection if self.ps_target_valid else self.lang["guide_ps_missing"],
                 self.flow("optional") + " · " + self.review_warning if optional_warning else self.review_warning,
                 installed if self.ase_scripts_current else self.flow("action_required"),
                 registered if self.ase_keys_registered else self.flow("action_required"),
                 execution,
                 self.lang["f4_observed"] if self.f4_received else confirmed if self.f4_seen else
                 self.lang["f4_button_only"] if self.f4_button_received else unknown,
                 copied if self.f5_seen else unknown)
        needs_action = (not self.ps_target_valid, not self.ps_target_valid,
                        self.review_warning == self.lang["guide_warning_unknown"],
                        not self.ase_scripts_current, not self.ase_keys_registered,
                        False, not self.f4_seen, not self.f5_seen)
        checks = (self.ps_target_valid, False, False, self.ase_scripts_current,
                  self.ase_keys_registered, self.f5_seen, self.f4_received, self.f5_seen)
        for label, button, icon, text, needs_review, checked in zip(
                self.review_lines, self.review_actions, self.review_icons, lines, needs_action, checks):
            label.setText(text)
            button.setVisible(needs_review)
            self.show_check(icon, checked)
        self.review_lines[1].setToolTip(self.flow("connection_help"))

    def edit_photoshop(self):
        dialog = SettingsDialog(self.app.settings, self.lang, self, photoshop_only=True)
        if dialog.exec():
            self.app.settings.update(dialog.get_settings())
            save_settings(self.app.settings)
        self.refresh_status()

    def edit_warning(self, enabled):
        changed = configure_photoshop_warning(self, self.lang, self.app.settings,
                                             lambda: self.app.settings.get("photoshop_exe", ""), enabled=enabled)
        if changed:
            self.app.guide_warning_changes.add(changed)
        self.refresh_status()

    def choose_aseprite(self):
        saved = self.app.settings.get("aseprite_exe", "")
        candidates = installed_aseprites() if not os.path.isfile(saved) else ()
        path, _ = QFileDialog.getOpenFileName(self, self.flow("choose_ase"), exe_picker_start(saved, candidates),
                                              "aseprite.exe (aseprite.exe)")
        if path and os.path.isfile(path) and os.path.basename(path).casefold() == "aseprite.exe":
            self.app.settings["aseprite_exe"] = path
            save_settings(self.app.settings)
        self.refresh_status()

    def rescan_aseprite(self):
        path = select_aseprite_installation(self, self.lang, self.app.settings.get("aseprite_exe", ""))
        if path:
            self.app.settings["aseprite_exe"] = path
            save_settings(self.app.settings)
        self.refresh_status()

    def install_aseprite(self):
        if not self.ase_path_valid or (self.ase_scripts_current and self.ase_keys_registered):
            return
        ase = self.app.settings.get("aseprite_exe", "")
        confirm_aseprite_install(self, self.lang, ase, self.app.ase_paste_lua_orig, self.app.ase_copy_lua_orig)
        self.refresh_status()

    def edit_aseprite(self):
        if not (self._probe_path and self.ase_path_valid and self.ase_scripts_current):
            return
        if self._trust_dialog is not None:
            self._trust_dialog.raise_()
            self._trust_dialog.activateWindow()
            return
        dialog = AsepriteSetupDialog(self.lang, self)
        self._trust_dialog = dialog
        self.refresh_probe()

        def finished(_):
            if self._trust_dialog is dialog:
                self._trust_dialog = None
                self.refresh_status()
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.show()

    def start_probe(self):
        self.sync_shortcut_targets()
        if not self.ase_test.isEnabled() or self._probe_path or self._trust_dialog is not None:
            return
        try:
            if self._probe_dir is None:
                self._probe_dir = GuideScratchDirectory()
            root = os.path.join(self._probe_dir.name, "ps2ase-copy-" + uuid.uuid4().hex)
            os.makedirs(root)
            path = os.path.join(root, "Copy practice.aseprite")
            shutil.copyfile(get_resource_path("assets/practice/testfile.aseprite"), path)
            marker = os.path.join(root, "practice_copy.json")
            with open(marker, "w", encoding="utf-8") as stream:
                json.dump({"token": os.path.basename(root).removeprefix("ps2ase-copy-"),
                           "document": path}, stream, ensure_ascii=False)
        except OSError as error:
            QMessageBox.warning(self, self.flow("test"), str(error))
            return
        self._probe_path, self._probe_name = path, os.path.basename(path)
        self._practice_f5_issue = False
        self.f4_seen = self.f5_seen = self.f4_received = self.f4_button_received = False
        self.practice_timer.start()
        self.update_summary()
        self.request_probe_runtime()

    def restart_probe(self):
        if self._probe_path and not self.f5_seen:
            self.finish_probe()
            self.start_probe()

    def poll_practice(self):
        if self._probe_path and not self.f5_seen:
            self.check_practice_copy()
        self.check_practice_paste()

    def toggle_practice_help(self):
        self._practice_help = not self._practice_help
        if self._practice_help and self._practice_job:
            clear_guide_paste_request(self._practice_job[1], expired_only=True)
        self.refresh_probe()

    def check_practice_copy(self):
        root = os.path.dirname(self._probe_path)
        token = os.path.basename(root).removeprefix("ps2ase-copy-")
        outputs = os.path.join(root, "copies")
        try:
            entries = os.listdir(outputs)
        except OSError:
            return
        for job_id in entries:
            job = os.path.join(outputs, job_id)
            try:
                with open(os.path.join(job, "status_done.json"), encoding="utf-8") as stream:
                    done = json.load(stream)
                with open(os.path.join(job, "trigger_copy.json"), encoding="utf-8") as stream:
                    trigger = json.load(stream)
                with open(os.path.join(job, "metadata.json"), encoding="utf-8") as stream:
                    metadata = json.load(stream)
                studio_path = done.get("practice_path")
                if (done.get("practice_token") == token and isinstance(studio_path, str)
                        and os.path.normcase(os.path.abspath(studio_path)) == os.path.normcase(self._probe_path)
                        and done.get("job_id") == trigger.get("job_id") == metadata.get("job_id") == job_id
                        and done.get("status") == "done" and done.get("practice_frame") in (1, 3)
                        and trigger.get("signature") == "ase_ps_bridge_payload" and trigger.get("source_app") == "aseprite"
                        and metadata.get("document_name") == self._probe_name
                        and type(done.get("layer_count")) is int and done["layer_count"] > 0
                        and any(name.lower().endswith(".png") and os.path.isfile(os.path.join(job, "layers", name))
                                for name in os.listdir(os.path.join(job, "layers")))):
                    self.f5_seen = True
                    self.update_summary()
                    return
            except (OSError, ValueError, AttributeError, TypeError):
                continue

    def refresh_probe(self):
        active = bool(self._probe_name)
        self.ase_identity.setVisible(not active)
        self.ase_test.setVisible(not active)
        self.ase_test.setEnabled(bool(self.ase_path_valid and self.ase_scripts_current and self.ase_keys_registered))
        self.ase_test.setText(self.flow("retry_test" if self.f4_seen or self.f5_seen else "test"))
        waiting = active and not self.f5_seen
        complete = (self.f4_seen or self.f4_button_received) and self.f5_seen
        any_result = self.f4_seen or self.f5_seen or self.f4_button_received
        paste_lesson = active and self._practice_source is not None
        can_paste = paste_lesson and self._practice_job is not None and self._practice_job[2]
        f4 = "user_confirmed" if self.f4_seen else "paste_ready" if can_paste else "paste_missing" if active else "not_verified"
        f5 = "observed" if self.f5_seen else "waiting" if waiting else "preparing" if active else "not_verified"
        self.key_status[0].setText(self.flow(f5))
        self.key_status[0].setToolTip(self.flow("f5_seen") if self.f5_seen else "")
        f4_text = (self.lang["practice_pasted_count"].format(count=self._practice_count)
                   if self.f4_received and paste_lesson else self.lang["f4_observed"] if self.f4_received else
                   self.lang["f4_button_only"] if self.f4_button_received else
                   self.flow(f4) if paste_lesson or self.f4_seen else self.flow("not_verified"))
        self.key_status[1].setText(f4_text)
        preparing = waiting
        direct = (preparing and self.ase_state == "guide_ps_closed" and self.ase_path_valid
                  and not self._probe_open_requested and not self._probe_open_failed)
        self.probe_open.setVisible(direct)
        self.probe_open.setEnabled(direct)
        self.probe_folder.setVisible(active and not self.f5_seen and not direct)
        self.probe_trust.setVisible(active and not complete and self.ase_scripts_current and (waiting or can_paste))
        self.probe_cancel.setVisible(active and not any_result)
        self.probe_finish.setVisible(False)
        self.probe_next.setVisible(active and self.f5_seen and not paste_lesson)
        self.probe_next.setEnabled(self.ps_target_valid)
        self.practice_open_ps.setVisible(paste_lesson and not can_paste and not complete)
        self.practice_copy.setVisible(paste_lesson and not can_paste and not complete)
        self.practice_open_ps.setEnabled(self._practice_open_job is None and self._practice_job is None)
        self.practice_copy.setEnabled(self._practice_opened and self._practice_open_job is None
                                      and self._practice_job is None)
        self.practice_layers_diagram.setVisible(self._practice_opened and self._practice_count == 4 and not can_paste)
        self.practice_open_ase.setVisible(bool(can_paste and not complete))
        self.practice_paste_button.setVisible(bool(can_paste and not complete))
        self.practice_paste_button.setEnabled(getattr(self, "_guide_paste_worker", None) is None)
        self.practice_status.setText(self._practice_status)
        self.practice_status.setVisible(paste_lesson and bool(self._practice_status))
        self.practice_help.setVisible(waiting or bool(can_paste and not complete))
        fallback = self._practice_help
        self.f4_record.setVisible(bool(can_paste and not complete and fallback))
        detail = self.lang["f5_pick"] + "\n" + self.lang["practice_timeline_tab"] if waiting else ""
        if paste_lesson and not complete:
            detail = self.lang["f4_wait_practice" if can_paste else "practice_open_first" if not self._practice_opened else
                               "practice_select_psd" if self._practice_count == 4 else "f4_lesson"]
            if can_paste:
                detail += "\n" + self.lang["practice_f4_safety"] + "\n" + self.lang["practice_timeline_tab"]
            if fallback:
                detail += "\n" + self.lang["practice_f4_delayed"]
        if active and complete:
            detail = self.flow("test_close_note")
            if self.f4_button_received and not self.f4_seen:
                detail = self.lang["f4_verify_key"] + "\n" + detail
        if active and self.f5_seen:
            detail = self.lang["practice_f5_success"] + ("\n\n" + detail if detail else "")
        self.probe_intro.setText(detail)
        self.probe_intro.setVisible(bool(detail))
        self.probe_f5_diagram.setVisible(active and not self.f5_seen)
        self.probe_press.setVisible(waiting)
        self.probe_f4_diagram.setVisible(bool(can_paste and not complete))
        self.probe_f4_diagram.mode = "paste_layers" if self._practice_count == 4 else "paste"
        self.probe_f4_diagram.character = self._practice_composite if self._practice_count == 4 else self._practice_sprite
        self.probe_f4_diagram.update()
        self.probe_trust_note.setVisible(waiting or bool(can_paste and not complete))
        message = ("open_failed" if self._probe_open_failed else "open_requested" if self._probe_open_requested
                   else "use_running" if preparing and not direct else "")
        help_open = preparing and self._practice_help
        self.probe_retry_file.setVisible(help_open)
        self.probe_open_note.setText(self.lang["practice_f5_failure"] if self._practice_f5_issue else
                                     self.lang["practice_f5_delayed"] if help_open else self.flow(message) if message else "")
        self.probe_open_note.setVisible(preparing and bool(help_open or message or self._practice_f5_issue))
        self.key_status[0].setStyleSheet("color: #8ed4b4; font-weight: 700;" if self.f5_seen else "")
        self.key_status[1].setStyleSheet("color: #c5b6ff; font-weight: 700;" if self.f4_seen else "")
        if self.pages.currentIndex() == self.ASEPRITE:
            self.btn_next.setText(self.flow("finish_next" if complete else "skip_test_next")
                                  if active else self.lang["guide_next"])
        elif self.pages.currentIndex() == self.CONNECTION:
            self.btn_next.setText(self.lang["connection_continue" if self.ps_target_valid else "connection_continue_ase"])
        elif self.pages.currentIndex() == self.WARNING:
            self.btn_next.setText(self.lang["guide_next" if self.ps_target_valid else "connection_continue_ase"])
        role = "quiet" if self.pages.currentIndex() == self.ASEPRITE and active and not complete else "primary"
        if self.btn_next.property("uiRole") != role:
            self.btn_next.setProperty("uiRole", role)
            self.btn_next.style().unpolish(self.btn_next)
            self.btn_next.style().polish(self.btn_next)
        layout_state = (active, waiting, direct, self.f4_seen, self.f5_seen, can_paste, paste_lesson,
                        message, self.probe_trust.isHidden(), self._practice_help, self._practice_f5_issue)
        if layout_state != getattr(self, "_probe_layout_state", None):
            self._probe_layout_state = layout_state
            # QScrollArea can retain the previous page height-for-width after controls hide.
            layout = self.pages.widget(self.ASEPRITE).widget().layout()
            layout.invalidate()
            layout.activate()

    def event(self, event):
        if event.type() == QEvent.WindowActivate:
            if getattr(self, "_probe_path", None):
                self.request_probe_runtime()
            elif hasattr(self, "ase_hint") and self.pages.currentIndex() == self.ASEPRITE:
                self.request_install_runtime()
        return super().event(event)

    def request_probe_runtime(self):
        if not self._probe_path or self.f5_seen:
            return
        request = (self._probe_path, self.app.settings.get("aseprite_exe", ""))
        if self._probe_runtime_request == request:
            return
        self._probe_runtime_request = request
        publish = self.probe_runtime_checked

        def read():
            result = aseprite_runtime(request[1])
            try:
                publish.emit(request, result)
            except RuntimeError:
                pass

        QThreadPool.globalInstance().start(read)

    def apply_probe_runtime(self, request, result):
        if request != self._probe_runtime_request:
            return
        self._probe_runtime_request = None
        if request == (self._probe_path, self.app.settings.get("aseprite_exe", "")):
            self.set_ase_runtime(*result)
            self.refresh_probe()

    def open_probe_document(self):
        self.sync_shortcut_targets()
        if not self._probe_name or self._probe_open_requested or self._probe_open_failed:
            self.refresh_probe()
            return
        exe = self.app.settings.get("aseprite_exe", "")
        path = self._probe_path
        self._probe_runtime_request = None
        self.set_ase_runtime(*aseprite_runtime(exe))
        if self.ase_path_valid and self.ase_state == "guide_ps_closed":
            try:
                if os.path.isfile(path):
                    self._probe_open_requested, _ = QProcess.startDetached(exe, [path], os.path.dirname(exe))
            except (OSError, RuntimeError):
                pass
            self._probe_open_failed = not self._probe_open_requested
            if self._probe_open_failed:
                self.open_probe_folder()
        self.refresh_probe()

    def open_probe_folder(self):
        self.open_practice_folder(self._probe_path)

    def open_practice_folder(self, path):
        if path:
            try:
                if sys.platform == "win32" and os.path.isfile(path):
                    started, _ = QProcess.startDetached("explorer.exe", ["/select,", os.path.normpath(path)])
                    if started:
                        return
            except (OSError, RuntimeError):
                pass
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def open_paste_target(self):
        if not self._practice_target or not os.path.isfile(self._practice_target):
            return
        exe = self.app.settings.get("aseprite_exe", "")
        if aseprite_runtime(exe) == (True, "guide_ps_closed"):
            try:
                started, _ = QProcess.startDetached(exe, [self._practice_target], os.path.dirname(exe))
                if started:
                    return
            except (OSError, RuntimeError):
                pass
        self.open_practice_folder(self._practice_target)
        self.practice_status.setText(self._practice_status + "\n" + self.lang["f4_open_manually"])

    def paste_practice(self):
        if getattr(self, "_guide_paste_worker", None) is not None or not self._practice_job or not self._practice_job[2]:
            return
        if not all(aseprite_installation_status(self.app.ase_paste_lua_orig, self.app.ase_copy_lua_orig)):
            self._practice_status = self.lang["f4_button_select"]
            self.refresh_probe()
            return
        worker = AsepriteWorker(self.app.settings.get("aseprite_exe", ""), self.app.ase_paste_lua_orig,
                                trigger_hotkey=True, practice_request={"target": self._practice_target,
                                                                     "nonce": self._practice_job[1]})
        self._guide_paste_worker = worker
        self._practice_button_unacknowledged = True
        worker.setParent(self.app)
        worker.error.connect(self.practice_paste_dispatch_failed, Qt.QueuedConnection)
        worker.finished.connect(self.practice_paste_dispatch_finished, Qt.QueuedConnection)
        worker.finished.connect(worker.deleteLater)
        worker.start()
        self.refresh_probe()

    @Slot(str)
    def practice_paste_dispatch_failed(self, reason):
        worker = self.sender()
        if worker is not None and not getattr(worker, "_published_practice_request", False):
            self._practice_button_unacknowledged = False
        self.app.trace_job("-", "GUIDE_PASTE_DISPATCH_FAILED", reason=reason)
        self._practice_status = self.lang["f4_button_select"]
        self.refresh_probe()

    @Slot()
    def practice_paste_dispatch_finished(self):
        self._guide_paste_worker = None
        self.refresh_probe()

    def start_paste_practice(self):
        if not self._probe_name or not self.f5_seen or self._practice_source or not self.ps_target_valid:
            return
        try:
            session = uuid.uuid4().hex
            root = self._probe_dir.name
            source_dir = os.path.join(root, "Photoshop-" + session)
            target_dir = os.path.join(root, "ps2ase-paste-" + session)
            os.makedirs(source_dir, exist_ok=True)
            os.makedirs(target_dir, exist_ok=True)
            target = os.path.join(target_dir, "Paste practice.png")
            psd = get_resource_path("assets/practice/photoshop-practice.psd")
            if os.path.isfile(psd):
                source = os.path.join(source_dir, "Photoshop practice.psd")
                shutil.copyfile(psd, source)
                Image.new("RGBA", (300, 300)).save(target)
                self._practice_count = 4
            else:
                source = os.path.join(source_dir, "Photoshop practice.png")
                image = Image.new("RGBA", (32, 32))
                image.save(target)
                with Image.open(get_resource_path("assets/practice/character.png")) as sprite:
                    sprite.thumbnail((24, 24), Image.Resampling.NEAREST)
                    image.alpha_composite(sprite, ((32 - sprite.width) // 2, (32 - sprite.height) // 2))
                image.save(source)
        except OSError as error:
            QMessageBox.warning(self, self.lang["f4_next"], str(error))
            return
        self._practice_source, self._practice_target = source, target
        self._practice_help = False
        self.update_summary()

    def copy_practice(self):
        self.start_photoshop_practice(False)

    def open_photoshop_practice(self):
        self.start_photoshop_practice(True)

    def start_photoshop_practice(self, opening):
        self.sync_shortcut_targets()
        if (not self._practice_source or self._practice_job is not None or self._practice_open_job is not None
                or (not opening and not self._practice_opened)):
            return
        if self.app.is_transferring() or self.app.is_transforming():
            self._practice_status = self.lang["diag_wait"]
            self.refresh_probe()
            return
        token = uuid.uuid4().hex
        job_id = "guide_" + token
        worker = PhotoshopCLIWorker(self.app.ps_copy_jsx, self.app.settings.get("photoshop_exe"),
                                    job_id, self._probe_dir.name, "center", language=self.app.current_lang,
                                    practice_source=self._practice_source, practice_open=opening)
        if opening:
            self._practice_opened = False
            self._practice_open_job = worker.job_path
        else:
            self._practice_job = (worker.job_path, token, False)
        self._practice_status = self.lang["practice_opening" if opening else "practice_copy_busy"]
        self.app.ps_worker = worker
        self.app._active_ps_job_id = job_id
        self.app._ps_operation = "guide_copy" if not opening else "guide_open"
        self.app.ui_busy_transfer = True
        callback = self.practice_open_finished if opening else self.practice_copy_finished
        worker.result_ready.connect(callback, Qt.QueuedConnection)
        worker.finished.connect(self.app.on_ps_thread_finished, Qt.QueuedConnection)
        worker.diagnostic.connect(self.app.record_diagnostic, Qt.QueuedConnection)
        self.refresh_probe()
        self.app.update_ui_state()
        try:
            worker.start()
        except Exception as error:
            self.app.ps_start_failed(error)
            callback(False, str(error))

    @Slot(bool, str)
    def practice_open_finished(self, success, message):
        sender = self.sender()
        if not self._practice_open_job or (sender is not None and sender.job_path != self._practice_open_job):
            return
        self._practice_open_job = None
        self._practice_opened = success
        self._practice_status = "" if success else message
        self.refresh_probe()

    @Slot(bool, str)
    def practice_copy_finished(self, success, message):
        if not self._practice_job:
            return
        sender = self.sender()
        job_path, token, _ = self._practice_job
        if sender is not None and getattr(sender, "job_path", None) != job_path:
            return
        if success:
            try:
                with open(os.path.join(job_path, "status_done.json"), encoding="utf-8-sig") as stream:
                    if json.load(stream).get("layer_count") != self._practice_count:
                        raise ValueError(self.lang["practice_count_required"].format(count=self._practice_count))
                marker = self._practice_target + ".ps2ase.json"
                self._practice_expires = int(time.time()) + 900
                with open(marker + ".tmp", "w", encoding="utf-8") as stream:
                    json.dump({"signature": "ase_ps_bridge_payload", "source_app": "photoshop",
                               "job_path": job_path, "guide_target": self._practice_target,
                               "guide_session": os.path.basename(os.path.dirname(self._practice_target)).removeprefix("ps2ase-paste-"),
                               "guide_nonce": token, "guide_expires": self._practice_expires,
                               "guide_layer_count": self._practice_count,
                               "settings": {"align_mode": "center"}}, stream, ensure_ascii=False)
                os.replace(marker + ".tmp", marker)
                self._practice_job = (job_path, token, True)
                self._practice_status = self.lang["practice_copied_count"].format(count=self._practice_count)
                self.practice_timer.start()
            except (OSError, ValueError) as error:
                success, message = False, str(error)
        if not success:
            self._practice_job = None
            if message == self.lang["ps_open_document"]:
                self._practice_opened = False
            self._practice_status = message
        self.refresh_probe()

    def check_practice_paste(self):
        if self._practice_job is None or not self._practice_job[2]:
            return
        job_path, token, _ = self._practice_job
        path = guide_paste_request_path()
        if os.path.isfile(path):
            clear_guide_paste_request(token, expired_only=True)
        try:
            with open(os.path.join(job_path, "aseprite_paste_done.txt"), encoding="ascii") as stream:
                result = json.load(stream)
                if not isinstance(result, dict) or result.get("nonce") != token or result.get("method") not in ("button", "shortcut"):
                    raise ValueError("Unmatched practice result")
        except (OSError, ValueError):
            if time.time() > self._practice_expires:
                self.practice_timer.stop()
                clear_guide_paste_request(token)
                self._practice_job = None
                self._practice_status = self.lang["practice_expired"]
                self.refresh_probe()
            return
        # A delayed host confirmation can outlive the request lease. Never credit that first
        # otherwise-unattributed response as a physical key after a button send.
        from_button = result["method"] == "button" or self._practice_button_unacknowledged
        if from_button:
            self._practice_button_unacknowledged = False
            receipt = os.path.join(job_path, "aseprite_paste_done.txt")
            try:
                os.unlink(receipt)
            except OSError:
                # Pollers must not reinterpret the same receipt as a new physical input.
                self.practice_timer.stop()
            if not self.f4_button_received:
                self.f4_button_received = True
                clear_guide_paste_request(token)
                self.update_summary()
        else:
            self.practice_timer.stop()
            clear_guide_paste_request(token)
            self.f4_received = self.f4_seen = True
            self.update_summary()

    def record_f4(self):
        if not self._practice_job or not self._practice_job[2] or self.f4_seen:
            return
        if QMessageBox.question(self, self.flow("f4_record"), self.flow("f4_question"),
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.f4_seen = True
            self.update_summary()

    def finish_probe(self, *, refresh=True):
        self.practice_timer.stop()
        worker = getattr(self, "_guide_paste_worker", None)
        if worker is not None:
            worker.requestInterruption()
        if self._practice_job:
            clear_guide_paste_request(self._practice_job[1])
        for document, marker in ((self._probe_path, "practice_copy.json"),
                                 (self._practice_target, None)):
            if not document:
                continue
            if self._probe_dir:
                try:
                    self._probe_dir.revoke(document)
                except OSError as error:
                    self.app.trace_job("-", "GUIDE_REVOCATION_WARNING", reason=type(error).__name__,
                                       winerror=getattr(error, "winerror", None))
            path = os.path.join(os.path.dirname(document), marker) if marker else document + ".ps2ase.json"
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
            except OSError as error:
                self.app.trace_job("-", "GUIDE_CLEANUP_DEFERRED", reason=type(error).__name__,
                                   winerror=getattr(error, "winerror", None))
        self._practice_source = self._practice_target = self._practice_job = None
        self._practice_button_unacknowledged = False
        self._practice_open_job = None
        self._practice_opened = self._practice_help = False
        self._practice_count = 1
        self._practice_status = ""
        self._probe_name = self._probe_path = None
        self._practice_f5_issue = False
        self._probe_open_requested = False
        self._probe_open_failed = False
        self._probe_runtime_request = None
        if refresh:
            self.update_summary()

    def set_step(self, index):
        if not 0 <= index < self.pages.count():
            return
        if self.pages.currentIndex() == self.ASEPRITE and index != self.ASEPRITE and self._probe_name:
            self.finish_probe(refresh=False)
        self.pages.setCurrentIndex(index)
        steps = tuple(re.sub(r"^\d+\. ", "", label) for label in self.lang["guide_steps"])
        self.step_title.setText(f"{steps[index]} · {index + 1}/{self.pages.count()}")
        self.btn_back.setEnabled(index > 0)
        self.btn_later.setVisible(index < self.REVIEW)
        self.btn_next.setText(self.lang["guide_finish" if index == self.REVIEW else "guide_next"])
        self.update_summary()

    def next_step(self):
        if self.pages.currentIndex() == self.REVIEW:
            self.accept()
        elif self.pages.currentIndex() == self.CONNECTION and not self.ps_target_valid:
            self.set_step(self.ASEPRITE)
        else:
            self.set_step(self.pages.currentIndex() + 1)

    def finish_with_tutorial(self):
        self.open_tutorial_requested = True
        self.accept()

    def done(self, result):
        if self._done_started:
            return
        self._done_started = True
        directory = self._probe_dir
        self.input_trace.mark("ACCEPT_BEGIN" if result == QDialog.Accepted else "REJECT_BEGIN")
        try:
            self.install_runtime_timer.stop()
            self.sync_shortcut_targets()
            self.app.guide_shortcut_results = (self._probe_targets, self.f4_seen, self.f5_seen,
                                              self.f4_received, self.f4_button_received)
            self.app.settings["initial_setup_seen"] = True
            self.app.settings["show_initial_setup"] = not self.cb_dont_show.isChecked()
            save_settings(self.app.settings)
            self.finish_probe(refresh=False)
            if self._trust_dialog:
                dialog, self._trust_dialog = self._trust_dialog, None
                dialog.reject()
        finally:
            self._probe_dir = None
            super().done(result)
            self.input_trace.mark("ACCEPT_END" if result == QDialog.Accepted else "REJECT_END")
            if directory:
                self.schedule_probe_cleanup(directory)

    def schedule_probe_cleanup(self, directory):
        report = self.app.diagnostic_received.emit

        def cleanup():
            try:
                directory.cleanup()
            except (OSError, RecursionError) as error:
                try:
                    report(diagnostic_event("-", "Guide", "GUIDE_CLEANUP_DEFERRED",
                                            reason=type(error).__name__, winerror=getattr(error, "winerror", None)))
                except RuntimeError:
                    pass

        scheduled = False

        def submit():
            nonlocal scheduled
            if not scheduled:
                scheduled = True
                QThreadPool.globalInstance().start(cleanup)

        worker = getattr(self.app, "ps_worker", None)
        if worker is not None and getattr(worker, "temp_dir", None) == directory.name:
            if worker.isRunning():
                worker.finished.connect(submit, Qt.QueuedConnection)
                worker.requestInterruption()
                if worker.isRunning():
                    return
        submit()


class TutorialDialog(QDialog):
    def __init__(self, lang_dict, parent=None, app=None):
        super().__init__(parent)
        self.setWindowTitle(lang_dict["tut_title"].removeprefix("📖 "))
        self.setMinimumSize(320, 280)
        available = self.screen().availableGeometry()
        self.resize(min(540, available.width() - 24), min(550, available.height() - 54))
        self.setStyleSheet(WORKSPACE_STYLE)
        self.parent_app = app or parent
        
        layout = QVBoxLayout(self)
        
        self.topics = QComboBox()
        self.topics.addItems(lang_dict["usage_topics"])
        layout.addWidget(self.topics)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.topics.currentIndexChanged.connect(self.pages.setCurrentIndex)
        language = next((key for key, value in LANG.items() if value is lang_dict), "en")
        illustrations = {
            0: (("Photoshop", lang_dict["usage_select"]), (lang_dict["btn_ps_copy"],),
                ("Aseprite", lang_dict["usage_target"], "F4")),
            1: (("Aseprite", lang_dict["usage_select"], "F5"), ("Photoshop", lang_dict["btn_ps_paste"])),
            4: ((lang_dict["btn_flip_h"], lang_dict["btn_rotate"]), (lang_dict["btn_undo"], lang_dict["btn_redo"])),
        }
        names = ("align_ground_line", "align_center", "align_abs",
                 "frame_mode_normal", "frame_mode_folder_frames", "frame_mode_layer_frames")
        for index, explanation in enumerate(lang_dict["tut_content"].split("<br><br>")):
            body = QWidget()
            content = QVBoxLayout(body)
            character = QPixmap(get_resource_path("assets/practice/character.png"))
            if index in (0, 1):
                visual = {"layers": lang_dict["visual_layers"], "timeline": ()}
                first, last = ("layers", "timeline") if index == 0 else ("timeline", "layers")
                content.addWidget(PracticeDiagram(first, character, visual[first]))
                if index == 0:
                    parts = QPixmap(get_resource_path("assets/practice/photoshop-parts.png"))
                    content.addWidget(PracticeDiagram("introduction", parts,
                                                      (lang_dict["intro_normal"], lang_dict["intro_frames"])))
                else:
                    content.addWidget(PracticeDiagram("introduce_reverse", character, ("Aseprite", "Photoshop")))
                content.addWidget(PracticeDiagram(last, character, visual[last]))
            elif index == 4:
                content.addWidget(PracticeDiagram("edit", character, lang_dict["visual_edit"]))
            for number, steps in enumerate(illustrations.get(index, ()), 1):
                content.addWidget(instruction_strip((str(number), *steps)))
            for option in ((3, 4, 5) if index == 2 else (0, 1, 2) if index == 3 else ()):
                panel = workspace_section(content)
                label = QLabel(lang_dict[names[option]])
                label.setProperty("uiHeading", True)
                panel.addWidget(label)
                diagram = OptionDiagram()
                diagram.index, diagram.lang = option, language
                panel.addWidget(diagram)
            detail = QLabel(explanation)
            detail.setWordWrap(True)
            content.addWidget(detail)
            if index in (0, 1):
                timeline = QLabel(lang_dict["practice_timeline_tab"])
                timeline.setWordWrap(True)
                content.addWidget(timeline)
            content.addStretch()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidget(body)
            self.pages.addWidget(scroll)
        settings = getattr(self.parent_app, "settings", None)
        if settings is not None and not os.path.isfile(settings.get("photoshop_exe") or ""):
            self.topics.setCurrentIndex(1)
        
        self.btn_close = QPushButton(lang_dict["guide_close"])
        self.btn_close.setObjectName("tutorial_confirm")
        layout.addWidget(self.btn_close, alignment=Qt.AlignCenter)
        self.input_trace = DialogInputTrace(self, self.parent_app) if self.parent_app else None
        self.btn_close.clicked.connect(self.accept)

    def accept(self):
        if self.input_trace:
            self.input_trace.mark("ACCEPT_BEGIN")
        try:
            super().accept()
        finally:
            if self.input_trace:
                self.input_trace.mark("ACCEPT_END")

# ==========================================
# Main UI Window
# ==========================================
class BridgeApp(QMainWindow):
    diagnostic_received = Signal(object)

    def __init__(self, startup_progress=None):
        super().__init__()
        self._startup_ui_ready = False
        self._startup_dialogs_running = False
        self.setup_guide = None
        self.guide_warning_changes = set()
        self._startup_dialogs_complete = False
        self._startup_closing = False
        self._startup_interaction_ready = startup_progress is None
        self._active_ps_job_id = None
        self.diagnostic_records = deque(maxlen=2000)
        self.diagnostic_log = DiagnosticLog(os.path.join(BRIDGE_DATA_DIR, "logs"))
        self.diagnostic_received.connect(self.record_diagnostic, Qt.QueuedConnection)

        self.setMinimumSize(390, 380)
        self.resize(460, min(754, max(380, self.screen().availableGeometry().height() - 48)))
        self.setWindowFlags(Qt.WindowStaysOnTopHint | Qt.Window)

        # 경로 캐싱
        self.ps_copy_jsx = get_resource_path(os.path.join("scripts", "photoshop_copy.jsx"))
        self.ps_paste_jsx = get_resource_path(os.path.join("scripts", "photoshop_paste.jsx"))
        self.ase_copy_lua_orig = get_resource_path(os.path.join("scripts", "aseprite_copy.lua"))
        self.ase_paste_lua_orig = get_resource_path(os.path.join("scripts", "aseprite_paste.lua"))
        self.temp_dir = os.path.join(BASE_DIR, "temp")
        
        self.last_job_id = None
        self.current_job_path = None
        self.clipboard_source = None 
        self.clipboard_count = 0
        self.clipboard_frame_mode = None
        
        # 변환 상태 관리
        self.cur_h = False
        self.cur_v = False
        self.cur_angle = 0
        self.undo_stack = []
        self.redo_stack = []
        
        self.processed_jobs = set()
        self._copy_inbox_ready = False
        self._last_copy_order = None
        self._failed_copy_publication = None
        self.snapshot_copy_inbox()
        self.clipboard_empty_count = 0
        self.ui_busy_transform = False
        self.ui_busy_preview = False
        self.ui_busy_transfer = False
        self.pending_preview_path = None
        self.pending_preview_id = None
        
        # 설정 불러오기 및 초기화
        if startup_progress:
            startup_progress("startup_settings")
        is_first_run = not os.path.exists(SETTINGS_FILE)
        self.settings = load_settings()
        self._needs_language_selection = is_first_run or self.settings.get("language_selection_pending") is True
        if self._needs_language_selection:
            self.settings["language_selection_pending"] = True

        self.current_lang = self.settings.get("language", "en") # 기본값 fallback 보장
        if self.current_lang not in LANG:
            self.current_lang = "en"
            
        self.t = LANG[self.current_lang]
        
        self.setWindowTitle(self.t["title"])
        if startup_progress:
            startup_progress("startup_environment", self.current_lang)
        self.init_environment()

        if startup_progress:
            startup_progress("startup_ui", self.current_lang)
        self.init_ui()
        self.init_timers()
        self.log_message(self.t["msg_started"])
        self.install_exception_logging()
        
    def show_startup_dialogs(self):
        if self._startup_closing or not self._startup_ui_ready or self._startup_dialogs_running or self._startup_dialogs_complete:
            return
        self._startup_dialogs_running = True
        try:
            if self._needs_language_selection:
                from PySide6.QtWidgets import QInputDialog
                QTimer.singleShot(0, self.trace_startup_modal)
                item, ok = QInputDialog.getItem(self, "Language / 언어 / 言語", "Select Language:",
                                                ["English", "한국어", "日本語"], 0, False)
                self.current_lang = {"한국어": "ko", "日本語": "ja"}.get(item, "en") if ok else "en"
                self.settings["language"] = self.current_lang
                self.settings["language_selection_pending"] = False
                self._needs_language_selection = False
                save_settings(self.settings)
                self.refresh_ui_language()
            if self.settings.get("show_initial_setup") is True and not self.settings.get("initial_setup_seen") \
                    and not self.settings.get("first_run_intro_seen"):
                self.show_first_run_introduction()
            elif self.settings.get("show_initial_setup") is True and self.settings.get("initial_setup_seen"):
                self.show_initial_setup()
            self._startup_dialogs_complete = True
        except Exception:
            self.trace_job("-", "STARTUP_DIALOG_FAILED", traceback=traceback.format_exc())
            QMessageBox.critical(self, PRODUCT_NAME, self.t["startup_failed"])
            self.close()
            return
        finally:
            self._startup_dialogs_running = False
        self._startup_interaction_ready = True
        self.update_ui_state()
        if not self.clip_timer.isActive():
            self.clip_timer.start(1000)
        self.trace_job("-", "STARTUP_INTERACTIVE")

    def show_first_run_introduction(self):
        dialog = FirstRunIntroduction(self)
        def finished(result):
            self.settings["first_run_intro_seen"] = True
            save_settings(self.settings)
            dialog.deleteLater()
            if result == QDialog.Accepted and not self._startup_closing:
                self.show_initial_setup()
        dialog.finished.connect(finished)
        dialog.show()

    def trace_startup_modal(self):
        modal = QApplication.activeModalWidget()
        if modal:
            self.trace_job("-", "STARTUP_MODAL_READY", dialog_type=type(modal).__name__,
                           owned_by_main=modal.parentWidget() is self, enabled=modal.isEnabled(),
                           active=modal.isActiveWindow(), modal=modal.isModal())

    def init_environment(self):
        updated = False

        if "show_initial_setup" not in self.settings:
            # Existing completed users keep their no-popup startup; this is not a Trust grant.
            self.settings["show_initial_setup"] = self._needs_language_selection or self.settings.get("aseprite_trust_confirmed") is not True
            updated = True
        
        if self.settings.get("active_temp_path") != self.temp_dir:
            self.settings["active_temp_path"] = self.temp_dir
            updated = True
            
        if not self.settings.get("photoshop_exe"):
            self.settings["photoshop_exe"] = find_photoshop_exe()
            updated = True
            
        if not self.settings.get("aseprite_exe"):
            self.settings["aseprite_exe"] = find_aseprite_exe()
            updated = True

        if "remember_alignment" not in self.settings:
            self.settings["remember_alignment"] = self.settings.get("default_alignment") in ("center", "absolute", "ground_line")
            updated = True
        if self.settings.get("default_alignment") not in ("center", "absolute", "ground_line"):
            self.settings["default_alignment"] = "ground_line"
            updated = True
            
        if not self.settings.get("language"):
            self.settings["language"] = "en"
            updated = True

        if updated:
            save_settings(self.settings)

    def init_ui(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(7)

        # 상단 상태바 및 세팅 버튼, 클린업 버튼
        top_layout = QHBoxLayout()
        self.status_strip = QWidget()
        self.status_strip.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.status_strip.setObjectName("clipboardStatus")
        self.status_strip.setAttribute(Qt.WA_StyledBackground)
        status_layout = QHBoxLayout(self.status_strip)
        status_layout.setContentsMargins(7, 3, 7, 3)
        status_layout.setSpacing(6)
        status_icon = QLabel()
        status_icon.setPixmap(tool_icon("clipboard").pixmap(QSize(16, 16), self.devicePixelRatioF()))
        self.status_label = QLabel(self.t["clip_empty"])
        self.status_label.setProperty("uiHeading", True)
        self.status_label.setWordWrap(True)
        status_layout.addWidget(status_icon)
        status_layout.addWidget(self.status_label, 1)
        self.update_status(self.t["clip_empty"], "#f3f4f6", "#374151")
        
        btn_layout = QVBoxLayout()
        btn_layout.setSpacing(5)
        
        self.btn_clean = QPushButton(self.t["btn_clean"])
        self.btn_clean.clicked.connect(self.clean_temp_folder)
        
        settings_tut_layout = QHBoxLayout()
        self.btn_tutorial = QPushButton(self.t["btn_tutorial"])
        self.btn_tutorial.clicked.connect(self.show_tutorial)
        
        self.btn_settings = QPushButton(self.t["btn_settings"])
        self.btn_settings.clicked.connect(self.open_settings)
        for button in (self.btn_tutorial, self.btn_settings, self.btn_clean):
            button.setProperty("uiRole", "quiet")
        for button, name in ((self.btn_tutorial, "help"), (self.btn_settings, "settings"),
                             (self.btn_clean, "diag_clear")):
            button.setIcon(tool_icon(name))
            button.setIconSize(QSize(16, 16))
        
        settings_tut_layout.addWidget(self.btn_tutorial)
        settings_tut_layout.addWidget(self.btn_settings)
        
        btn_layout.addLayout(settings_tut_layout)
        
        self.workspace_heading = QLabel(self.t["workspace_heading"])
        self.workspace_heading.setStyleSheet("font-weight: 700; font-size: 15px;")
        top_layout.addWidget(self.workspace_heading, 1)
        top_layout.addLayout(btn_layout)
        layout.addLayout(top_layout)
        self.script_update_notice = QPushButton(self.t["update_scripts"])
        self.script_update_notice.clicked.connect(self.open_script_updates)
        layout.addWidget(self.script_update_notice)
        self.refresh_script_update_notice()

        # === 썸네일 Preview 영역 ===
        self.preview_panel = QWidget()
        self.preview_panel.setProperty("uiSurface", True)
        self.preview_panel.setAttribute(Qt.WA_StyledBackground)
        preview_layout = QVBoxLayout(self.preview_panel)
        preview_layout.setSizeConstraint(QLayout.SetMinAndMaxSize)
        preview_layout.setContentsMargins(6, 6, 6, 6)
        preview_layout.setSpacing(4)
        preview_layout.addWidget(self.status_strip)
        self.preview_label = PixelPreview(self.t["preview_empty"])
        preview_layout.addWidget(self.preview_label, 1)

        # === 🔄 변환(Transform) 컨트롤 영역 ===
        self.transform_bar = QWidget()
        self.transform_bar.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        edit_layout = QVBoxLayout(self.transform_bar)
        edit_layout.setContentsMargins(0, 4, 0, 0)
        edit_layout.setSpacing(5)
        self.preview_edit_heading = QLabel(self.t["preview_edit_heading"])
        self.preview_edit_heading.setProperty("uiHeading", True)
        edit_layout.addWidget(self.preview_edit_heading)
        flip_layout = QHBoxLayout()
        history_layout = QHBoxLayout()
        edit_layout.addLayout(flip_layout)
        edit_layout.addLayout(history_layout)
        self.btn_flip_h = QPushButton(self.t["btn_flip_h"])
        self.btn_flip_v = QPushButton(self.t["btn_flip_v"])
        self.btn_rotate = QPushButton(self.t["btn_rotate"])
        
        self.btn_flip_h.setEnabled(False)
        self.btn_flip_v.setEnabled(False)
        self.btn_rotate.setEnabled(False)
        
        # Undo/Redo 버튼
        self.btn_undo = QPushButton(self.t["btn_undo"])
        self.btn_redo = QPushButton(self.t["btn_redo"])
        self.btn_undo.setEnabled(False)
        self.btn_redo.setEnabled(False)

        # 클릭 이벤트 연결 (Lambda 제거)
        self.btn_flip_h.clicked.connect(self.handle_flip_h)
        self.btn_flip_v.clicked.connect(self.handle_flip_v)
        self.btn_rotate.clicked.connect(self.handle_rotate)
        self.btn_undo.clicked.connect(self.handle_undo)
        self.btn_redo.clicked.connect(self.handle_redo)

        self.transform_actions = (
            (self.btn_flip_h, "btn_flip_h"), (self.btn_flip_v, "btn_flip_v"),
            (self.btn_rotate, "btn_rotate"), (self.btn_undo, "btn_undo"),
            (self.btn_redo, "btn_redo"))
        for button, key in self.transform_actions:
            button.setMinimumHeight(34)
            button.setIcon(tool_icon(key))
            button.setIconSize(QSize(20, 20))
        for button in (self.btn_flip_h, self.btn_flip_v, self.btn_rotate):
            button.setProperty("uiRole", "transform")
            flip_layout.addWidget(button, 1)
        for button in (self.btn_undo, self.btn_redo):
            history_layout.addWidget(button, 1)
        self.refresh_transform_labels()
        preview_layout.addWidget(self.transform_bar)
        layout.addWidget(self.preview_panel, 1)
        transfer_index = layout.count()

        # 정렬 모드
        align_layout = QHBoxLayout()
        self.radio_center = SegmentButton(self.t["align_center"])
        self.radio_absolute = SegmentButton(self.t["align_abs"])
        self.radio_ground_line = SegmentButton(self.t["align_ground_line"])
        
        current_alignment = self.settings.get("default_alignment") if self.settings.get("remember_alignment") else "ground_line"
        if current_alignment == "absolute":
            self.radio_absolute.setChecked(True)
        elif current_alignment == "center":
            self.radio_center.setChecked(True)
        else:
            self.radio_ground_line.setChecked(True)
            
        self.align_group = QButtonGroup()
        self.align_group.addButton(self.radio_center, 1)
        self.align_group.addButton(self.radio_absolute, 2)
        self.align_group.addButton(self.radio_ground_line, 3)
        self.align_group.buttonClicked.connect(self.alignment_changed)
        
        self.align_label = QLabel(self.t["align_label"])
        self.align_label.setProperty("uiHeading", True)
        options_layout = workspace_section(layout)
        options_layout.addWidget(self.align_label)
        align_buttons = (self.radio_ground_line, self.radio_center, self.radio_absolute)
        for button in align_buttons:
            align_layout.addWidget(button, 1)
        options_layout.addLayout(align_layout)
        self.remember_alignment = QCheckBox(self.t["remember_alignment"])
        self.remember_alignment.setChecked(self.settings.get("remember_alignment") is True)
        self.remember_alignment.toggled.connect(self.remember_alignment_changed)
        options_layout.addWidget(self.remember_alignment)

        # Photoshop -> Aseprite 프레임 모드
        frame_mode_layout = QHBoxLayout()
        self.radio_frame_normal = SegmentButton(self.t["frame_mode_normal"])
        self.radio_frame_folder = SegmentButton(self.t["frame_mode_folder_frames"])
        self.radio_frame_layer = SegmentButton(self.t["frame_mode_layer_frames"])
        self.radio_frame_normal.setChecked(True)

        self.frame_mode_group = QButtonGroup()
        self.frame_mode_group.addButton(self.radio_frame_normal, 1)
        self.frame_mode_group.addButton(self.radio_frame_folder, 2)
        self.frame_mode_group.addButton(self.radio_frame_layer, 3)
        self.frame_mode_group.buttonClicked.connect(lambda _: self.update_clipboard_mode_label())
        self.frame_mode_label = QLabel(self.t["frame_mode_label"])
        self.frame_mode_info_label = QLabel()
        self.frame_mode_info_label.setWordWrap(True)
        self.frame_mode_info_label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.frame_mode_label.setProperty("uiHeading", True)
        self.frame_mode_info_label.setProperty("uiMuted", True)
        options_layout.addWidget(self.frame_mode_label)
        frame_buttons = (self.radio_frame_normal, self.radio_frame_folder, self.radio_frame_layer)
        for button in frame_buttons:
            frame_mode_layout.addWidget(button, 1)
        options_layout.addLayout(frame_mode_layout)
        options_layout.addWidget(self.frame_mode_info_label)

        # === 정방향 ===
        self.btn_ps_copy = QPushButton(self.t["btn_ps_copy"])
        self.btn_ps_copy.setMinimumHeight(36)
        self.btn_ps_copy.clicked.connect(self.run_ps_copy)

        self.btn_ase_paste = QPushButton(self.t["btn_ase_paste"])
        self.btn_ase_paste.setMinimumHeight(36)
        self.btn_ase_paste.setEnabled(False)
        self.btn_ase_paste.clicked.connect(self.run_ase_paste)

        # === 역방향 ===
        self.btn_ase_copy = QPushButton(self.t["btn_ase_copy"])
        self.btn_ase_copy.setMinimumHeight(36)
        self.btn_ase_copy.clicked.connect(self.run_ase_copy)

        self.btn_ps_paste = QPushButton(self.t["btn_ps_paste"])
        self.btn_ps_paste.setMinimumHeight(36)
        self.btn_ps_paste.setEnabled(False)
        self.btn_ps_paste.clicked.connect(self.run_ps_paste)
        for offset, (title, copy, paste) in enumerate((
            ("Photoshop → Aseprite", self.btn_ps_copy, self.btn_ase_paste),
            ("Aseprite → Photoshop", self.btn_ase_copy, self.btn_ps_paste),
        )):
            transfer_layout = workspace_section(layout, transfer_index + offset)
            transfer_layout.setContentsMargins(8, 5, 8, 5)
            transfer_layout.setSpacing(3)
            heading = QLabel(title)
            heading.setProperty("uiHeading", True)
            transfer_layout.addWidget(heading)
            row = QHBoxLayout()
            copy.setProperty("uiRole", "copy")
            paste.setProperty("uiRole", "primary")
            row.addWidget(copy, 1)
            row.addWidget(paste, 1)
            transfer_layout.addLayout(row)

        # 로그 콘솔
        self.diagnostics_toggle = QPushButton(self.t["diag_toggle"])
        self.diagnostics_toggle.setProperty("uiRole", "quiet")
        self.diagnostics_toggle.setCheckable(True)
        collapsed_icon = tool_icon("diagnostics")
        expanded_icon = tool_icon("diagnostics_open")
        self.diagnostics_toggle.setIcon(collapsed_icon)
        self.diagnostics_toggle.toggled.connect(
            lambda expanded: self.diagnostics_toggle.setIcon(expanded_icon if expanded else collapsed_icon))
        utility_row = QHBoxLayout()
        utility_row.addWidget(self.diagnostics_toggle)
        utility_row.addStretch()
        utility_row.addWidget(self.btn_clean)
        layout.addLayout(utility_row)
        self.diagnostics_panel = QWidget()
        self.diagnostics_panel.setProperty("uiSurface", True)
        self.diagnostics_panel.setAttribute(Qt.WA_StyledBackground)
        panel_layout = QVBoxLayout(self.diagnostics_panel)
        panel_layout.setContentsMargins(8, 8, 8, 8)
        self.log_console = QTextEdit()
        self.log_console.setReadOnly(True)
        self.log_console.setFont(QFont("Consolas", 8))
        self.log_console.setMinimumHeight(120)
        self.log_console.setObjectName("diagnosticConsole")
        self.log_console.document().setMaximumBlockCount(2000)
        diagnostic_toolbar = QHBoxLayout()
        self.diagnostic_heading = QLabel(self.t["diag_toggle"])
        self.diagnostic_heading.setProperty("uiHeading", True)
        diagnostic_toolbar.addWidget(self.diagnostic_heading)
        diagnostic_toolbar.addStretch()
        self.debug_checkbox = QCheckBox(self.t["diag_debug"])
        self.debug_checkbox.toggled.connect(self.refresh_diagnostic_display)
        diagnostic_toolbar.addWidget(self.debug_checkbox)
        diagnostic_toolbar.addStretch()
        self.diagnostic_buttons = []
        for key, callback in (
            ("diag_copy", self.copy_diagnostic_logs),
            ("diag_folder", self.open_diagnostic_folder),
            ("diag_clear", self.clear_diagnostic_display),
        ):
            button = QPushButton()
            button.setIcon(tool_icon(key))
            button.setToolTip(self.t[key])
            button.setAccessibleName(self.t[key])
            button.setFixedSize(32, 28)
            button.clicked.connect(callback)
            diagnostic_toolbar.addWidget(button)
            self.diagnostic_buttons.append((key, button))
        panel_layout.addLayout(diagnostic_toolbar)
        panel_layout.addWidget(self.log_console)
        layout.addWidget(self.diagnostics_panel)
        layout.addStretch()
        self.diagnostics_panel.hide()
        self.diagnostics_toggle.toggled.connect(self.diagnostics_panel.setVisible)

        container = QWidget()
        container.setObjectName("bridgeWorkspace")
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        container.setLayout(layout)
        self.content_scroll = QScrollArea()
        self.content_scroll.setStyleSheet(WORKSPACE_STYLE)
        self.content_scroll.setFrameShape(QScrollArea.NoFrame)
        self.content_scroll.setWidgetResizable(True)
        self.content_scroll.setWidget(container)
        self.setCentralWidget(self.content_scroll)
        self.option_help = OptionHelp(self, align_buttons + frame_buttons)
        self.option_help.popup.setStyleSheet(WORKSPACE_STYLE)
        
    def show_tutorial(self):
        dlg = TutorialDialog(self.t, self)
        if self._startup_dialogs_running:
            QTimer.singleShot(0, self.trace_startup_modal)
        dlg.exec()

    def show_initial_setup(self, after_close=None):
        if self.setup_guide is not None:
            self.setup_guide.raise_()
            self.setup_guide.activateWindow()
            if after_close:
                self.setup_guide.finished.connect(lambda _: QTimer.singleShot(0, after_close))
            return
        dlg = InitialSetupDialog(self.t, self)
        self.setup_guide = dlg

        def finished(_):
            self.setup_guide = None
            self.refresh_script_update_notice()
            tutorial = dlg.open_tutorial_requested
            dlg.deleteLater()
            def followup():
                if not self._startup_closing:
                    if tutorial:
                        self.show_tutorial()
                    if after_close and not self._startup_closing:
                        after_close()

            if tutorial or after_close:
                QTimer.singleShot(0, followup)

        dlg.finished.connect(finished)
        dlg.setModal(False)
        dlg.show()

    def refresh_script_update_notice(self):
        exe = self.settings.get("aseprite_exe", "")
        applicable = bool(exe and os.path.isfile(exe) and os.path.basename(exe).casefold() == "aseprite.exe")
        current, _ = aseprite_installation_status(self.ase_paste_lua_orig, self.ase_copy_lua_orig) if applicable else (True, False)
        self.script_update_notice.setVisible(not current)

    def open_script_updates(self):
        already_open = self.setup_guide is not None
        self.show_initial_setup()
        if not already_open and self.setup_guide is not None:
            self.setup_guide.set_step(self.setup_guide.ASEPRITE)

    def show_aseprite_setup(self):
        dlg = AsepriteSetupDialog(self.t, self)
        if self._startup_dialogs_running:
            QTimer.singleShot(0, self.trace_startup_modal)
        dlg.exec()
        
    def refresh_transform_labels(self):
        self.preview_edit_heading.setText(self.t["preview_edit_heading"])
        for button, key in self.transform_actions:
            label = self.t[key]
            button.setText(label)
            button.setToolTip(label)
            button.setAccessibleName(label)

    def refresh_ui_language(self):
        self.t = LANG[self.current_lang]
        self.workspace_heading.setText(self.t["workspace_heading"])
        self.align_label.setText(self.t["align_label"])
        self.remember_alignment.setText(self.t["remember_alignment"])
        self.script_update_notice.setText(self.t["update_scripts"])
        self.debug_checkbox.setText(self.t["diag_debug"])
        self.diagnostics_toggle.setText(self.t["diag_toggle"])
        self.diagnostic_heading.setText(self.t["diag_toggle"])
        if self.preview_label.text() in {lang["preview_empty"] for lang in LANG.values()}:
            self.preview_label.setText(self.t["preview_empty"])
        for key, button in self.diagnostic_buttons:
            button.setToolTip(self.t[key])
            button.setAccessibleName(self.t[key])
        self.setWindowTitle(self.t["title"])
        self.radio_center.setText(self.t["align_center"])
        self.radio_absolute.setText(self.t["align_abs"])
        self.radio_ground_line.setText(self.t["align_ground_line"])
        self.frame_mode_label.setText(self.t["frame_mode_label"])
        self.radio_frame_normal.setText(self.t["frame_mode_normal"])
        self.radio_frame_folder.setText(self.t["frame_mode_folder_frames"])
        self.radio_frame_layer.setText(self.t["frame_mode_layer_frames"])
        self.option_help.refresh()
        self.update_clipboard_mode_label()
        self.btn_ps_copy.setText(self.t["btn_ps_copy"])
        self.btn_ase_paste.setText(self.t["btn_ase_paste"])
        self.btn_ase_copy.setText(self.t["btn_ase_copy"])
        self.btn_ps_paste.setText(self.t["btn_ps_paste"])
        
        # 추가된 버튼들의 텍스트 갱신
        self.btn_clean.setText(self.t["btn_clean"])
        self.btn_tutorial.setText(self.t["btn_tutorial"])
        self.btn_settings.setText(self.t["btn_settings"])
        
        # 변환 버튼 텍스트 갱신
        self.refresh_transform_labels()

        if not self.last_job_id:
            self.update_status(self.t["clip_empty"], "#f3f4f6", "#374151")
        else:
            if getattr(self, "clipboard_source", "") == "photoshop":
                msg = self.t["clip_ready"].format(src="PS", dst="Ase", count=getattr(self, "clipboard_count", 0))
                self.update_status(msg, "#dbeafe", "#1e40af")
            elif getattr(self, "clipboard_source", "") == "aseprite":
                msg = self.t["clip_ready"].format(src="Ase", dst="PS", count=getattr(self, "clipboard_count", 0))
                self.update_status(msg, "#fef3c7", "#b45309")

    def open_settings(self, existing=None):
        dlg = existing or SettingsDialog(self.settings, self.t, self)
        dlg.open_guide_requested = False
        result = dlg.exec()
        if dlg.open_guide_requested:
            previous = {key: self.settings.get(key) for key in ("photoshop_exe", "aseprite_exe")}

            def resume():
                if self._startup_closing:
                    return
                for key, field in (("photoshop_exe", dlg.ps_path_input), ("aseprite_exe", dlg.ase_path_input)):
                    if self.settings.get(key) != previous[key]:
                        field.setText(self.settings.get(key, ""))
                dlg.current_settings = self.settings
                dlg.refresh_aseprite_status()
                self.open_settings(dlg)

            self.show_initial_setup(resume)
            return
        if result:
            self.settings = dlg.get_settings()
            save_settings(self.settings)
            self.refresh_script_update_notice()
            
            new_lang = self.settings.get("language", "ko")
            if new_lang != self.current_lang:
                self.current_lang = new_lang
                self.refresh_ui_language()
                
            self.log_message(self.t["msg_settings_saved"])
            if self.setup_guide and self.setup_guide.shortcut_targets() != self.setup_guide._probe_targets:
                self.setup_guide.refresh_status()
        dlg.deleteLater()

    def alignment_changed(self):
        if self.remember_alignment.isChecked():
            self.settings["default_alignment"] = self.get_align_mode()
            save_settings(self.settings)
        self.update_clipboard_align_mode()

    def remember_alignment_changed(self, enabled):
        self.settings["remember_alignment"] = enabled
        if enabled:
            self.settings["default_alignment"] = self.get_align_mode()
        save_settings(self.settings)
            
    def clean_temp_folder(self):
        if self.is_transferring() or self.is_transforming() or self.is_previewing():
            self.log_message(self.t["diag_wait"])
            return
        try:
            if not os.path.exists(self.temp_dir):
                return
                
            total_size = 0
            for item in os.listdir(self.temp_dir):
                item_path = os.path.join(self.temp_dir, item)
                if os.path.isdir(item_path):
                    for dirpath, _, filenames in os.walk(item_path):
                        for f in filenames:
                            fp = os.path.join(dirpath, f)
                            if not os.path.islink(fp):
                                total_size += os.path.getsize(fp)
                    shutil.rmtree(item_path, ignore_errors=True)
                else:
                    total_size += os.path.getsize(item_path)
                    os.remove(item_path)
            
            # Reset UI states
            self.last_job_id = None
            self.current_job_path = None
            self.clipboard_source = None 
            self.clipboard_count = 0
            self.clipboard_frame_mode = None
            
            # 🌟 [추가] 변환 및 프리뷰 플래그/예약 상태 초기화
            self.ui_busy_transform = False
            self.ui_busy_preview = False
            self.pending_preview_path = None
            self.pending_preview_id = None
            
            self.update_status(self.t["clip_empty"], "#f3f4f6", "#374151")
            self.update_clipboard_mode_label()
            self.btn_ase_paste.setEnabled(False)
            self.btn_ps_paste.setEnabled(False)
            self.clear_preview()
            
            # 실제 윈도우 클립보드도 완전히 비워서 QTimer가 다시 읽어오는 것을 방지
            try:
                import win32clipboard
                win32clipboard.OpenClipboard()
                win32clipboard.EmptyClipboard()
                win32clipboard.CloseClipboard()
            except:
                pass
            
            size_mb = round(total_size / (1024 * 1024), 2)
            self.log_message(self.t["msg_clean_success"].format(size=size_mb))
            
        except Exception as e:
            self.log_message(self.t["msg_clean_fail"].format(error=str(e)))

    def init_timers(self):
        self.clip_timer = QTimer(self)
        self.clip_timer.timeout.connect(self.poll_clipboard)
        if self._startup_interaction_ready:
            self.clip_timer.start(1000)

    def poll_clipboard(self):
        if not self._startup_interaction_ready or QApplication.activeModalWidget() is not None:
            return
        started = time.perf_counter()
        self.check_clipboard()
        self.check_temp_folder()
        self.check_aseprite_copy_diagnostic()
        self.check_aseprite_paste_diagnostic()
        elapsed_ms = (time.perf_counter() - started) * 1000
        if elapsed_ms > 100:
            self.trace_job("-", "GUI_POLL_SLOW", elapsed_ms=round(elapsed_ms, 3))

    @Slot(str)
    def log_message(self, message):
        self.record_diagnostic(diagnostic_event(self._active_ps_job_id, "GUI", "LOG", message=message))

    def check_aseprite_paste_diagnostic(self):
        path = os.path.join(BRIDGE_DATA_DIR, "logs", "aseprite_paste_diagnostic.json")
        try:
            stat = os.stat(path)
            stamp = (stat.st_mtime_ns, stat.st_size)
            if stamp == getattr(self, "_paste_diagnostic_stamp", None) or stat.st_size > 65536:
                return
            with open(path, encoding="utf-8") as stream:
                report = json.load(stream)
            if not isinstance(report, dict):
                return
            self._paste_diagnostic_stamp = stamp
            guide = self.setup_guide
            if guide is not None and guide._practice_job and report.get("request_nonce") == guide._practice_job[1]:
                clear_guide_paste_request(guide._practice_job[1])
            fields = ("code", "path_equal", "width", "height", "expires", "expected_size",
                      "expected_count", "actual_count", "frame_mode")
            self.trace_job("-", "ASEPRITE_PRACTICE_PASTE_REJECTED",
                           **{key: report[key] for key in fields if key in report})
        except (OSError, ValueError):
            pass

    def check_aseprite_copy_diagnostic(self):
        path = os.path.join(BRIDGE_DATA_DIR, "logs", "aseprite_copy_diagnostic.json")
        try:
            stat = os.stat(path)
            stamp = (stat.st_mtime_ns, stat.st_size)
            if stamp == getattr(self, "_copy_diagnostic_stamp", None) or stat.st_size > 65536:
                return
            with open(path, encoding="utf-8") as stream:
                report = json.load(stream)
            if not isinstance(report, dict):
                return
            self._copy_diagnostic_stamp = stamp
            fields = ("code", "settings_status", "host_is_file", "readable", "host_version")
            self.trace_job("-", "ASEPRITE_COPY_REJECTED", **{key: report.get(key) for key in fields})
            guide = self.setup_guide
            document = report.get("normalized_document")
            if guide is not None and guide._probe_path and not guide.f5_seen and isinstance(document, str):
                expected = os.path.dirname(guide._probe_path).split(os.sep)[-1].removeprefix("ps2ase-copy-")
                if report.get("token") == expected and os.path.normcase(os.path.normpath(document)) == \
                        os.path.normcase(os.path.normpath(guide._probe_path)):
                    guide._practice_f5_issue = True
                    guide.refresh_probe()
        except (OSError, ValueError):
            pass

    def trace_job(self, job_id, state, **details):
        try:
            self.record_diagnostic(diagnostic_event(job_id, "GUI", state, **details))
        except Exception:
            pass

    @Slot(object)
    def record_diagnostic(self, event):
        try:
            event = redact_diagnostic(event)
            try:
                self.diagnostic_log.write(event)
            except Exception:
                pass
            self.diagnostic_records.append(event)
            if event.get("state") == "LOG" or event.get("level") == "ERROR" or self.debug_checkbox.isChecked():
                self.append_diagnostic_line(self.format_diagnostic(event))
        except Exception:
            pass

    def format_diagnostic(self, event):
        level = event.get("level", "INFO" if event["state"] == "LOG" else "DEBUG")
        return (f"[{event['timestamp']}] [{level}] [{event['job_id']}] "
                f"{event['component']}:{event['state']} "
                + json.dumps(event.get("details", {}), ensure_ascii=False))

    def append_diagnostic_line(self, line):
        bar = self.log_console.verticalScrollBar()
        position = bar.value()
        follow = position >= bar.maximum() - 2
        self.log_console.append(line)
        bar.setValue(bar.maximum() if follow else position)

    def refresh_diagnostic_display(self):
        position = self.log_console.verticalScrollBar().value()
        follow = position >= self.log_console.verticalScrollBar().maximum() - 2
        visible = [self.format_diagnostic(e) for e in self.diagnostic_records
                   if e.get("state") == "LOG" or e.get("level") == "ERROR" or self.debug_checkbox.isChecked()]
        self.log_console.setPlainText("\n".join(visible))
        bar = self.log_console.verticalScrollBar()
        bar.setValue(bar.maximum() if follow else position)

    def copy_diagnostic_logs(self):
        QApplication.clipboard().setText(self.log_console.toPlainText())

    def open_diagnostic_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.diagnostic_log.directory))

    def clear_diagnostic_display(self):
        self.diagnostic_records.clear()
        self.log_console.clear()

    def install_exception_logging(self):
        self._old_excepthook = sys.excepthook
        self._old_thread_excepthook = threading.excepthook
        def record_exception(kind, value, tb):
            event = diagnostic_event(self._active_ps_job_id, "Python", "UNHANDLED_EXCEPTION",
                                     traceback="".join(traceback.format_exception(kind, value, tb)))
            event["level"] = "ERROR"
            try:
                self.diagnostic_log.write(event)
            except Exception:
                pass
            try:
                self.diagnostic_received.emit(event)
            except Exception:
                pass
        self._exception_hook = record_exception
        self._thread_exception_hook = lambda args: record_exception(args.exc_type, args.exc_value, args.exc_traceback)
        sys.excepthook = self._exception_hook
        threading.excepthook = self._thread_exception_hook

    def get_align_mode(self):
        if self.radio_absolute.isChecked():
            return "absolute"
        if self.radio_ground_line.isChecked():
            return "ground_line"
        return "center"

    def update_clipboard_align_mode(self):
        try:
            import win32clipboard
            win32clipboard.OpenClipboard()
            try:
                data = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
                payload = json.loads(data)
                if payload.get("signature") != "ase_ps_bridge_payload":
                    return
                if "settings" not in payload or not isinstance(payload["settings"], dict):
                    payload["settings"] = {}
                align_mode = self.get_align_mode()
                payload["settings"]["align_mode"] = align_mode
                payload_str = json.dumps(payload, ensure_ascii=False)
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(payload_str, win32clipboard.CF_UNICODETEXT)
                self.log_message(f"Alignment updated: {align_mode}")
            finally:
                win32clipboard.CloseClipboard()
        except Exception:
            pass

    def get_frame_mode(self):
        if self.radio_frame_folder.isChecked():
            return "folder_frames"
        if self.radio_frame_layer.isChecked():
            return "layer_frames"
        return "normal"

    def get_frame_mode_display(self, mode):
        if mode == "folder_frames":
            return self.t["frame_mode_folder_frames"]
        if mode == "layer_frames":
            return self.t["frame_mode_layer_frames"]
        if mode == "normal":
            return self.t["frame_mode_normal"]
        return None

    def read_job_frame_mode(self, job_path):
        try:
            if not job_path:
                return None
            meta_path = os.path.join(job_path, "metadata.json")
            if not os.path.exists(meta_path):
                return None
            with open(meta_path, "r", encoding="utf-8") as f:
                metadata = json.load(f)
            return metadata.get("frame_mode") or "normal"
        except Exception:
            return "unknown"

    def update_clipboard_mode_label(self):
        if not hasattr(self, "frame_mode_info_label"):
            return
        if self.clipboard_source != "photoshop" or not self.clipboard_frame_mode:
            clip_text = self.t["clipboard_mode_none"]
            self.frame_mode_info_label.setText(f"{self.t['frame_mode_hint']} · {clip_text}")
            return
        display = self.get_frame_mode_display(self.clipboard_frame_mode)
        if not display:
            clip_text = self.t["clipboard_mode_unknown"]
            self.frame_mode_info_label.setText(f"{self.t['frame_mode_hint']} · {clip_text}")
            return
        if self.clipboard_frame_mode != self.get_frame_mode():
            clip_text = self.t["clipboard_mode_mismatch"].format(clip_mode=display)
        else:
            clip_text = self.t["clipboard_mode_current"].format(mode=display)
        self.frame_mode_info_label.setText(f"{self.t['frame_mode_hint']} · {clip_text}")

    def snapshot_copy_inbox(self):
        # Job paths are unique. Anything present before this session belongs to an older
        # run, even if its producer has not finished writing the trigger yet.
        try:
            self.processed_jobs.update(os.listdir(self.temp_dir))
        except FileNotFoundError:
            pass
        except OSError:
            return
        self._copy_inbox_ready = True

    @staticmethod
    def clipboard_sequence():
        import ctypes
        return ctypes.windll.user32.GetClipboardSequenceNumber()

    @staticmethod
    def publish_copy_payload(payload):
        # Qt supplies a Windows OLE data object in one operation; do not empty the
        # user's clipboard before attempting to publish.
        clipboard = QApplication.clipboard()
        clipboard.setText(json.dumps(payload, ensure_ascii=False))
        return clipboard.ownsClipboard()

    def check_temp_folder(self):
        if not self._copy_inbox_ready:
            self.snapshot_copy_inbox()
            return
        try:
            jobs = os.listdir(self.temp_dir)
        except OSError:
            return

        completed = []
        for job_id in jobs:
            if job_id in self.processed_jobs:
                continue
            job_path = os.path.join(self.temp_dir, job_id)
            try:
                with open(os.path.join(job_path, "trigger_copy.json"), encoding="utf-8-sig") as stream:
                    payload = json.load(stream)
                if (not isinstance(payload, dict) or payload.get("signature") != "ase_ps_bridge_payload"
                        or payload.get("job_id") != job_id or payload.get("source_app") not in ("aseprite", "photoshop")):
                    continue
                done_path = os.path.join(job_path, "status_done.json")
                with open(done_path, encoding="utf-8-sig") as stream:
                    done = json.load(stream)
                    ready_at = os.fstat(stream.fileno()).st_mtime_ns
                if (not isinstance(done, dict) or done.get("job_id") != job_id
                        or done.get("status") not in ("done", "success") or type(done.get("layer_count")) is not int
                        or done["layer_count"] <= 0 or not os.path.isfile(os.path.join(job_path, "metadata.json"))):
                    continue
                if setup_probe_name(payload) or payload.get("guide_target"):
                    self.processed_jobs.add(job_id)
                    continue
                # A timed-out Photoshop worker never writes acceptance for that attempt.
                if payload["source_app"] == "photoshop" and os.path.exists(os.path.join(job_path, "active_ps_attempt.txt")):
                    ready_at = max(ready_at, os.stat(os.path.join(job_path, "ps_copy_accepted.txt")).st_mtime_ns)
                completed.append(((ready_at, job_id), job_path, payload))
            except (OSError, ValueError):
                continue

        if not completed:
            return
        order, job_path, payload = max(completed, key=lambda item: item[0])
        visible = {key[1] for key, _, _ in completed}
        if self._last_copy_order is not None and order <= self._last_copy_order:
            self.processed_jobs.update(visible)
            return
        sequence = self.clipboard_sequence()
        if self._failed_copy_publication is not None:
            failed_order, original_sequence = self._failed_copy_publication
            if order <= failed_order and (not original_sequence or sequence != original_sequence):
                self.processed_jobs.update(visible)
                self._last_copy_order = order
                self._failed_copy_publication = None
                return
        payload["settings"] = {"align_mode": self.get_align_mode()}
        try:
            published = self.publish_copy_payload(payload)
        except Exception:
            published = False
        if not published:
            self._failed_copy_publication = (order, sequence)
            return
        self._last_copy_order = order
        self._failed_copy_publication = None
        self.processed_jobs.update(visible)
        if payload["source_app"] == "photoshop":
            self.clipboard_frame_mode = self.read_job_frame_mode(job_path)
            self.update_clipboard_mode_label()

    # 🌟 [신규 추가] Preview 처리 메서드
    def set_preview_image(self, img_bytes):
        self.preview_label.set_image(img_bytes)

    def is_transforming(self):
        return self.ui_busy_transform or (hasattr(self, "transform_worker") and self.transform_worker.isRunning())

    def is_previewing(self):
        return self.ui_busy_preview or (hasattr(self, "preview_worker") and self.preview_worker.isRunning())

    def is_transferring(self):
        return getattr(self, "ui_busy_transfer", False) or \
               (hasattr(self, "ps_worker") and self.ps_worker.isRunning()) or \
               (hasattr(self, "ase_worker") and self.ase_worker.isRunning())

    def update_ui_state(self):
        """Job 유효성 및 모든 워커 상태를 검증하여 일관된 UI 상태 유지"""
        if self.centralWidget():
            self.centralWidget().setEnabled(self._startup_interaction_ready)
        valid_job = (self.last_job_id is not None) and \
                    (self.current_job_path is not None) and \
                    (os.path.exists(self.current_job_path))
        
        transforming = self.is_transforming()
        previewing = self.is_previewing()
        transferring = self.is_transferring() or not self._startup_interaction_ready
        self.btn_clean.setEnabled(not (transferring or transforming or previewing))
        
        # [변환 버튼군] - 파일 수정 작업, 프리뷰 합성, 전송 작업 중일 때 잠금
        can_transform = valid_job and not transforming and not previewing and not transferring
        self.btn_flip_h.setEnabled(can_transform)
        self.btn_flip_v.setEnabled(can_transform)
        self.btn_rotate.setEnabled(can_transform)
        self.btn_undo.setEnabled(can_transform and len(self.undo_stack) > 0)
        self.btn_redo.setEnabled(can_transform and len(self.redo_stack) > 0)
        
        # [복사/붙여넣기 버튼군] - 전송 및 변환 작업 중에는 잠금
        can_transfer = not transferring and not transforming
        self.btn_ps_copy.setEnabled(can_transfer)
        self.btn_ase_copy.setEnabled(can_transfer)
        
        can_paste = valid_job and can_transfer
        self.btn_ase_paste.setEnabled(can_paste and self.clipboard_source == "photoshop")
        self.btn_ps_paste.setEnabled(can_paste and self.clipboard_source == "aseprite")

    def clear_preview(self):
        self.preview_label.clear()
        self.preview_label.setText(self.t["preview_empty"])
        self.update_ui_state()

    def start_preview_generation(self, job_path):
        if not job_path or not os.path.exists(job_path): return
        
        # 이미 실행 중이면 예약만 하고 리턴
        if self.is_previewing():
            self.pending_preview_path = job_path
            self.pending_preview_id = self.last_job_id
            return

        self.ui_busy_preview = True
        self.pending_preview_path = None
        self.pending_preview_id = None
        
        try:
            self.trace_job(os.path.basename(job_path), "PREVIEW_STARTED")
            self.preview_label.setText(self.t.get("msg_generating_preview", "Generating Preview..."))
            self.preview_worker = PreviewGeneratorWorker(job_path, self.last_job_id)
            self.preview_worker.preview_ready.connect(self.on_preview_success)
            self.preview_worker.preview_failed.connect(self.on_preview_failed)
            self.preview_worker.start()
            self.update_ui_state()
        except Exception as e:
            self.log_message(f"⚠️ Preview start failed: {e}")
            self.finish_preview_job()

    def on_preview_success(self, img_bytes, worker_job_id):
        try:
            if worker_job_id == self.last_job_id:
                self.set_preview_image(img_bytes)
        finally:
            self.finish_preview_job()

    def on_preview_failed(self, msg):
        try:
            self.preview_label.setText(self.t.get("msg_preview_failed", "Preview Failed"))
            self.log_message(f"⚠️ Preview error: {msg}")
        finally:
            self.finish_preview_job()

    def finish_preview_job(self):
        self.ui_busy_preview = False
        self.update_ui_state()

        p_path = self.pending_preview_path
        p_id = self.pending_preview_id
        self.pending_preview_path = None
        self.pending_preview_id = None

        if p_path and p_id == self.last_job_id:
            self.start_preview_generation(p_path)

    def check_clipboard(self):
        import win32clipboard
        try:
            win32clipboard.OpenClipboard()
            try:
                data = None
                if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                    data = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
            finally:
                win32clipboard.CloseClipboard()

            if data:
                try:
                    payload = json.loads(data)
                    if isinstance(payload, dict) and payload.get("signature") == "ase_ps_bridge_payload":
                        self.clipboard_empty_count = 0
                        job_id = payload.get("job_id")
                        source = payload.get("source_app", "unknown")
                        count = payload.get("summary", {}).get("layer_count", 0)

                        if job_id != self.last_job_id:
                            self.last_job_id = job_id
                            self.clipboard_source = source
                            self.clipboard_count = count
                            self.current_job_path = payload.get("job_path")
                            self.clipboard_frame_mode = self.read_job_frame_mode(self.current_job_path) if source == "photoshop" else None

                            self.undo_stack.clear()
                            self.redo_stack.clear()
                            self.cur_h, self.cur_v, self.cur_angle = False, False, 0

                            if self.current_job_path and os.path.exists(self.current_job_path):
                                self.start_preview_generation(self.current_job_path)

                            self.update_ui_state()

                            if source == "photoshop":
                                msg = self.t["clip_ready"].format(src="PS", dst="Ase", count=count)
                                self.update_status(msg, "#dbeafe", "#1e40af")
                            elif source == "aseprite":
                                msg = self.t["clip_ready"].format(src="Ase", dst="PS", count=count)
                                self.update_status(msg, "#fef3c7", "#b45309")
                            self.update_clipboard_mode_label()

                            self.log_message(self.t["msg_clip_update"].format(count=count))
                        return
                except: pass
        except Exception:
            return

        if self.setup_guide and self.setup_guide._probe_path and self.current_job_path and os.path.isdir(self.current_job_path):
            return

        if self.last_job_id is not None:
            self.clipboard_empty_count += 1
            path_missing = self.current_job_path and not os.path.exists(self.current_job_path)
            
            if self.clipboard_empty_count >= 5 or path_missing:
                self.last_job_id = None
                self.current_job_path = None
                self.clipboard_source = None
                self.clipboard_count = 0
                self.clipboard_frame_mode = None
                self.undo_stack.clear()
                self.redo_stack.clear()
                self.cur_h, self.cur_v, self.cur_angle = False, False, 0
                self.clipboard_empty_count = 0
                
                self.ui_busy_transform = False
                self.ui_busy_preview = False
                self.pending_preview_path = None
                self.pending_preview_id = None
                
                self.update_status(self.t["clip_empty"], "#f3f4f6", "#374151")
                self.update_clipboard_mode_label()
                self.clear_preview()
                self.log_message("Stale job state cleared.")
                self.trace_job("-", "STALE_CLIPBOARD_CLEARED",
                               reason="job_missing" if path_missing else "clipboard_no_bridge_payload")

    def update_status(self, text, bg_color, text_color):
        self.status_label.setText(text)
        bg, fg = {
            "#f3f4f6": ("#1b1e2b", "#b7b9cb"),
            "#dbeafe": ("#253b36", "#8ed4b4"),
            "#fef3c7": ("#332a25", "#ffd29b"),
        }.get(bg_color, (bg_color, text_color))
        self.status_strip.setStyleSheet(f"QWidget#clipboardStatus {{ background: {bg}; border-radius: 5px; }}")
        self.status_label.setStyleSheet(f"color: {fg}; font-weight: bold;")

    # === 변환(Transform) 안정성 패치 영역 ===
    def handle_flip_h(self):
        if self.is_transforming() or not self.current_job_path: return
        self.undo_stack.append((self.cur_h, self.cur_v, self.cur_angle))
        self.redo_stack.clear()
        self.cur_h = not self.cur_h
        self.execute_worker()

    def handle_flip_v(self):
        if self.is_transforming() or not self.current_job_path: return
        self.undo_stack.append((self.cur_h, self.cur_v, self.cur_angle))
        self.redo_stack.clear()
        self.cur_v = not self.cur_v
        self.execute_worker()

    def handle_rotate(self):
        if self.is_transforming() or not self.current_job_path: return
        self.undo_stack.append((self.cur_h, self.cur_v, self.cur_angle))
        self.redo_stack.clear()
        self.cur_angle = (self.cur_angle + 90) % 360
        self.execute_worker()

    def handle_undo(self):
        if self.is_transforming() or not self.undo_stack: return
        self.redo_stack.append((self.cur_h, self.cur_v, self.cur_angle))
        self.cur_h, self.cur_v, self.cur_angle = self.undo_stack.pop()
        self.execute_worker()

    def handle_redo(self):
        if self.is_transforming() or not self.redo_stack: return
        self.undo_stack.append((self.cur_h, self.cur_v, self.cur_angle))
        self.cur_h, self.cur_v, self.cur_angle = self.redo_stack.pop()
        self.execute_worker()

    def execute_worker(self):
        if not self.current_job_path or not os.path.exists(self.current_job_path): return
        if self.is_transforming(): return

        self.ui_busy_transform = True
        self.update_ui_state()
        
        try:
            self.preview_label.setText(self.t.get("msg_transforming", "Transforming..."))

            self.transform_worker = JobTransformWorker(
                self.current_job_path, 
                self.cur_h, 
                self.cur_v, 
                self.cur_angle
            )
            self.transform_worker.transform_done.connect(self.on_transform_success)
            self.transform_worker.error.connect(self.on_transform_error)
            self.transform_worker.log.connect(self.log_message)
            self.transform_worker.start()
        except Exception as e:
            self.ui_busy_transform = False
            self.update_ui_state()
            self.log_message(f"❌ Transform start failed: {e}")

    def on_transform_success(self):
        """연속적인 Busy 상태 유지를 위해 순서 조정"""
        try:
            # 1. 프리뷰 생성을 먼저 시작 (ui_busy_preview가 True가 됨)
            if self.current_job_path:
                self.start_preview_generation(self.current_job_path)
            
            msg = self.t.get("msg_transform_success", "✅ Transform applied").format(
                h=self.cur_h, v=self.cur_v, a=self.cur_angle
            )
            self.log_message(msg)
        finally:
            # 2. 그 다음 트랜스폼 점유 해제
            self.ui_busy_transform = False
            
            # 3. 마지막으로 UI 갱신 (프리뷰 때문에 변환 버튼은 계속 비활성 유지됨)
            self.update_ui_state()

    def on_transform_error(self, msg):
        self.ui_busy_transform = False
        try:
            err_msg = self.t.get("msg_transform_fail", "❌ Transform failed").format(error=msg)
            self.log_message(err_msg)
            # 하드코딩 제거: 다국어 지원되는 msg_transform_failed 사용
            self.preview_label.setText(self.t.get("msg_transform_failed", "Transform Failed"))
        finally:
            self.update_ui_state()

    # === Actions ===
    def run_ps_copy(self):
        job_id = "bridge_job_" + time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex
        self.trace_job(job_id, "COPY_CLICKED")
        if self.is_transferring() or self.is_transforming():
            self.trace_job(job_id, "COPY_BLOCKED", active_job=self._active_ps_job_id,
                           busy_transfer=self.ui_busy_transfer,
                           ps_running=hasattr(self, "ps_worker") and self.ps_worker.isRunning(),
                           transforming=self.is_transforming())
            self.log_message(self.t["diag_blocked"].format(reason=self.t["diag_wait"]))
            return
        self._active_ps_job_id = job_id
        self._ps_operation = "copy"
        self.trace_job(job_id, "IDLE_TO_STARTING")
        previous = bool(self.last_job_id and self.current_job_path and os.path.isdir(self.current_job_path))
        self.update_status(self.t["copy_previous_preview" if previous else "copy_pending"], "#fef3c7", "#92400e")
        self.ui_busy_transfer = True
        self.update_ui_state()
        
        try:
            self.log_message(self.t["msg_ps_copying"])
            
            self.ps_worker = PhotoshopCLIWorker(
                self.ps_copy_jsx, 
                self.settings.get("photoshop_exe"), 
                job_id, 
                self.temp_dir, 
                self.get_align_mode(),
                self.get_frame_mode(),
                language=self.settings.get("language", "ko"),
                debug=self.debug_checkbox.isChecked()
            )
            self.ps_worker.result_ready.connect(self.on_ps_copy_finished, Qt.QueuedConnection)
            self.ps_worker.finished.connect(self.on_ps_thread_finished, Qt.QueuedConnection)
            self.ps_worker.log.connect(self.log_message, Qt.QueuedConnection)
            self.ps_worker.diagnostic.connect(self.record_diagnostic, Qt.QueuedConnection)
            self.ps_worker.start()
        except Exception as e:
            self.ps_start_failed(e)

    @Slot(bool, str)
    def on_ps_copy_finished(self, success, msg):
        try:
            self.show_copy_result_status(success)
            if not success:
                self.log_message(f"❌ [PS Error] {msg}")
        except Exception:
            pass
        finally:
            self.update_ui_state()

    def show_copy_result_status(self, success):
        previous = bool(self.last_job_id and self.current_job_path and os.path.isdir(self.current_job_path))
        key = "copy_preview_pending" if success else ("copy_failed_retained" if previous else "copy_failed_empty")
        self.update_status(self.t[key], "#dbeafe" if success else "#fef3c7", "#1e40af" if success else "#92400e")

    def ps_start_failed(self, error):
        try:
            if getattr(self, "_ps_operation", None) == "copy":
                self.show_copy_result_status(False)
            self.trace_job(self._active_ps_job_id, "FAILED", traceback=traceback.format_exc())
            self.log_message(f"[PS Error] {error}")
        except Exception:
            pass
        finally:
            worker = getattr(self, "ps_worker", None)
            if worker is None or not worker.isRunning():
                self.trace_job(self._active_ps_job_id, "CLEANUP_STARTED")
                self.ui_busy_transfer = False
                self.trace_job(self._active_ps_job_id, "CLEANUP_COMPLETED")
                self.trace_job(self._active_ps_job_id, "READY_FOR_NEXT_JOB")
                self._active_ps_job_id = None
                if worker is not None:
                    del self.ps_worker
                    worker.deleteLater()
            self.update_ui_state()

    @Slot()
    def on_ps_thread_finished(self):
        worker = self.sender()
        if worker is not getattr(self, "ps_worker", None):
            return
        try:
            if worker.outcome is None:
                self.trace_job(worker.job_id, "FAILED", reason="worker exited without result")
        finally:
            # Native QThread.finished, not the earlier result_ready, owns the busy flag.
            del self.ps_worker
            self.ui_busy_transfer = False
            self._active_ps_job_id = None
            try:
                self.trace_job(worker.job_id, "READY_FOR_NEXT_JOB")
            finally:
                self.update_ui_state()
                worker.deleteLater()

    def run_ase_paste(self):
        if self.is_transferring() or self.is_transforming(): return
        self.ui_busy_transfer = True
        self.update_ui_state()
        
        try:
            self.update_clipboard_align_mode()
            self.log_message(self.t["msg_ase_pasting"])
            self.ase_worker = AsepriteWorker(self.settings.get("aseprite_exe"), self.ase_paste_lua_orig, trigger_hotkey=True)
            self.ase_worker.finished.connect(self.on_ase_paste_finished)
            self.ase_worker.error.connect(self.on_ase_paste_error)
            self.ase_worker.log.connect(self.log_message)
            self.ase_worker.start()
        except Exception as e:
            self.ui_busy_transfer = False
            self.update_ui_state()
            self.log_message(f"❌ [Ase Error] {e}\n{self.t.get('msg_ase_trust_err', '')}")

    def on_ase_paste_finished(self):
        self.ui_busy_transfer = False
        self.update_ui_state()
        
    def on_ase_paste_error(self, e):
        self.ui_busy_transfer = False
        try:
            self.log_message(f"❌ [Ase Error] {e}\n{self.t.get('msg_ase_trust_err', '')}")
        finally:
            self.update_ui_state()

    def run_ase_copy(self):
        if self.is_transferring() or self.is_transforming(): return
        self.ui_busy_transfer = True
        self.update_ui_state()
        
        try:
            self.log_message(self.t["msg_ase_copying"])
            self.ase_worker = AsepriteWorker(self.settings.get("aseprite_exe"), self.ase_copy_lua_orig, trigger_hotkey=True)
            self.ase_worker.finished.connect(self.on_ase_copy_finished)
            self.ase_worker.error.connect(self.on_ase_copy_error)
            self.ase_worker.log.connect(self.log_message)
            self.ase_worker.start()
        except Exception as e:
            self.ui_busy_transfer = False
            self.update_ui_state()
            self.log_message(f"❌ [Ase Error] {e}\n{self.t.get('msg_ase_trust_err', '')}")

    def on_ase_copy_finished(self):
        self.ui_busy_transfer = False
        self.update_ui_state()
        
    def on_ase_copy_error(self, e):
        self.ui_busy_transfer = False
        try:
            self.log_message(f"❌ [Ase Error] {e}\n{self.t.get('msg_ase_trust_err', '')}")
        finally:
            self.update_ui_state()

    def run_ps_paste(self):
        if self.is_transferring() or self.is_transforming():
            self.log_message(self.t["diag_wait"])
            return
        if not self.last_job_id:
            self.log_message(self.t["err_no_ase_clip"])
            return

        self.ui_busy_transfer = True
        self._ps_operation = "paste"
        self._active_ps_job_id = self.last_job_id
        self.update_ui_state()
        
        try:
            self.log_message(self.t["msg_ps_pasting"])

            self.ps_worker = PhotoshopCLIWorker(
                self.ps_paste_jsx, 
                self.settings.get("photoshop_exe"), 
                self.last_job_id, 
                self.temp_dir, 
                self.get_align_mode(),
                language=self.settings.get("language", "ko")
            )
            self.ps_worker.result_ready.connect(self.on_ps_paste_finished, Qt.QueuedConnection)
            self.ps_worker.finished.connect(self.on_ps_thread_finished, Qt.QueuedConnection)
            self.ps_worker.log.connect(self.log_message, Qt.QueuedConnection)
            self.ps_worker.diagnostic.connect(self.record_diagnostic, Qt.QueuedConnection)
            self.ps_worker.start()
        except Exception as e:
            self.ps_start_failed(e)

    @Slot(bool, str)
    def on_ps_paste_finished(self, success, msg):
        try:
            if success:
                self.log_message(self.t["msg_ps_success"])
            else:
                self.log_message(f"❌ [PS Error] {msg}")
        except Exception:
            pass
        finally:
            self.update_ui_state()

    def closeEvent(self, event):
        """종료 시 실행 중인 워커 안전하게 종료"""
        if hasattr(self, "ps_worker") and self.ps_worker.isRunning():
            self.log_message(self.t["diag_wait"])
            event.ignore()
            return
        self._startup_closing = True
        if self.setup_guide:
            self.setup_guide.reject()
        if hasattr(self, "_startup_handoff_timer"):
            self._startup_handoff_timer.stop()
        if hasattr(self, "_startup_dialog_timer"):
            self._startup_dialog_timer.stop()
        if hasattr(self, "transform_worker") and self.transform_worker.isRunning():
            self.transform_worker.wait(1000)
        if hasattr(self, "preview_worker") and self.preview_worker.isRunning():
            self.preview_worker.wait(1000)
        if sys.excepthook is getattr(self, "_exception_hook", None):
            sys.excepthook = self._old_excepthook
        if threading.excepthook is getattr(self, "_thread_exception_hook", None):
            threading.excepthook = self._old_thread_excepthook
        self.diagnostic_log.close()
        super().closeEvent(event)

class SourceStartupWindow(QWidget):
    """A layout-based Qt splash without QSplashScreen's mapped-window wait."""
    def __init__(self, pixmap):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint)
        self.setWindowTitle(PRODUCT_NAME)
        self.setFixedSize(pixmap.size())
        self.setStyleSheet("background-color: #24272b; color: #e5e7eb;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 12)
        layout.setSpacing(0)
        image = QLabel()
        image.setPixmap(pixmap.copy(0, 0, pixmap.width(), 140))
        layout.addWidget(image)
        self.status = QLabel()
        self.status.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.status, 1)

    def showMessage(self, text, alignment=None, color=None):
        self.status.setText(text)

    def message(self):
        return self.status.text()


class StartupSplash:
    """Use the onefile bootloader window, or a Qt fallback for source runs."""
    def __init__(self, app):
        self.app = app
        self.language = QLocale.system().name().split("_")[0]
        self.boot = None
        self.widget = None
        self.closed = False
        try:
            import pyi_splash
            if pyi_splash.is_alive():
                self.boot = pyi_splash
        except Exception:
            pass
        if self.boot is None:
            pixmap = QPixmap(get_resource_path("bridge_splash.png"))
            if pixmap.isNull():
                pixmap = QPixmap(460, 200)
                pixmap.fill(QColor("#24272b"))
            self.widget = SourceStartupWindow(pixmap)
            self.widget.show()
            screen = self.widget.screen() or app.primaryScreen()
            if screen:
                self.widget.move(screen.availableGeometry().center() - self.widget.rect().center())
        self.update("startup_starting")

    def update(self, stage, language=None):
        if stage is None:
            self.close()
            return
        if self.closed:
            return
        if language:
            self.language = language
        text = LANG.get(self.language, LANG["en"])[stage]
        if self.widget:
            self.widget.showMessage(text, Qt.AlignBottom | Qt.AlignHCenter, QColor("#e5e7eb"))
            self.app.processEvents(QEventLoop.ExcludeUserInputEvents)
        # The bootloader bitmap uses a single honest 'Starting...' message;
        # no extracted file names, fake percentage, or second splash window.

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.boot:
            try:
                self.boot.close()
            except Exception:
                pass
        if self.widget:
            self.widget.close()
            self.widget.deleteLater()

    def finish(self, window):
        self.close()
        started = time.perf_counter()
        timer = QTimer(window)
        window._startup_handoff_timer = timer

        def handoff():
            # pyi_splash.close() sends IPC; the other process may not have
            # destroyed its Tk window yet. Poll actual ownership, not a delay.
            try:
                pending = self.boot is not None and bootloader_splash_visible()
                if pending:
                    if time.perf_counter() - started > 5:
                        raise RuntimeError("Bootloader splash did not close")
                    return
                timer.stop()
                window._startup_ui_ready = True
                window.trace_job("-", "STARTUP_SPLASH_CLOSED")
                dialog_timer = QTimer(window)
                window._startup_dialog_timer = dialog_timer
                dialog_timer.setSingleShot(True)
                dialog_timer.timeout.connect(lambda: window.show_startup_dialogs())
                dialog_timer.start(0)
            except Exception:
                timer.stop()
                window.trace_job("-", "STARTUP_HANDOFF_FAILED", traceback=traceback.format_exc())
                QMessageBox.critical(window, PRODUCT_NAME, window.t["startup_failed"])
                window.close()

        timer.timeout.connect(handoff)
        timer.start(0)


def bootloader_splash_visible():
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    import ctypes
    from ctypes import wintypes
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    parent_pid = os.getppid()
    found = []

    def visit(hwnd, unused):
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == parent_pid and user.IsWindowVisible(hwnd):
            name = ctypes.create_unicode_buffer(128)
            user.GetClassNameW(hwnd, name, len(name))
            if name.value.startswith("Tk"):
                found.append(True)
        return True

    user.EnumWindows(callback_type(visit), 0)
    return bool(found)


def create_main_window(app):
    splash = StartupSplash(app)
    try:
        window = BridgeApp(startup_progress=splash.update)
        window.update_ui_state()
        window.show()
        splash.finish(window)
        window.trace_job("-", "STARTUP_READY",
                         script_entry_to_window_ms=round((time.perf_counter() - _STARTUP_ENTERED) * 1000, 1))
        return window
    finally:
        splash.close()


if __name__ == "__main__":
    # 윈도우 작업표시줄 아이콘 강제 적용 (Python 기본 아이콘 덮어쓰기)
    import ctypes
    myappid = 'southpawgames.bridgepro.1.1'
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except:
        pass

    app = QApplication(sys.argv)
    app.setApplicationDisplayName(PRODUCT_NAME)
    app.setStyle("Fusion")
    apply_workspace_theme(app)
    
    # 앱 전체 기본 아이콘 설정 (Taskbar 및 모든 창)
    from PySide6.QtGui import QIcon
    icon_path = get_resource_path("bridge_icon.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    try:
        window = create_main_window(app)
    except Exception:
        traceback.print_exc()
        language = QLocale.system().name().split("_")[0]
        QMessageBox.critical(None, PRODUCT_NAME, LANG.get(language, LANG["en"])["startup_failed"])
        sys.exit(1)
    sys.exit(app.exec())
