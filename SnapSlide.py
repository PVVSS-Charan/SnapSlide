##import math
##import os
##import queue
##import time
##import urllib.request
##from collections import deque
##
##import cv2
##import mediapipe as mp
##import numpy as np
##import pyautogui
##from mediapipe.tasks import python as mp_python
##from mediapipe.tasks.python import vision
##
##try:
##    import sounddevice as sd
##except ImportError:
##    sd = None
##
##pyautogui.PAUSE = 0.05
##pyautogui.FAILSAFE = False
##
##MODEL_PATH = r"D:\hand_landmarker.task"
##MODEL_URL = (
##    "https://huggingface.co/litert-community/MediaPipe-HandLandmarker-Full/"
##    "resolve/main/hand_landmarker.task"
##)
##
##HAND_CONNECTIONS = [
##    (0, 1), (1, 2), (2, 3), (3, 4),
##    (0, 5), (5, 6), (6, 7), (7, 8),
##    (5, 9), (9, 10), (10, 11), (11, 12),
##    (9, 13), (13, 14), (14, 15), (15, 16),
##    (13, 17), (17, 18), (18, 19), (19, 20),
##    (0, 17),
##]
##
### Palm swipe settings (slower, shorter, more relaxed swipes)
##SWIPE_HISTORY_SEC = 0.55
##SWIPE_MIN_DELTA_X = 0.10
##
### Zoom settings (thumb tip 4 to index tip 8 distance delta)
##ZOOM_COOLDOWN_SEC = 0.14 #0.35
##ZOOM_DELTA_THRESHOLD = 0.020  #0.045
##
### Scroll settings
##SCROLL_SENSITIVITY = 420
##SCROLL_DEADZONE_Y = 0.012
##
### Cursor move settings (mapped to primary screen)
##SCREEN_W, SCREEN_H = pyautogui.size()
##CURSOR_SMOOTHING = 0.35
##CURSOR_MARGIN = 0.15  # Inner normalized box mapped to full screen
##
### Audio snap detector settings (high-pass filtered to reject room rumble & speech)
##SAMPLE_RATE = 16000
##AUDIO_BLOCK_SIZE = 1024
##HIGHPASS_CUTOFF_HZ = 2500.0
##SNAP_PEAK_THRESHOLD = 0.08
##SNAP_CREST_FACTOR = 3.8
##SNAP_DEBOUNCE_SEC = 0.16
##DOUBLE_SNAP_WINDOW_SEC = 1.00
##REQUIRE_HAND_FOR_SNAP = False
##
##MODES = ["SLIDES", "ZOOM", "SCROLL", "MOVE"]
##
##audio_queue = queue.Queue(maxsize=32)
##latest_mic_peak = 0.0
##_hp_prev_x = 0.0
##_hp_prev_y = 0.0
##
##
##def ensure_model():
##    if os.path.exists(MODEL_PATH):
##        return
##    print("Downloading hand_landmarker.task to D:\\ ...")
##    urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
##
##
##def get_distance(p1, p2):
##    return math.hypot(p2.x - p1.x, p2.y - p1.y)
##
##
##def is_fist(landmarks):
##    tips = [8, 12, 16, 20]
##    pips = [6, 10, 14, 18]
##    folded = sum(1 for t, p in zip(tips, pips) if landmarks[t].y > landmarks[p].y)
##    return folded == 4
##
##
##def get_palm_label(landmarks):
##    if is_fist(landmarks):
##        return "FIST"
##    if get_distance(landmarks[4], landmarks[12]) < 0.042:
##        return "PINCH"
##    return "PALM"
##
##
##def draw_landmarks(img, landmarks):
##    h, w, _ = img.shape
##    points = [(int(lm.x * w), int(lm.y * h)) for lm in landmarks]
##    for start, end in HAND_CONNECTIONS:
##        cv2.line(img, points[start], points[end], (0, 255, 255), 2)
##    for x, y in points:
##        cv2.circle(img, (x, y), 4, (0, 255, 0), -1)
##
##
##def draw_pose_badge(img, label, mode):
##    palette = {
##        "FIST": (0, 140, 255),
##        "PINCH": (255, 180, 0),
##        "PALM": (0, 200, 0),
##    }
##    bg = palette.get(label, (70, 70, 70))
##    text = f"{mode} | {label}"
##    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
##    x2 = img.shape[1] - 15
##    x1 = x2 - tw - 20
##    y1 = 55
##    y2 = y1 + th + 14
##    cv2.rectangle(img, (x1, y1), (x2, y2), bg, -1)
##    cv2.rectangle(img, (x1, y1), (x2, y2), (255, 255, 255), 1)
##    cv2.putText(
##        img, text, (x1 + 10, y2 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2
##    )
##
##
##def highpass_filter(mono, cutoff_hz=HIGHPASS_CUTOFF_HZ, sample_rate=SAMPLE_RATE):
##    global _hp_prev_x, _hp_prev_y
##    rc = 1.0 / (2.0 * math.pi * cutoff_hz)
##    dt = 1.0 / sample_rate
##    alpha = rc / (rc + dt)
##
##    filtered = np.empty_like(mono, dtype=np.float32)
##    prev_x = _hp_prev_x
##    prev_y = _hp_prev_y
##    for i in range(len(mono)):
##        x = float(mono[i])
##        y = alpha * (prev_y + x - prev_x)
##        filtered[i] = y
##        prev_x = x
##        prev_y = y
##
##    _hp_prev_x = prev_x
##    _hp_prev_y = prev_y
##    return filtered
##
##
##def audio_callback(indata, frames, time_info, status):
##    global latest_mic_peak
##    if status:
##        return
##    mono = indata[:, 0].astype(np.float32)
##    hp = highpass_filter(mono)
##
##    peak = float(np.max(np.abs(hp)))
##    rms = float(np.sqrt(np.mean(hp ** 2))) + 1e-6
##    crest = peak / rms
##    latest_mic_peak = peak
##
##    raw_rms = float(np.sqrt(np.mean(mono ** 2))) + 1e-6
##    is_transient = (
##        (peak >= SNAP_PEAK_THRESHOLD)
##        and (crest >= SNAP_CREST_FACTOR)
##        and (raw_rms < 0.35)
##    )
##
##    if is_transient and not audio_queue.full():
##        audio_queue.put_nowait(time.monotonic())
##
##
##def start_audio_stream():
##    if sd is None:
##        print("Audio backup disabled: 'sounddevice' is not installed.")
##        return None
##    try:
##        stream = sd.InputStream(
##            samplerate=SAMPLE_RATE,
##            channels=1,
##            dtype="float32",
##            blocksize=AUDIO_BLOCK_SIZE,
##            callback=audio_callback,
##        )
##        stream.start()
##        print("Audio backup active (high-pass filtered): 1 snap = Next, 2 snaps = Prev.")
##        return stream
##    except Exception as exc:
##        print(f"Audio backup disabled (microphone unavailable): {exc}")
##        return None
##
##
##def resolve_snap_action(pending_snaps, now_mono, last_action_time, cooldown, is_locked):
##    while not audio_queue.empty():
##        ts = audio_queue.get_nowait()
##        if not pending_snaps or (ts - pending_snaps[-1]) >= SNAP_DEBOUNCE_SEC:
##            pending_snaps.append(ts)
##            print(f"[MIC] Snap detected! Pending count: {len(pending_snaps)}")
##
##    while pending_snaps and (now_mono - pending_snaps[0]) > (DOUBLE_SNAP_WINDOW_SEC + 0.35):
##        pending_snaps.pop(0)
##
##    if is_locked or (time.time() - last_action_time <= cooldown) or not pending_snaps:
##        return None
##
##    if len(pending_snaps) >= 2 and (pending_snaps[1] - pending_snaps[0]) <= DOUBLE_SNAP_WINDOW_SEC:
##        pending_snaps.pop(0)
##        pending_snaps.pop(0)
##        return "prev"
##
##    if (now_mono - pending_snaps[0]) >= DOUBLE_SNAP_WINDOW_SEC:
##        pending_snaps.pop(0)
##        return "next"
##
##    return None
##
##
##def draw_mic_meter(img, peak, threshold):
##    bar_x, bar_y, bar_w, bar_h = 15, 55, 220, 14
##    cv2.rectangle(img, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h), (50, 50, 50), -1)
##    fill_w = int(min(peak, 1.0) * bar_w)
##    fill_color = (0, 255, 0) if peak >= threshold else (180, 180, 180)
##    cv2.rectangle(img, (bar_x, bar_y), (bar_x + fill_w, bar_y + bar_h), fill_color, -1)
##    thresh_x = bar_x + int(min(threshold, 1.0) * bar_w)
##    cv2.line(img, (thresh_x, bar_y - 3), (thresh_x, bar_y + bar_h + 3), (0, 0, 255), 2)
##    cv2.putText(
##        img, f"Mic: {peak:.2f}", (bar_x + bar_w + 10, bar_y + 12),
##        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1,
##    )
##
##
##def zoom_step(direction):
##    pyautogui.keyDown("ctrl")
##    try:
##        pyautogui.press("=" if direction == "in" else "-")
##    finally:
##        pyautogui.keyUp("ctrl")
##
##
##def map_hand_to_screen(palm_x, palm_y, prev_sx, prev_sy):
##    span = max(0.2, 1.0 - 2.0 * CURSOR_MARGIN)
##    nx = (palm_x - CURSOR_MARGIN) / span
##    ny = (palm_y - CURSOR_MARGIN) / span
##    nx = max(0.0, min(1.0, nx))
##    ny = max(0.0, min(1.0, ny))
##    target_x = nx * SCREEN_W
##    target_y = ny * SCREEN_H
##    sx = prev_sx + (target_x - prev_sx) * CURSOR_SMOOTHING
##    sy = prev_sy + (target_y - prev_sy) * CURSOR_SMOOTHING
##    return sx, sy
##
##
##def main():
##    ensure_model()
##
##    base_options = mp_python.BaseOptions(model_asset_path=MODEL_PATH)
##    options = vision.HandLandmarkerOptions(
##        base_options=base_options,
##        running_mode=vision.RunningMode.VIDEO,
##        num_hands=1,
##        min_hand_detection_confidence=0.75,
##        min_tracking_confidence=0.75,
##    )
##    landmarker = vision.HandLandmarker.create_from_options(options)
##    audio_stream = start_audio_stream()
##
##    cap = cv2.VideoCapture(0)
##    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
##    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
##
##    mode_idx = 0
##    palm_history = deque()
##    last_action_time = 0.0
##    last_zoom_time = 0.0
##    prev_pinch_dist = None
##    prev_scroll_y = None
##    cursor_x, cursor_y = pyautogui.position()
##
##    cooldown = 1.0
##    is_locked = False
##    pending_snaps = []
##    status_text = "Active: SLIDES (m=mode, q=quit)"
##    status_color = (0, 255, 0)
##    start_time = time.monotonic()
##
##    print("Gesture Slide Controller Started! Press 'm' to switch mode, 'q' to quit.")
##
##    try:
##        while True:
##            success, img = cap.read()
##            if not success:
##                break
##
##            img = cv2.flip(img, 1)
##            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
##            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
##
##            now_mono = time.monotonic()
##            timestamp_ms = int((now_mono - start_time) * 1000)
##            results = landmarker.detect_for_video(mp_image, timestamp_ms)
##            current_time = time.time()
##            mode = MODES[mode_idx]
##
##            hand_triggered = False
##            hand_label = "PALM"
##            hand_visible = bool(results.hand_landmarks)
##
##            if results.hand_landmarks:
##                lm = results.hand_landmarks[0]
##                draw_landmarks(img, lm)
##                hand_label = get_palm_label(lm)
##
##                if hand_label == "FIST":
##                    palm_history.clear()
##                    prev_pinch_dist = None
##                    prev_scroll_y = None
##                    if current_time - last_action_time > 1.5:
##                        is_locked = not is_locked
##                        pending_snaps.clear()
##                        last_action_time = current_time
##                        status_text = (
##                            "LOCKED (Make fist to unlock)"
##                            if is_locked
##                            else f"Active: {mode} (m=mode, q=quit)"
##                        )
##                        status_color = (0, 0, 255) if is_locked else (0, 255, 0)
##                        hand_triggered = True
##                elif not is_locked:
##                    palm_x, palm_y = lm[9].x, lm[9].y
##
##                    if mode == "SLIDES" and (current_time - last_action_time > cooldown):
##                        palm_history.append((now_mono, palm_x))
##                        while palm_history and (now_mono - palm_history[0][0]) > SWIPE_HISTORY_SEC:
##                            palm_history.popleft()
##
##                        if len(palm_history) >= 2:
##                            delta_x = palm_x - palm_history[0][1]
##                            if delta_x > SWIPE_MIN_DELTA_X:
##                                pyautogui.press("right")
##                                status_text = "Action: PALM SWIPE RIGHT -> Next Slide"
##                                print("[CAM] Palm Swipe Right -> Next")
##                                last_action_time = current_time
##                                palm_history.clear()
##                                hand_triggered = True
##                            elif delta_x < -SWIPE_MIN_DELTA_X:
##                                pyautogui.press("left")
##                                status_text = "Action: PALM SWIPE LEFT -> Prev Slide"
##                                print("[CAM] Palm Swipe Left -> Prev")
##                                last_action_time = current_time
##                                palm_history.clear()
##                                hand_triggered = True
##
##                        if not hand_triggered and hand_label == "PINCH":
##                            pyautogui.press("right")
##                            status_text = "Action: PINCH -> Next Slide"
##                            print("[CAM] Pinch -> Next")
##                            last_action_time = current_time
##                            palm_history.clear()
##                            hand_triggered = True
##
##                    elif mode == "ZOOM":
##                        dist = get_distance(lm[4], lm[8])
##                        if prev_pinch_dist is not None and (now_mono - last_zoom_time) > ZOOM_COOLDOWN_SEC:
##                            delta = dist - prev_pinch_dist
##                            if delta > ZOOM_DELTA_THRESHOLD:
##                                zoom_step("in")
##                                last_zoom_time = now_mono
##                                status_text = "Action: ZOOM IN (Ctrl + =)"
##                                print("[CAM] Zoom In")
##                                hand_triggered = True
##                            elif delta < -ZOOM_DELTA_THRESHOLD:
##                                zoom_step("out")
##                                last_zoom_time = now_mono
##                                status_text = "Action: ZOOM OUT (Ctrl + -)"
##                                print("[CAM] Zoom Out")
##                                hand_triggered = True
##                        prev_pinch_dist = dist
##
##                    elif mode == "SCROLL":
##                        if prev_scroll_y is not None:
##                            dy = palm_y - prev_scroll_y
##                            if abs(dy) > SCROLL_DEADZONE_Y:
##                                clicks = int(-dy * SCROLL_SENSITIVITY)
##                                if clicks != 0:
##                                    pyautogui.scroll(clicks)
##                                    status_text = f"Action: SCROLL ({clicks:+d})"
##                                    hand_triggered = True
##                        prev_scroll_y = palm_y
##
##                    elif mode == "MOVE":
##                        cursor_x, cursor_y = map_hand_to_screen(palm_x, palm_y, cursor_x, cursor_y)
##                        pyautogui.moveTo(int(cursor_x), int(cursor_y), _pause=False)
##                        status_text = f"MOVE -> ({int(cursor_x)}, {int(cursor_y)})"
##                        if hand_label == "PINCH" and (current_time - last_action_time > 0.6):
##                            pyautogui.click()
##                            last_action_time = current_time
##                            status_text = "Action: CLICK"
##                            hand_triggered = True
##            else:
##                palm_history.clear()
##                prev_pinch_dist = None
##                prev_scroll_y = None
##
##            snap_allowed_by_hand = (not REQUIRE_HAND_FOR_SNAP) or hand_visible
##            if mode == "SLIDES" and not hand_triggered and snap_allowed_by_hand:
##                snap_action = resolve_snap_action(
##                    pending_snaps, now_mono, last_action_time, cooldown, is_locked
##                )
##                if snap_action == "next":
##                    pyautogui.press("right")
##                    status_text = "Action: 1 SNAP -> Next Slide"
##                    print("[MIC] 1 Snap -> Next")
##                    last_action_time = current_time
##                elif snap_action == "prev":
##                    pyautogui.press("left")
##                    status_text = "Action: 2 SNAPS -> Prev Slide"
##                    print("[MIC] 2 Snaps -> Prev")
##                    last_action_time = current_time
##
##            cv2.rectangle(img, (0, 0), (640, 45), (30, 30, 30), -1)
##            cv2.putText(
##                img, status_text, (15, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.68, status_color, 2
##            )
##            if audio_stream is not None:
##                draw_mic_meter(img, latest_mic_peak, SNAP_PEAK_THRESHOLD)
##            if results.hand_landmarks:
##                draw_pose_badge(img, hand_label, mode)
##
##            cv2.imshow("Gesture Slide Controller (m=mode, q=quit)", img)
##            key = cv2.waitKey(1) & 0xFF
##            if key == ord("q"):
##                break
##            if key == ord("m") and not is_locked:
##                mode_idx = (mode_idx + 1) % len(MODES)
##                mode = MODES[mode_idx]
##                palm_history.clear()
##                prev_pinch_dist = None
##                prev_scroll_y = None
##                status_text = f"Active: {mode} (m=mode, q=quit)"
##                print(f"[MODE] Switched to {mode}")
##    finally:
##        cap.release()
##        cv2.destroyAllWindows()
##        landmarker.close()
##        if audio_stream is not None:
##            audio_stream.stop()
##            audio_stream.close()
##
##
##if __name__ == "__main__":
##    main()

