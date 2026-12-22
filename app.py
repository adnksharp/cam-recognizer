import sys
import time
import requests
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QHBoxLayout, QWidget, QSizePolicy, QSpacerItem

STATUS_MAP = {
    -2: "UNREADABLE",
    -1: "UNKNOWN",
    0: "OFFLINE",
    1: "ONLINE",
    2: "BUSY",
}


class CameraSubscriberThread(QThread):
    state_updated = Signal(int, int, str)
    frame_updated = Signal(QImage)
    connection_error = Signal(str)

    def __init__(self, api_url: str = "http://localhost:3000", parent=None):
        super().__init__(parent)
        self.api_url = api_url.rstrip("/")
        self._running = True
        self._session = requests.Session()

    def run(self) -> None:
        last_state_check = 0.0
        current_status = -1

        while self._running:
            now = time.monotonic()
            try:
                if now - last_state_check >= 0.5:
                    state = self._session.get(f"{self.api_url}/camera/state", timeout=0.5).json()
                    current_status = state.get("status", -1)
                    self.state_updated.emit(
                        state.get("id", -1),
                        current_status,
                        state.get("name", "Unknown"),
                    )
                    last_state_check = now

                if current_status == 1:
                    resp = self._session.get(f"{self.api_url}/camera/image", timeout=0.5)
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
        self.setWindowTitle("Cámara")
        self.resize(1100, 600)

        self.info_label = QLabel("Estado: Conectado a espera de datos...")
        self.info_label.setWordWrap(True)
        self.info_label.setMaximumWidth(350)

        self.spacer = QSpacerItem(20, 40, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)

        layout_1 = QVBoxLayout()
        layout_1.addWidget(self.info_label)
        layout_1.addItem(self.spacer)

        self.video_label = QLabel("Sin señal de video")
        self.video_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.video_label.setMinimumSize(640, 480)

        layout = QHBoxLayout()
        layout.addLayout(layout_1)
        layout.addWidget(self.video_label, stretch=1)
        self.setLayout(layout)

        self.subscriber = CameraSubscriberThread(api_url="http://localhost:3000")
        self.subscriber.state_updated.connect(self.on_state_updated)
        self.subscriber.frame_updated.connect(self.on_frame_updated)
        self.subscriber.connection_error.connect(self.on_connection_error)
        self.subscriber.start()

    def on_state_updated(self, cam_id: int, status: int, name: str) -> None:
        status_text = STATUS_MAP.get(status, "UNKNOWN")
        self.info_label.setText(f"{cam_id} - {name} ({status_text})")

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
    viewer.show()
    sys.exit(app.exec())
