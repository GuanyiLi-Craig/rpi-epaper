"""Live view from a Mac camera, for lining up and focusing the webcam on the panel.

uv run --no-project --with opencv-python python tools/stream.py [--cam N] [--width 1280 --height 960]

Keys, with the video window in front:
  click   move the green focus box onto what you click (the panel)
  z       loupe: show the focus box enlarged 3x, to judge focus up close
  b       reset the "best" sharpness mark
  c       switch to the next camera (the C270 is not always camera 0)
  s       save the current frame as stream_<time>.png in the current folder
  q, Esc  quit

"sharpness" is the detail inside the focus box (variance of the Laplacian). Turn the lens or move the camera until it
peaks; "best" and the bar show the highest value seen since the last reset. Compare values only for the same scene.

macOS asks for camera permission for the app the script runs in; allow it, then run the script again.
"""
import argparse
import time

import cv2


def sharpness(bgr):
    gray = cv2.GaussianBlur(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (3, 3), 0)  # ignore single-pixel sensor noise
    return cv2.Laplacian(gray, cv2.CV_64F).var()


def open_camera(index, width, height):
    cap = cv2.VideoCapture(index, cv2.CAP_AVFOUNDATION)
    if cap.isOpened():
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    return cap


def label(img, text, y):
    for color, thick in (((0, 0, 0), 4), ((255, 255, 255), 2)):  # white text with a dark outline
        cv2.putText(img, text, (12, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, thick, cv2.LINE_AA)


def main():
    ap = argparse.ArgumentParser(description="Live webcam view with a focus meter.")
    ap.add_argument("--cam", type=int, default=0, help="camera number (default 0; press c to cycle)")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=960)
    a = ap.parse_args()

    cam = a.cam
    cap = open_camera(cam, a.width, a.height)
    if not cap.isOpened():
        raise SystemExit(f"can't open camera {cam}. If macOS just asked for camera access, allow it and run again; "
                         "otherwise check System Settings > Privacy & Security > Camera, or try another --cam.")

    win = "webcam (click: focus box, z: loupe, c: camera, s: save, q: quit)"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    state = {"center": None, "loupe": False}

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN and not state["loupe"]:
            state["center"] = (x, y)

    cv2.setMouseCallback(win, on_mouse)
    best, fps, count, t0, fails = 0.0, 0.0, 0, time.time(), 0

    while True:
        ok, frame = cap.read()
        if not ok:
            fails += 1
            if fails > 100:
                raise SystemExit(f"camera {cam} stopped sending frames")
            cv2.waitKey(20)
            continue
        fails = 0
        h, w = frame.shape[:2]

        bw, bh = w * 3 // 10, h * 3 // 10                     # focus box: 30% of the frame each way
        cx, cy = state["center"] or (w // 2, h // 2)
        x0 = min(max(cx - bw // 2, 0), w - bw)
        y0 = min(max(cy - bh // 2, 0), h - bh)
        box = frame[y0:y0 + bh, x0:x0 + bw]
        s = sharpness(box)
        best = max(best, s)

        count += 1
        if time.time() - t0 >= 1:
            fps, count, t0 = count / (time.time() - t0), 0, time.time()

        if state["loupe"]:
            view = cv2.resize(box, None, fx=3, fy=3, interpolation=cv2.INTER_NEAREST)
        else:
            view = frame.copy()
            cv2.rectangle(view, (x0, y0), (x0 + bw, y0 + bh), (0, 255, 0), 2)
        label(view, f"cam {cam}  {w}x{h}  {fps:.0f} fps", 28)
        label(view, f"sharpness {s:.0f}   best {best:.0f}", 58)
        cv2.rectangle(view, (12, 68), (312, 80), (60, 60, 60), -1)
        cv2.rectangle(view, (12, 68), (12 + int(300 * s / best) if best else 12, 80), (0, 255, 0), -1)
        cv2.imshow(win, view)

        key = cv2.waitKey(1) & 0xFF
        if key in (ord("q"), 27):
            break
        if key == ord("z"):
            state["loupe"] = not state["loupe"]
        elif key == ord("b"):
            best = 0.0
        elif key == ord("s"):
            name = time.strftime("stream_%H%M%S.png")
            cv2.imwrite(name, frame)
            print("saved", name)
        elif key == ord("c"):
            cap.release()
            for step in range(1, 6):                          # next camera that opens, wrapping around
                nxt = (cam + step) % 6
                cap = open_camera(nxt, a.width, a.height)
                if cap.isOpened():
                    cam, best, state["center"] = nxt, 0.0, None
                    print("camera", cam)
                    break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