import math
import os
import queue
import time
import urllib.request
from collections import deque

import cv2
import mediapipe as mp
import numpy as np
import pyautogui
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

try:
    import sounddevice as sd
except ImportError:
    sd = None

pyautogui.PAUSE = 0.02
pyautogui.FAILSAFE = False

MODEL_PATH = r"D:\hand_landmarker.task"
MODEL_URL = (
    "https://huggingface.co/litert-community/MediaPipe-HandLandmarker-Full/"
    "resolve/main/hand_landmarker.task"
)

HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20),
    (0, 17),
]

# Palm swipe settings (slower, shorter, more relaxed swipes)
SWIPE_HISTORY_SEC = 0.55
SWIPE_MIN_DELTA_X = 0.10

# Hold-to-toggle fist lock (no auto-unlock; must hold >= 3.0s)
FIST_LOCK_HOLD_SEC = 3.0
FIST_TOGGLE_COOLDOWN_SEC = 1.2

# Unique hands-free mode-switch gesture: hold thumb (4) to pinky (20) for 3.0s
ENABLE_GESTURE_MODE_SWITCH = True
MODE_CYCLE_HOLD_SEC = 3.0
THUMB_PINKY_MAX_DIST = 0.055

# ZOOM settings (kept untouched at ~1/5th intensity)
ZOOM_COOLDOWN_SEC = 0.70
ZOOM_DELTA_THRESHOLD = 0.100
ZOOM_SMOOTHING = 0.12

