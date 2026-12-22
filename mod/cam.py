import errno
import os
import signal
import sys
import threading
import time
import cv2
import requests

CAMERA_UNKNOWN = -1
CAMERA_UNREADABLE = -2
CAMERA_OFFLINE = 0
CAMERA_ONLINE = 1
CAMERA_BUSY = 2


def get_device_name(index: int) -> str:
    sysfs_path = f"/sys/class/video4linux/video{index}/name"
    if os.path.exists(sysfs_path):
        with open(sysfs_path, "r", encoding="utf-8") as f:
            return f.read().strip()
    return f"Camera {index}"


def check_device_busy(index: int) -> bool:
    dev_path = f"/dev/video{index}"
    if not os.path.exists(dev_path):
        return False
    try:
        fd = os.open(dev_path, os.O_RDWR | os.O_NONBLOCK)
        os.close(fd)
        return False
    except OSError as exc:
        return exc.errno == errno.EBUSY


class CameraMonitor:
    def __init__(self, api_url: str = "http://localhost:3000", max_index: int = 5):
        self.api_url = api_url.rstrip("/")
        self.max_index = max_index
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._session = requests.Session()
        self._last_state = (None, None, None)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._push_state(-1, CAMERA_OFFLINE, "Unknown")
        self._push_raw_jpeg(b"")
        self._session.close()

    def _push_state(self, cam_id: int, status: int, name: str) -> None:
        current_state = (cam_id, status, name)
        if current_state == self._last_state:
            return

        endpoints = [
            ("/camera/id", {"id": cam_id}),
            ("/camera/status", {"status": status}),
            ("/camera/name", {"name": name}),
        ]
        for path, payload in endpoints:
            try:
                self._session.post(f"{self.api_url}{path}", json=payload, timeout=1.0)
            except requests.RequestException:
                return

        self._last_state = current_state

    def _push_raw_jpeg(self, raw_bytes: bytes) -> None:
        try:
            self._session.post(
                f"{self.api_url}/camera/image",
                data=raw_bytes,
                headers={"Content-Type": "image/jpeg"},
                timeout=1.0,
            )
        except requests.RequestException:
            pass

    def _open_mjpeg_stream(self, index: int):
        cap = cv2.VideoCapture(index, cv2.CAP_V4L2)
        if not cap.isOpened():
            cap.release()
            return None, False

        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)

        ret, frame = cap.read()
        if not ret or frame is None:
            cap.release()
            return None, True

        return cap, False

    def _scan_cameras(self):
        found_unreadable = False
        found_busy = False

        for index in range(self.max_index):
            if self._stop_event.is_set():
                return None, -1

            if check_device_busy(index):
                found_busy = True
                self._push_state(index, CAMERA_BUSY, get_device_name(index))
                continue

            cap, opened_but_failed = self._open_mjpeg_stream(index)
            if cap is None:
                if opened_but_failed:
                    found_unreadable = True
                    self._push_state(index, CAMERA_UNREADABLE, get_device_name(index))
                continue

            self._push_state(index, CAMERA_ONLINE, get_device_name(index))
            return cap, index

        if not found_unreadable and not found_busy:
            self._push_state(-1, CAMERA_OFFLINE, "Unknown")

        return None, -1

    def _worker_loop(self) -> None:
        cap = None
        active_index = -1
        consecutive_failures = 0

        while not self._stop_event.is_set():
            if cap is None:
                cap, active_index = self._scan_cameras()
                if cap is None:
                    self._stop_event.wait(1.0)
                    continue

            ret, raw_frame = cap.read()
            if not ret or raw_frame is None:
                consecutive_failures += 1
                if consecutive_failures >= 5:
                    self._push_state(active_index, CAMERA_UNREADABLE, get_device_name(active_index))
                    self._push_raw_jpeg(b"")
                    cap.release()
                    cap = None
                    active_index = -1
                    consecutive_failures = 0
                continue

            consecutive_failures = 0
            self._push_raw_jpeg(raw_frame.tobytes())

        if cap is not None:
            cap.release()


if __name__ == "__main__":
    monitor = CameraMonitor(api_url="http://localhost:3000", max_index=5)

    def handle_signal(signum, frame):
        monitor.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    monitor.start()
    while True:
        time.sleep(1.0)
