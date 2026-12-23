from datetime import datetime, timezone
import signal
import sys
import time
import cv2
import numpy as np
import requests


def color_from_hue(hsv_min: list[int], hsv_max: list[int]) -> tuple[int, int, int]:
    """Calcula un color BGR representativo a partir del tono HSV promedio."""
    h_mid = int((hsv_min[0] + hsv_max[0]) / 2) % 180
    swatch = np.uint8([[[h_mid, 230, 230]]])
    bgr = cv2.cvtColor(swatch, cv2.COLOR_HSV2BGR)[0][0]
    return int(bgr[0]), int(bgr[1]), int(bgr[2])


class ColorRecognizerService:
    def __init__(self, api_url: str = "http://localhost:3000", jpeg_quality: int = 75):
        self.api_url = api_url.rstrip("/")
        self.jpeg_quality = jpeg_quality
        self._running = True
        self._session = requests.Session()
        self._kernel = np.ones((5, 5), np.uint8)
        self._colors_cache: dict = {}
        self._last_colors_fetch = 0.0

    def _encode_jpeg(self, image: np.ndarray) -> bytes:
        params = [int(cv2.IMWRITE_JPEG_QUALITY), self.jpeg_quality]
        ok, buf = cv2.imencode(".jpg", image, params)
        return buf.tobytes() if ok else b""

    def _post_image(self, endpoint: str, image: np.ndarray) -> None:
        raw = self._encode_jpeg(image)
        if not raw:
            return
        try:
            self._session.post(
                f"{self.api_url}{endpoint}",
                data=raw,
                headers={"Content-Type": "image/jpeg"},
                timeout=0.8,
            )
        except requests.RequestException:
            pass

    def _refresh_colors(self) -> None:
        now = time.monotonic()
        if now - self._last_colors_fetch < 0.4:
            return
        try:
            resp = self._session.get(f"{self.api_url}/recognizer/colors", timeout=0.5)
            if resp.status_code == 200:
                self._colors_cache = resp.json()
                self._last_colors_fetch = now
        except requests.RequestException:
            pass

    def process_frame(self, frame: np.ndarray) -> None:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

        # Base en escala de grises con 3 canales para resaltar figuras en color
        composite = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

        counts = {}
        elements = []

        for key, rule in self._colors_cache.items():
            label = rule.get("name", key)
            lower = np.array(rule.get("min", [0, 0, 0]), dtype=np.uint8)
            upper = np.array(rule.get("max", [180, 255, 255]), dtype=np.uint8)

            mask = cv2.inRange(hsv, lower, upper)
            mask = cv2.dilate(mask, self._kernel)

            # Copia los píxeles originales de color sobre el fondo gris donde la máscara es activa
            composite = np.where(mask[:, :, None] > 0, frame, composite)

            contours, _ = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
            box_color = color_from_hue(lower.tolist(), upper.tolist())
            detected_for_rule = 0

            for contour in contours:
                area = cv2.contourArea(contour)
                if area <= 300:
                    continue

                detected_for_rule += 1
                x, y, w, h = cv2.boundingRect(contour)
                cv2.rectangle(composite, (x, y), (x + w, y + h), box_color, 2)
                cv2.putText(
                    composite,
                    label,
                    (x, max(y - 6, 15)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    box_color,
                    2,
                )

                elements.append(
                    {
                        "key": key,
                        "name": label,
                        "area": round(float(area), 2),
                        "bbox": {"x": int(x), "y": int(y), "w": int(w), "h": int(h)},
                        "center": {"x": int(x + w // 2), "y": int(y + h // 2)},
                    }
                )

            counts[label] = detected_for_rule

        self._post_image("/camera/gray", gray)
        self._post_image("/camera/hsv", hsv)
        self._post_image("/camera/process", composite)

        meta_payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "total": len(elements),
            "counts": counts,
            "elements": elements,
        }
        try:
            self._session.post(f"{self.api_url}/meta", json=meta_payload, timeout=0.5)
        except requests.RequestException:
            pass

    def run(self) -> None:
        while self._running:
            self._refresh_colors()
            try:
                resp = self._session.get(f"{self.api_url}/camera/image", timeout=0.8)
                if resp.status_code != 200 or not resp.content:
                    time.sleep(0.05)
                    continue

                arr = np.frombuffer(resp.content, dtype=np.uint8)
                frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if frame is not None:
                    self.process_frame(frame)
            except requests.RequestException:
                time.sleep(0.3)

        self._session.close()

    def stop(self) -> None:
        self._running = False


if __name__ == "__main__":
    service = ColorRecognizerService(api_url="http://localhost:3000")

    def handle_signal(signum, frame):
        service.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)
    service.run()