# SCROLL settings (Level 2 hold speed & distance; release/center stops immediately)
SCROLL_NEUTRAL_Y = 0.50
SCROLL_HOLD_BAND = 0.050
SCROLL_HOLD_CLICKS_PER_SEC = 56.0
SCROLL_MAX_STEP = 24
SCROLL_HOLD_STRENGTH_CAP = 2.0
SCROLL_DEADZONE_HOLD = 0.012

# MOVE settings (ultra-stable One-Euro + spike clamp + 1.0s pinch-hold to open)
SCREEN_W, SCREEN_H = pyautogui.size()
CURSOR_MARGIN = 0.16
CURSOR_GAIN = 2.45
CURSOR_MIN_CUTOFF = 0.65
CURSOR_BETA = 0.009
CURSOR_DERIV_CUTOFF = 0.75
CURSOR_DEADZONE_PX = 4.5
CURSOR_MAX_STEP_PX = 140.0
PINCH_OPEN_HOLD_SEC = 1.0
PINCH_RELEASE_GRACE_SEC = 0.14
PINCH_DEBOUNCE_SEC = 0.18
FREEZE_CURSOR_DURING_PINCH_HOLD = True

# Audio snap detector settings (high-pass filtered to reject room rumble & speech)
SAMPLE_RATE = 16000
AUDIO_BLOCK_SIZE = 1024
HIGHPASS_CUTOFF_HZ = 2500.0
SNAP_PEAK_THRESHOLD = 0.08
SNAP_CREST_FACTOR = 3.8
SNAP_DEBOUNCE_SEC = 0.16
DOUBLE_SNAP_WINDOW_SEC = 1.00
REQUIRE_HAND_FOR_SNAP = False

