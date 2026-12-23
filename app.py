import re
import sys
import time
import requests
from PySide6.QtCore import Qt, QThread, Signal, QRect
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    QTabBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

STATUS_MAP = {
    -2: "UNREADABLE",
    -1: "UNKNOWN",
    0: "OFFLINE",
    1: "ONLINE",
    2: "BUSY",
}

VIEW_ENDPOINTS = [
    "/camera/image",
    "/camera/gray",
    "/camera/hsv",
    "/camera/process",
]


class ClickableVideoLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class ColorTabWidget(QWidget):
    rule_submitted = Signal(str, str, list, list)
    rule_deleted = Signal(str)

    def __init__(
        self,
        key: str,
        name: str = "",
        min_vals: list[int] | None = None,
        max_vals: list[int] | None = None,
        locked: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.key = key
        self.is_registered = False
        self.setObjectName(self.key)

        layout = QVBoxLayout(self)

        self.label_name = QLabel("Nombre:")
        self.lineEdit_name = QLineEdit(self)
        self.lineEdit_name.setPlaceholderText(self.key)
        if name:
            self.lineEdit_name.setText(name)

        self.label_min = QLabel("Mínimo:")
        self.lineEdit_min = QLineEdit(self)
        self.lineEdit_min.setPlaceholderText("0, 0, 0")
        if min_vals is not None:
            self.lineEdit_min.setText(", ".join(str(v) for v in min_vals))

        self.label_max = QLabel("Máximo:")
        self.lineEdit_max = QLineEdit(self)
        self.lineEdit_max.setPlaceholderText("180, 255, 255")
        if max_vals is not None:
            self.lineEdit_max.setText(", ".join(str(v) for v in max_vals))

        spacer = QSpacerItem(20, 40, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        self.action_button = QPushButton("Agregar", self)
        self.action_button.clicked.connect(self._on_button_clicked)

        row_name = QHBoxLayout()
        row_name.addWidget(self.label_name)
        row_name.addWidget(self.lineEdit_name)

        row_min = QHBoxLayout()
        row_min.addWidget(self.label_min)
        row_min.addWidget(self.lineEdit_min)

        row_max = QHBoxLayout()
        row_max.addWidget(self.label_max)
        row_max.addWidget(self.lineEdit_max)

        layout.addLayout(row_name)
        layout.addLayout(row_min)
        layout.addLayout(row_max)
        layout.addWidget(self.action_button)
        layout.addItem(spacer)

        self.set_locked(locked)

    def set_locked(self, locked: bool) -> None:
        self.is_registered = locked
        self.lineEdit_name.setEnabled(not locked)
        self.lineEdit_min.setEnabled(not locked)
        self.lineEdit_max.setEnabled(not locked)
        self.action_button.setText("Eliminar" if locked else "Agregar")

    def _parse_triplet(self, text: str, default: list[int]) -> list[int]:
        parts = [p.strip() for p in text.split(",") if p.strip()]
        if len(parts) != 3:
            return default
        try:
            return [max(0, min(255, int(v))) for v in parts]
        except ValueError:
            return default

    def _on_button_clicked(self) -> None:
        if self.is_registered:
            self.rule_deleted.emit(self.key)
            return

        name = self.lineEdit_name.text().strip() or self.key
        min_vals = self._parse_triplet(self.lineEdit_min.text(), [0, 0, 0])
        max_vals = self._parse_triplet(self.lineEdit_max.text(), [180, 255, 255])
        self.rule_submitted.emit(self.key, name, min_vals, max_vals)


class CameraSubscriberThread(QThread):
    state_updated = Signal(int, int, str)
    frame_updated = Signal(QImage)
    meta_updated = Signal(dict)
    connection_error = Signal(str)

    def __init__(self, api_url: str = "http://localhost:3000", parent=None):
        super().__init__(parent)
        self.api_url = api_url.rstrip("/")
        self.active_endpoint = VIEW_ENDPOINTS[0]
        self._running = True
        self._session = requests.Session()

    def set_endpoint(self, endpoint: str) -> None:
        self.active_endpoint = endpoint

    def run(self) -> None:
        last_aux_check = 0.0
        current_status = -1

        while self._running:
            now = time.monotonic()
            try:
                if now - last_aux_check >= 0.35:
                    state = self._session.get(f"{self.api_url}/camera/state", timeout=0.5).json()
                    current_status = state.get("status", -1)
                    self.state_updated.emit(
                        state.get("id", -1),
                        current_status,
                        state.get("name", "Unknown"),
                    )

                    meta_resp = self._session.get(f"{self.api_url}/meta", timeout=0.5)
                    if meta_resp.status_code == 200:
                        self.meta_updated.emit(meta_resp.json())

                    last_aux_check = now

                if current_status == 1:
                    resp = self._session.get(f"{self.api_url}{self.active_endpoint}", timeout=0.5)
                    if resp.status_code == 200 and resp.content:
                        image = QImage.fromData(resp.content, "JPG")
                        if not image.isNull():
                            self.frame_updated.emit(image)
                else:
                    self.frame_updated.emit(QImage())
                    self.msleep(100)

            except requests.RequestException as exc:
                self.connection_error.emit(f"Sin conexión con el servidor: {exc}")
                self.msleep(500)

        self._session.close()

    def stop(self) -> None:
        self._running = False
        self.wait()


class CameraViewer(QWidget):
    def __init__(self):
        super().__init__()
        self.api_url = "http://localhost:3000"
        self.view_index = 0
        self.tab_counter = 0
        self.camera_text = "Esperando cámara..."

        self.setWindowTitle("Imagen")
        self.resize(1100, 500)

        self.info_label = QLabel("Estado: Conectado a espera de datos...")
        self.info_label.setObjectName("info_label")
        self.info_label.setWordWrap(True)

        line1 = QFrame()
        line1.setGeometry(QRect(200, 300, 110, 3))
        line1.setFrameShape(QFrame.Shape.HLine)
        line1.setFrameShadow(QFrame.Shadow.Sunken)

        line2 = QFrame()
        line2.setGeometry(QRect(200, 300, 110, 3))
        line2.setFrameShape(QFrame.Shape.HLine)
        line2.setFrameShadow(QFrame.Shadow.Sunken)

        self.label_title_1 = QLabel("COLOR")
        self.tabWidget = QTabWidget()
        self.tabWidget.setTabsClosable(True)
        self.tabWidget.setTabPosition(QTabWidget.TabPosition.West)

        self._init_tabs_from_server()

        self.tabWidget.currentChanged.connect(self.on_tab_changed)
        self.tabWidget.tabCloseRequested.connect(self.on_tab_close_requested)

        self.label_scan = QLabel("Escaneo: 0 elementos")
        self.label_scan.setObjectName("label_scan")

        layout_1 = QVBoxLayout()
        layout_1.addWidget(self.info_label)
        layout_1.addWidget(line1)
        layout_1.addWidget(self.label_title_1)
        layout_1.addWidget(self.tabWidget)
        layout_1.addWidget(line2)
        layout_1.addWidget(self.label_scan)

        self.video_label = ClickableVideoLabel("Sin señal de video")
        self.video_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.video_label.setMinimumSize(640, 480)
        self.video_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.video_label.clicked.connect(self.cycle_video_source)

        layout = QHBoxLayout()
        layout.addLayout(layout_1)
        layout.addWidget(self.video_label, stretch=1)
        self.setLayout(layout)

        self.subscriber = CameraSubscriberThread(api_url=self.api_url)
        self.subscriber.state_updated.connect(self.on_state_updated)
        self.subscriber.frame_updated.connect(self.on_frame_updated)
        self.subscriber.meta_updated.connect(self.on_meta_updated)
        self.subscriber.connection_error.connect(self.on_connection_error)
        self.subscriber.start()

    def _create_color_tab(
        self,
        key: str | None = None,
        name: str = "",
        min_vals: list[int] | None = None,
        max_vals: list[int] | None = None,
        locked: bool = False,
    ) -> ColorTabWidget:
        if key is None:
            key = f"COL{self.tab_counter}"
            self.tab_counter += 1
        else:
            match = re.search(r"(\d+)$", key)
            if match:
                self.tab_counter = max(self.tab_counter, int(match.group(1)) + 1)

        widget = ColorTabWidget(
            key=key,
            name=name,
            min_vals=min_vals,
            max_vals=max_vals,
            locked=locked,
            parent=self,
        )
        widget.rule_submitted.connect(self.send_color_rule)
        widget.rule_deleted.connect(self.delete_color_rule_from_button)
        return widget

    def _hide_plus_close_button(self) -> None:
        plus_index = self.tabWidget.count() - 1
        tab_bar = self.tabWidget.tabBar()
        tab_bar.setTabButton(plus_index, QTabBar.ButtonPosition.RightSide, None)
        tab_bar.setTabButton(plus_index, QTabBar.ButtonPosition.LeftSide, None)

    def _init_tabs_from_server(self) -> None:
        existing_rules = {}
        try:
            resp = requests.get(f"{self.api_url}/recognizer/colors", timeout=1.0)
            if resp.status_code == 200:
                existing_rules = resp.json()
        except requests.RequestException:
            pass

        if existing_rules:
            for key, rule in existing_rules.items():
                title = rule.get("name", key)
                tab = self._create_color_tab(
                    key=key,
                    name=title,
                    min_vals=rule.get("min", [0, 0, 0]),
                    max_vals=rule.get("max", [180, 255, 255]),
                    locked=True,
                )
                self.tabWidget.addTab(tab, title)
        else:
            first_tab = self._create_color_tab()
            self.tabWidget.addTab(first_tab, first_tab.key)

        self.tabWidget.addTab(QWidget(), "+")
        self._hide_plus_close_button()

    def _find_tab_by_key(self, key: str) -> tuple[int, ColorTabWidget | None]:
        for i in range(self.tabWidget.count() - 1):
            widget = self.tabWidget.widget(i)
            if isinstance(widget, ColorTabWidget) and widget.key == key:
                return i, widget
        return -1, None

    def _request_delete_rule(self, key: str) -> bool:
        try:
            resp = requests.delete(f"{self.api_url}/recognizer/colors/{key}", timeout=1.0)
            return resp.status_code == 200
        except requests.RequestException as exc:
            self.info_label.setText(f"Error al eliminar regla: {exc}")
            return False

    def on_tab_changed(self, index: int) -> None:
        plus_index = self.tabWidget.count() - 1
        if index == plus_index:
            self.tabWidget.blockSignals(True)
            new_tab = self._create_color_tab()
            self.tabWidget.insertTab(plus_index, new_tab, new_tab.key)
            self.tabWidget.setCurrentIndex(plus_index)
            self._hide_plus_close_button()
            self.tabWidget.blockSignals(False)

    def on_tab_close_requested(self, index: int) -> None:
        plus_index = self.tabWidget.count() - 1
        if index == plus_index:
            return

        widget = self.tabWidget.widget(index)
        if isinstance(widget, ColorTabWidget) and widget.is_registered:
            if not self._request_delete_rule(widget.key):
                return

        self.tabWidget.blockSignals(True)
        self.tabWidget.removeTab(index)
        if widget is not None:
            widget.deleteLater()

        if self.tabWidget.count() == 1:
            fallback = self._create_color_tab()
            self.tabWidget.insertTab(0, fallback, fallback.key)

        new_plus_index = self.tabWidget.count() - 1
        self.tabWidget.setCurrentIndex(min(index, new_plus_index - 1))
        self._hide_plus_close_button()
        self.tabWidget.blockSignals(False)

    def send_color_rule(self, key: str, name: str, min_vals: list[int], max_vals: list[int]) -> None:
        payload = {"key": key, "name": name, "min": min_vals, "max": max_vals}
        try:
            resp = requests.post(f"{self.api_url}/recognizer/colors", json=payload, timeout=1.0)
            if resp.status_code == 200:
                idx, widget = self._find_tab_by_key(key)
                if widget is not None:
                    widget.set_locked(True)
                    self.tabWidget.setTabText(idx, name)
        except requests.RequestException as exc:
            self.info_label.setText(f"Error al enviar regla: {exc}")

    def delete_color_rule_from_button(self, key: str) -> None:
        if not self._request_delete_rule(key):
            return
        idx, widget = self._find_tab_by_key(key)
        if widget is not None:
            widget.set_locked(False)
            self.tabWidget.setTabText(idx, key)

    def cycle_video_source(self) -> None:
        self.view_index = (self.view_index + 1) % len(VIEW_ENDPOINTS)
        endpoint = VIEW_ENDPOINTS[self.view_index]
        self.subscriber.set_endpoint(endpoint)
        self.info_label.setText(f"{self.camera_text}\nVista: {endpoint}")

    def on_state_updated(self, cam_id: int, status: int, name: str) -> None:
        status_text = STATUS_MAP.get(status, "UNKNOWN")
        endpoint = VIEW_ENDPOINTS[self.view_index]
        self.camera_text = f"{cam_id} - {name} ({status_text})"
        self.info_label.setText(f"{self.camera_text}\nVista: {endpoint}")

    def on_meta_updated(self, meta: dict) -> None:
        total = meta.get("total", 0)
        counts = meta.get("counts", {})
        details = ", ".join(f"{k}: {v}" for k, v in counts.items())
        summary = f"Escaneo: {total} elementos"
        if details:
            summary += f"\n({details})"
        self.label_scan.setText(summary)

    def on_frame_updated(self, image: QImage) -> None:
        if image.isNull():
            self.video_label.clear()
            self.video_label.setText("Sin señal de video")
            return

        pixmap = QPixmap.fromImage(image)
        scaled = pixmap.scaled(
            self.video_label.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        self.video_label.setPixmap(scaled)

    def on_connection_error(self, message: str) -> None:
        self.info_label.setText("")
        self.video_label.clear()
        self.video_label.setText("Servidor desconectado")

    def closeEvent(self, event) -> None:
        self.subscriber.stop()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    viewer = CameraViewer()
    with open("app.qss", "r") as f:
        app.setStyleSheet(f.read())
    viewer.show()
    sys.exit(app.exec())
