from datetime import datetime, timezone
import signal
import sys
import time
import cv2
import numpy as np
import requests


def extract_reference_contour(image_bytes: bytes) -> np.ndarray | None:
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
    if img is None:
        return None

    if img.ndim == 3 and img.shape[2] == 4:
        mask = img[:, :, 3]
    else:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
        _, mask = cv2.threshold(gray, 240, 255, cv2.THRESH_BINARY_INV)

    kernel = np.ones((7, 7), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    return max(contours, key=cv2.contourArea)


def color_from_hue(hsv_min: list[int], hsv_max: list[int]) -> tuple[int, int, int]:
    h_mid = int((hsv_min[0] + hsv_max[0]) / 2) % 180
    swatch = np.uint8([[[h_mid, 230, 230]]])
    bgr = cv2.cvtColor(swatch, cv2.COLOR_HSV2BGR)[0][0]
    return int(bgr[0]), int(bgr[1]), int(bgr[2])


class ColorRecognizerService:
    def __init__(self, api_url: str = "http://localhost:3000", jpeg_quality: int = 75):
        self.api_url = api_url.rstrip("/")
        self.jpeg_quality = jpeg_quality
        self._objects_cache: dict[str, dict] = {}
        self._colors_cache: dict = {}
        self._close_kernel = np.ones((9, 9), np.uint8)
        self._kernel = np.ones((5, 5), np.uint8)
        self._running = True
        self._session = requests.Session()
        self._last_rules_fetch = 0.0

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

    def _refresh_rules(self) -> None:
        now = time.monotonic()
        if now - self._last_rules_fetch < 0.4:
            return
        try:
            resp_c = self._session.get(f"{self.api_url}/recognizer/colors", timeout=0.5)
            if resp_c.status_code == 200:
                self._colors_cache = resp_c.json()

            resp_o = self._session.get(f"{self.api_url}/recognizer/objects", timeout=0.5)
            if resp_o.status_code == 200:
                server_objects = resp_o.json()
                for stale_key in list(self._objects_cache.keys()):
                    if stale_key not in server_objects:
                        del self._objects_cache[stale_key]

                for key, info in server_objects.items():
                    if key not in self._objects_cache:
                        img_resp = self._session.get(
                            f"{self.api_url}/recognizer/objects/{key}/image", timeout=1.0
                        )
                        if img_resp.status_code == 200 and img_resp.content:
                            contour = extract_reference_contour(img_resp.content)
                            if contour is not None:
                                self._objects_cache[key] = {
                                    "name": info.get("name", key),
                                    "contour": contour,
                                }
                    else:
                        self._objects_cache[key]["name"] = info.get("name", key)

            self._last_rules_fetch = now
        except requests.RequestException:
            pass

    def match_object_shape(
        self, contour: np.ndarray, max_distance: float = 0.15
    ) -> str | None:
        best_name = None
        best_score = max_distance

        for entry in self._objects_cache.values():
            score = cv2.matchShapes(entry["contour"], contour, cv2.CONTOURS_MATCH_I1, 0.0)
            if score < best_score:
                best_score = score
                best_name = entry["name"]

        return best_name

    def process_frame(self, frame: np.ndarray) -> None:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        composite = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

        counts: dict[str, int] = {}
        elements: list[dict] = []
        has_object_templates = len(self._objects_cache) > 0

        for key, rule in self._colors_cache.items():
            label = rule.get("name", key)
            lower = np.array(rule.get("min", [0, 0, 0]), dtype=np.uint8)
            upper = np.array(rule.get("max", [180, 255, 255]), dtype=np.uint8)
            box_color = color_from_hue(lower.tolist(), upper.tolist())

            mask = cv2.inRange(hsv, lower, upper)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self._close_kernel)
            mask = cv2.dilate(mask, self._kernel)

            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            valid_mask = np.zeros_like(mask)

            for contour in contours:
                area = cv2.contourArea(contour)
                if area <= 400:
                    continue

                if has_object_templates:
                    matched_object = self.match_object_shape(contour)
                    if matched_object is None:
                        continue
                    tag = f"{matched_object} {label}"
                else:
                    matched_object = None
                    tag = label

                cv2.drawContours(valid_mask, [contour], -1, 255, thickness=cv2.FILLED)
                counts[tag] = counts.get(tag, 0) + 1

                x, y, w, h = cv2.boundingRect(contour)
                cv2.rectangle(composite, (x, y), (x + w, y + h), box_color, 2)
                cv2.putText(
                    composite,
                    tag,
                    (x, max(y - 6, 15)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    box_color,
                    2,
                )

                elements.append(
                    {
                        "object": matched_object,
                        "color": label,
                        "tag": tag,
                        "area": round(float(area), 2),
                        "bbox": {"x": int(x), "y": int(y), "w": int(w), "h": int(h)},
                        "center": {"x": int(x + w // 2), "y": int(y + h // 2)},
                    }
                )

            # Resalta en color original únicamente los objetos validados sobre el fondo gris
            composite = np.where(valid_mask[:, :, None] > 0, frame, composite)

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
            self._refresh_rules()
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