MODES = ["SLIDES", "ZOOM", "SCROLL", "MOVE"]

audio_queue = queue.Queue(maxsize=32)
latest_mic_peak = 0.0
_hp_prev_x = 0.0
_hp_prev_y = 0.0


class LowPassFilter:
    def __init__(self, alpha=0.5):
        self.alpha = alpha
        self.y = None
        self.s = None

    def filter(self, value, alpha=None):
        if alpha is not None:
            self.alpha = alpha
        if self.y is None:
            self.y = value
            self.s = value
            return value
        self.s = value
        self.y = self.alpha * value + (1.0 - self.alpha) * self.y
        return self.y

    def reset(self):
        self.y = None
        self.s = None


class OneEuroFilter2D:
    """Adaptive smoothing: heavy tremor damping at rest, fluid catch-up on sweeps."""

    def __init__(self, min_cutoff=0.65, beta=0.009, d_cutoff=0.75):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.x_filter = LowPassFilter()
        self.y_filter = LowPassFilter()
        self.dx_filter = LowPassFilter()
        self.dy_filter = LowPassFilter()
        self.last_time = None

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2.0 * math.pi * max(cutoff, 1e-3))
        return 1.0 / (1.0 + tau / max(dt, 1e-4))

    def reset(self):
        self.x_filter.reset()
        self.y_filter.reset()
        self.dx_filter.reset()
        self.dy_filter.reset()
        self.last_time = None

    def filter(self, x, y, timestamp):
        if self.last_time is None:
            self.last_time = timestamp
            return self.x_filter.filter(x, 1.0), self.y_filter.filter(y, 1.0)

        dt = max(1e-4, min(0.1, timestamp - self.last_time))
        self.last_time = timestamp

        prev_x = self.x_filter.s if self.x_filter.s is not None else x
        prev_y = self.y_filter.s if self.y_filter.s is not None else y

        dx = (x - prev_x) / dt
        dy = (y - prev_y) / dt

        d_alpha = self._alpha(self.d_cutoff, dt)
        edx = self.dx_filter.filter(dx, d_alpha)
        edy = self.dy_filter.filter(dy, d_alpha)

        cutoff_x = self.min_cutoff + self.beta * abs(edx)
        cutoff_y = self.min_cutoff + self.beta * abs(edy)

        fx = self.x_filter.filter(x, self._alpha(cutoff_x, dt))
        fy = self.y_filter.filter(y, self._alpha(cutoff_y, dt))
        return fx, fy


def ensure_model():
    if os.path.exists(MODEL_PATH):
        return
    print("Downloading hand_landmarker.task to D:\\ ...")
    urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)


def get_distance(p1, p2):
    return math.hypot(p2.x - p1.x, p2.y - p1.y)


def count_extended_fingers(landmarks):
    pairs = [(8, 6), (12, 10), (16, 14), (20, 18)]
    return sum(1 for tip, pip in pairs if landmarks[tip].y < landmarks[pip].y - 0.025)


def is_fist(landmarks):
    return count_extended_fingers(landmarks) == 0


def is_thumb_pinky_cycle(landmarks):
    return get_distance(landmarks[4], landmarks[20]) < THUMB_PINKY_MAX_DIST


def get_palm_label(landmarks):
    if is_fist(landmarks):
        return "FIST"
    if is_thumb_pinky_cycle(landmarks):
        return "CYCLE"
    if get_distance(landmarks[4], landmarks[12]) < 0.042:
        return "PINCH"
    return "PALM"


def draw_landmarks(img, landmarks):
    h, w, _ = img.shape
    points = [(int(lm.x * w), int(lm.y * h)) for lm in landmarks]
    for start, end in HAND_CONNECTIONS:
        cv2.line(img, points[start], points[end], (0, 255, 255), 2)
    for x, y in points:
        cv2.circle(img, (x, y), 4, (0, 255, 0), -1)


def draw_pose_badge(img, label, mode, is_locked):
    if is_locked:
        bg = (0, 0, 220)
        text = f"LOCKED | {mode}"
    else:
        palette = {
            "FIST": (0, 140, 255),
            "CYCLE": (220, 80, 220),
            "PINCH": (255, 180, 0),
            "PALM": (0, 200, 0),
        }
        bg = palette.get(label, (70, 70, 70))
        text = f"{mode} | {label}"
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
    x2 = img.shape[1] - 15
    x1 = x2 - tw - 20
    y1 = 55
    y2 = y1 + th + 14
    cv2.rectangle(img, (x1, y1), (x2, y2), bg, -1)
    cv2.rectangle(img, (x1, y1), (x2, y2), (255, 255, 255), 1)
    cv2.putText(
        img, text, (x1 + 10, y2 - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2
    )


def draw_hold_progress(img, label, progress, target_sec, color):
    if progress <= 0.0:
        return
    bar_x, bar_y, bar_w, bar_h = 15, 80, 270, 16
    cv2.rectangle(img, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h), (40, 40, 40), -1)
    fill_w = int(min(1.0, progress) * bar_w)
    cv2.rectangle(img, (bar_x, bar_y), (bar_x + fill_w, bar_y + bar_h), color, -1)
    cv2.rectangle(img, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h), (255, 255, 255), 1)
    cv2.putText(
        img,
        f"{label}: {progress * target_sec:.1f}s / {target_sec:.1f}s",
        (bar_x + 8, bar_y + 13),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.42,
        (255, 255, 255),
        1,
    )


def draw_scroll_zone(img, palm_y):
    h, w, _ = img.shape
    top_y = int((SCROLL_NEUTRAL_Y - SCROLL_HOLD_BAND) * h)
    bot_y = int((SCROLL_NEUTRAL_Y + SCROLL_HOLD_BAND) * h)
    cv2.line(img, (0, top_y), (w, top_y), (0, 255, 255), 1)
    cv2.line(img, (0, bot_y), (w, bot_y), (0, 255, 255), 1)
    cv2.putText(img, "HOLD SCROLL DOWN (LVL 2)", (15, top_y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
    cv2.putText(img, "HOLD SCROLL UP (LVL 2)", (15, bot_y + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)
    if palm_y is not None:
        py = int(palm_y * h)
        cv2.line(img, (w - 90, py), (w - 15, py), (0, 255, 0), 2)


def highpass_filter(mono, cutoff_hz=HIGHPASS_CUTOFF_HZ, sample_rate=SAMPLE_RATE):
    global _hp_prev_x, _hp_prev_y
    rc = 1.0 / (2.0 * math.pi * cutoff_hz)
    dt = 1.0 / sample_rate
    alpha = rc / (rc + dt)

    filtered = np.empty_like(mono, dtype=np.float32)
    prev_x = _hp_prev_x
    prev_y = _hp_prev_y
    for i in range(len(mono)):
        x = float(mono[i])
        y = alpha * (prev_y + x - prev_x)
        filtered[i] = y
        prev_x = x
        prev_y = y

    _hp_prev_x = prev_x
    _hp_prev_y = prev_y
    return filtered


def audio_callback(indata, frames, time_info, status):
    global latest_mic_peak
    if status:
        return
    mono = indata[:, 0].astype(np.float32)
    hp = highpass_filter(mono)

    peak = float(np.max(np.abs(hp)))
    rms = float(np.sqrt(np.mean(hp ** 2))) + 1e-6
    crest = peak / rms
    latest_mic_peak = peak

    raw_rms = float(np.sqrt(np.mean(mono ** 2))) + 1e-6
    is_transient = (
        (peak >= SNAP_PEAK_THRESHOLD)
        and (crest >= SNAP_CREST_FACTOR)
        and (raw_rms < 0.35)
    )

    if is_transient and not audio_queue.full():
        audio_queue.put_nowait(time.monotonic())


def start_audio_stream():
    if sd is None:
        print("Audio backup disabled: 'sounddevice' is not installed.")
        return None
    try:
        stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            blocksize=AUDIO_BLOCK_SIZE,
            callback=audio_callback,
        )
        stream.start()
        print("Audio backup active (high-pass filtered): 1 snap = Next, 2 snaps = Prev.")
        return stream
    except Exception as exc:
        print(f"Audio backup disabled (microphone unavailable): {exc}")
        return None


def resolve_snap_action(pending_snaps, now_mono, last_action_time, cooldown, is_locked):
    while not audio_queue.empty():
        ts = audio_queue.get_nowait()
        if not pending_snaps or (ts - pending_snaps[-1]) >= SNAP_DEBOUNCE_SEC:
            pending_snaps.append(ts)
            print(f"[MIC] Snap detected! Pending count: {len(pending_snaps)}")

    while pending_snaps and (now_mono - pending_snaps[0]) > (DOUBLE_SNAP_WINDOW_SEC + 0.35):
        pending_snaps.pop(0)

    if is_locked or (time.time() - last_action_time <= cooldown) or not pending_snaps:
        return None

    if len(pending_snaps) >= 2 and (pending_snaps[1] - pending_snaps[0]) <= DOUBLE_SNAP_WINDOW_SEC:
        pending_snaps.pop(0)
        pending_snaps.pop(0)
        return "prev"

    if (now_mono - pending_snaps[0]) >= DOUBLE_SNAP_WINDOW_SEC:
        pending_snaps.pop(0)
        return "next"

    return None


def draw_mic_meter(img, peak, threshold):
    bar_x, bar_y, bar_w, bar_h = 15, 55, 220, 14
    cv2.rectangle(img, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h), (50, 50, 50), -1)
    fill_w = int(min(peak, 1.0) * bar_w)
    fill_color = (0, 255, 0) if peak >= threshold else (180, 180, 180)
    cv2.rectangle(img, (bar_x, bar_y), (bar_x + fill_w, bar_y + bar_h), fill_color, -1)
    thresh_x = bar_x + int(min(threshold, 1.0) * bar_w)
    cv2.line(img, (thresh_x, bar_y - 3), (thresh_x, bar_y + bar_h + 3), (0, 0, 255), 2)
    cv2.putText(
        img, f"Mic: {peak:.2f}", (bar_x + bar_w + 10, bar_y + 12),
        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1,
    )


def zoom_step(direction):
    pyautogui.keyDown("ctrl")
    try:
        pyautogui.press("=" if direction == "in" else "-")
    finally:
        pyautogui.keyUp("ctrl")


def map_hand_to_screen_raw(palm_x, palm_y):
    span = max(0.2, 1.0 - 2.0 * CURSOR_MARGIN)
    nx = (palm_x - CURSOR_MARGIN) / span
    ny = (palm_y - CURSOR_MARGIN) / span
    nx = 0.5 + (nx - 0.5) * CURSOR_GAIN
    ny = 0.5 + (ny - 0.5) * CURSOR_GAIN
    clamped = (nx < 0.0) or (nx > 1.0) or (ny < 0.0) or (ny > 1.0)
    nx = max(0.0, min(1.0, nx))
    ny = max(0.0, min(1.0, ny))
    return nx * SCREEN_W, ny * SCREEN_H, clamped


def clamp_cursor_step(prev_x, prev_y, target_x, target_y, max_step):
    dx = target_x - prev_x
    dy = target_y - prev_y
    dist = math.hypot(dx, dy)
    if dist <= max_step or dist == 0.0:
        return target_x, target_y
    scale = max_step / dist
    return prev_x + dx * scale, prev_y + dy * scale


def main():
    ensure_model()

    base_options = mp_python.BaseOptions(model_asset_path=MODEL_PATH)
    options = vision.HandLandmarkerOptions(
        base_options=base_options,
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1,
        min_hand_detection_confidence=0.75,
        min_tracking_confidence=0.75,
    )
    landmarker = vision.HandLandmarker.create_from_options(options)
    audio_stream = start_audio_stream()

    cap = cv2.VideoCapture(0)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    mode_idx = 0
    palm_history = deque()
    last_action_time = 0.0
    is_locked = False

    fist_hold_started_at = None
    fist_toggle_guard_until = 0.0
    mode_hold_started_at = None

    last_zoom_time = 0.0
    smooth_zoom_dist = None
    prev_zoom_dist = None

    scroll_accumulator = 0.0
    last_scroll_tick = None
    active_palm_y = None

    cursor_filter = OneEuroFilter2D(
        min_cutoff=CURSOR_MIN_CUTOFF,
        beta=CURSOR_BETA,
        d_cutoff=CURSOR_DERIV_CUTOFF,
    )
    prev_cursor_x, prev_cursor_y = pyautogui.position()

    # Pinch state in MOVE mode: tap (<1s) = click, hold (1.0s) = double-click to open
    pinch_hold_started_at = None
    pinch_last_seen_at = None
    pinch_opened_this_hold = False
    last_pinch_release_time = 0.0

    cooldown = 1.0
    pending_snaps = []
    status_text = "Active: SLIDES (hold 3s fist=lock, thumb+pinky=mode)"
    status_color = (0, 255, 0)
    start_time = time.monotonic()

    print("Gesture Slide Controller Started! Hold fist 3s to lock/unlock, thumb+pinky 3s for mode, 'q' to quit.")

    try:
        while True:
            success, img = cap.read()
            if not success:
                break

            img = cv2.flip(img, 1)
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

            now_mono = time.monotonic()
            timestamp_ms = int((now_mono - start_time) * 1000)
            results = landmarker.detect_for_video(mp_image, timestamp_ms)
            current_time = time.time()
            mode = MODES[mode_idx]

            hand_triggered = False
            hand_label = "PALM"
            hand_visible = bool(results.hand_landmarks)
            active_palm_y = None

            hold_bar_label = None
            hold_bar_progress = 0.0
            hold_bar_target = FIST_LOCK_HOLD_SEC
            hold_bar_color = (0, 140, 255)

            if results.hand_landmarks:
                lm = results.hand_landmarks[0]
                draw_landmarks(img, lm)
                hand_label = get_palm_label(lm)
                hand_scale = max(0.08, get_distance(lm[0], lm[9]))

                # 1. Fist lock: must hold >= 3.0s to toggle ON or OFF (no auto-unlock)
                if hand_label == "FIST":
                    palm_history.clear()
                    prev_zoom_dist = None
                    smooth_zoom_dist = None
                    scroll_accumulator = 0.0
                    last_scroll_tick = None
                    mode_hold_started_at = None
                    pinch_hold_started_at = None
                    pinch_last_seen_at = None
                    pinch_opened_this_hold = False
                    cursor_filter.reset()

                    if now_mono >= fist_toggle_guard_until:
                        if fist_hold_started_at is None:
                            fist_hold_started_at = now_mono
                        elapsed_fist = now_mono - fist_hold_started_at
                        hold_bar_label = "UNLOCK HOLD" if is_locked else "LOCK HOLD"
                        hold_bar_target = FIST_LOCK_HOLD_SEC
                        hold_bar_progress = min(1.0, elapsed_fist / FIST_LOCK_HOLD_SEC)
                        hold_bar_color = (0, 200, 255) if is_locked else (0, 0, 255)

                        if elapsed_fist >= FIST_LOCK_HOLD_SEC:
                            is_locked = not is_locked
                            fist_hold_started_at = None
                            fist_toggle_guard_until = now_mono + FIST_TOGGLE_COOLDOWN_SEC
                            pending_snaps.clear()
                            status_text = (
                                "LOCKED (hold fist 3s to unlock)"
                                if is_locked
                                else f"Active: {mode} (unlocked)"
                            )
                            status_color = (0, 0, 255) if is_locked else (0, 255, 0)
                            print(f"[LOCK] {'Enabled' if is_locked else 'Disabled'} via 3s fist hold")
                    hand_triggered = True
                else:
                    fist_hold_started_at = None

                # 2. Mode cycle: hold thumb+pinky for 3.0s (only when unlocked)
                if not is_locked and ENABLE_GESTURE_MODE_SWITCH and hand_label == "CYCLE":
                    palm_history.clear()
                    prev_zoom_dist = None
                    scroll_accumulator = 0.0
                    last_scroll_tick = None
                    pinch_hold_started_at = None
                    pinch_last_seen_at = None
                    pinch_opened_this_hold = False
                    cursor_filter.reset()

                    if mode_hold_started_at is None:
                        mode_hold_started_at = now_mono
                    elapsed_mode = now_mono - mode_hold_started_at
                    hold_bar_label = "MODE HOLD"
                    hold_bar_target = MODE_CYCLE_HOLD_SEC
                    hold_bar_progress = min(1.0, elapsed_mode / MODE_CYCLE_HOLD_SEC)
                    hold_bar_color = (220, 80, 220)

                    if elapsed_mode >= MODE_CYCLE_HOLD_SEC:
                        mode_idx = (mode_idx + 1) % len(MODES)
                        mode = MODES[mode_idx]
                        smooth_zoom_dist = None
                        mode_hold_started_at = now_mono + 1.0
                        status_text = f"Active: {mode} (3s mode switch)"
                        print(f"[MODE] Switched to {mode} via 3s thumb+pinky hold")
                    hand_triggered = True
                elif hand_label != "FIST":
                    mode_hold_started_at = None

                if not is_locked and not hand_triggered:
                    palm_x, palm_y = lm[9].x, lm[9].y
                    active_palm_y = palm_y

                    if mode == "SLIDES" and (current_time - last_action_time > cooldown):
                        palm_history.append((now_mono, palm_x))
                        while palm_history and (now_mono - palm_history[0][0]) > SWIPE_HISTORY_SEC:
                            palm_history.popleft()

                        if len(palm_history) >= 2:
                            delta_x = palm_x - palm_history[0][1]
                            if delta_x > SWIPE_MIN_DELTA_X:
                                pyautogui.press("right")
                                status_text = "Action: PALM SWIPE RIGHT -> Next Slide"
                                print("[CAM] Palm Swipe Right -> Next")
                                last_action_time = current_time
                                palm_history.clear()
                                hand_triggered = True
                            elif delta_x < -SWIPE_MIN_DELTA_X:
                                pyautogui.press("left")
                                status_text = "Action: PALM SWIPE LEFT -> Prev Slide"
                                print("[CAM] Palm Swipe Left -> Prev")
                                last_action_time = current_time
                                palm_history.clear()
                                hand_triggered = True

                        if not hand_triggered and hand_label == "PINCH":
                            pyautogui.press("right")
                            status_text = "Action: PINCH -> Next Slide"
                            print("[CAM] Pinch -> Next")
                            last_action_time = current_time
                            palm_history.clear()
                            hand_triggered = True

                    elif mode == "ZOOM":
                        raw_dist = get_distance(lm[4], lm[8]) / hand_scale
                        smooth_zoom_dist = (
                            raw_dist
                            if smooth_zoom_dist is None
                            else smooth_zoom_dist + (raw_dist - smooth_zoom_dist) * ZOOM_SMOOTHING
                        )
                        if prev_zoom_dist is not None and (now_mono - last_zoom_time) > ZOOM_COOLDOWN_SEC:
                            delta = smooth_zoom_dist - prev_zoom_dist
                            if delta > ZOOM_DELTA_THRESHOLD:
                                zoom_step("in")
                                last_zoom_time = now_mono
                                prev_zoom_dist = smooth_zoom_dist
                                status_text = "Action: ZOOM IN (1/5 step)"
                                hand_triggered = True
                            elif delta < -ZOOM_DELTA_THRESHOLD:
                                zoom_step("out")
                                last_zoom_time = now_mono
                                prev_zoom_dist = smooth_zoom_dist
                                status_text = "Action: ZOOM OUT (1/5 step)"
                                hand_triggered = True
                        elif prev_zoom_dist is None:
                            prev_zoom_dist = smooth_zoom_dist

                    elif mode == "SCROLL":
                        offset_y = palm_y - SCROLL_NEUTRAL_Y
                        if last_scroll_tick is None:
                            last_scroll_tick = now_mono
                        dt_scroll = max(0.0, min(0.15, now_mono - last_scroll_tick))
                        last_scroll_tick = now_mono

                        if abs(offset_y) > SCROLL_HOLD_BAND:
                            strength = min(
                                SCROLL_HOLD_STRENGTH_CAP,
                                (abs(offset_y) - SCROLL_HOLD_BAND) / 0.14,
                            )
                            lvl = 2 if strength >= 1.15 else 1
                            direction = -1.0 if offset_y < 0.0 else 1.0
                            if abs(offset_y) - SCROLL_HOLD_BAND > SCROLL_DEADZONE_HOLD:
                                scroll_accumulator += direction * strength * SCROLL_HOLD_CLICKS_PER_SEC * dt_scroll
                                clicks = int(scroll_accumulator)
                                if clicks != 0:
                                    clicks = max(-SCROLL_MAX_STEP, min(SCROLL_MAX_STEP, clicks))
                                    pyautogui.scroll(clicks, _pause=False)
                                    scroll_accumulator -= clicks
                                    dir_label = "DOWN" if clicks < 0 else "UP"
                                    status_text = f"HOLD SCROLL LVL {lvl} {dir_label} ({clicks:+d})"
                                    hand_triggered = True
                        else:
                            scroll_accumulator = 0.0
                            status_text = "SCROLL: Idle (hold slightly up/down for LVL 2)"

                    elif mode == "MOVE":
                        is_pinching_now = hand_label == "PINCH"
                        if is_pinching_now:
                            if pinch_hold_started_at is None:
                                pinch_hold_started_at = now_mono
                                pinch_opened_this_hold = False
                                cursor_filter.reset()
                            pinch_last_seen_at = now_mono
                        elif pinch_hold_started_at is not None and pinch_last_seen_at is not None:
                            if (now_mono - pinch_last_seen_at) > PINCH_RELEASE_GRACE_SEC:
                                elapsed_pinch = pinch_last_seen_at - pinch_hold_started_at
                                if (
                                    not pinch_opened_this_hold
                                    and elapsed_pinch >= PINCH_DEBOUNCE_SEC
                                    and (now_mono - last_pinch_release_time) >= PINCH_DEBOUNCE_SEC
                                ):
                                    pyautogui.click(_pause=False)
                                    last_action_time = current_time
                                    status_text = "Action: PINCH -> CLICK"
                                    print("[CAM] Pinch -> Click")
                                    hand_triggered = True
                                pinch_hold_started_at = None
                                pinch_last_seen_at = None
                                pinch_opened_this_hold = False
                                last_pinch_release_time = now_mono
                                cursor_filter.reset()

                        pinch_in_hold = pinch_hold_started_at is not None
                        freeze_move = pinch_in_hold and FREEZE_CURSOR_DURING_PINCH_HOLD

                        clamped = False
                        if not freeze_move:
                            raw_x, raw_y, clamped = map_hand_to_screen_raw(palm_x, palm_y)
                            sx, sy = cursor_filter.filter(raw_x, raw_y, now_mono)
                            sx, sy = clamp_cursor_step(prev_cursor_x, prev_cursor_y, sx, sy, CURSOR_MAX_STEP_PX)
                            if math.hypot(sx - prev_cursor_x, sy - prev_cursor_y) >= CURSOR_DEADZONE_PX:
                                pyautogui.moveTo(int(sx), int(sy), _pause=False)
                                prev_cursor_x, prev_cursor_y = sx, sy

                        if pinch_in_hold and not pinch_opened_this_hold:
                            elapsed_pinch = now_mono - pinch_hold_started_at
                            hold_bar_label = "OPEN HOLD"
                            hold_bar_target = PINCH_OPEN_HOLD_SEC
                            hold_bar_progress = min(1.0, elapsed_pinch / PINCH_OPEN_HOLD_SEC)
                            hold_bar_color = (255, 180, 0)
                            status_text = f"HOLD PINCH TO OPEN ({elapsed_pinch:.1f}s / 1.0s)"

                            if elapsed_pinch >= PINCH_OPEN_HOLD_SEC:
                                pyautogui.doubleClick(_pause=False)
                                pinch_opened_this_hold = True
                                last_action_time = current_time
                                status_text = "Action: PINCH HOLD 1s -> OPEN"
                                print("[CAM] Pinch held 1s -> Double Click (Open)")
                                hand_triggered = True
                        elif not hand_triggered and not pinch_in_hold:
                            edge_tag = " [EDGE CLAMP]" if clamped else ""
                            status_text = f"MOVE -> ({int(prev_cursor_x)}, {int(prev_cursor_y)}){edge_tag}"
            else:
                palm_history.clear()
                fist_hold_started_at = None
                mode_hold_started_at = None
                prev_zoom_dist = None
                smooth_zoom_dist = None
                scroll_accumulator = 0.0
                last_scroll_tick = None
                pinch_hold_started_at = None
                pinch_last_seen_at = None
                pinch_opened_this_hold = False
                cursor_filter.reset()
                prev_cursor_x, prev_cursor_y = pyautogui.position()

            snap_allowed_by_hand = (not REQUIRE_HAND_FOR_SNAP) or hand_visible
            if mode == "SLIDES" and not hand_triggered and snap_allowed_by_hand:
                snap_action = resolve_snap_action(
                    pending_snaps, now_mono, last_action_time, cooldown, is_locked
                )
                if snap_action == "next":
                    pyautogui.press("right")
                    status_text = "Action: 1 SNAP -> Next Slide"
                    print("[MIC] 1 Snap -> Next")
                    last_action_time = current_time
                elif snap_action == "prev":
                    pyautogui.press("left")
                    status_text = "Action: 2 SNAPS -> Prev Slide"
                    print("[MIC] 2 Snaps -> Prev")
                    last_action_time = current_time

            if mode == "SCROLL" and not is_locked:
                draw_scroll_zone(img, active_palm_y)

            cv2.rectangle(img, (0, 0), (640, 45), (30, 30, 30), -1)
            cv2.putText(
                img, status_text, (15, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.56, status_color, 2
            )
            if audio_stream is not None:
                draw_mic_meter(img, latest_mic_peak, SNAP_PEAK_THRESHOLD)
            if hold_bar_label is not None:
                draw_hold_progress(img, hold_bar_label, hold_bar_progress, hold_bar_target, hold_bar_color)
            if results.hand_landmarks:
                draw_pose_badge(img, hand_label, mode, is_locked)

            cv2.imshow("Gesture Slide Controller (m=mode, q=quit)", img)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("m") and not is_locked:
                mode_idx = (mode_idx + 1) % len(MODES)
                mode = MODES[mode_idx]
                palm_history.clear()
                prev_zoom_dist = None
                smooth_zoom_dist = None
                scroll_accumulator = 0.0
                last_scroll_tick = None
                pinch_hold_started_at = None
                pinch_last_seen_at = None
                pinch_opened_this_hold = False
                mode_hold_started_at = None
                cursor_filter.reset()
                prev_cursor_x, prev_cursor_y = pyautogui.position()
                status_text = f"Active: {mode} (hold 3s fist=lock, thumb+pinky=mode)"
                print(f"[MODE] Switched to {mode}")
    finally:
        cap.release()
        cv2.destroyAllWindows()
        landmarker.close()
        if audio_stream is not None:
            audio_stream.stop()
            audio_stream.close()


if __name__ == "__main__":
    main()
