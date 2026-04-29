from http import server
from pyzbar.pyzbar import decode
from threading import Condition
from typing import Any, override
import cv2
import io
import logging
import numpy as np
import socketserver
import RPi.GPIO as GPIO
import os
import requests

from picamera2 import Picamera2, MappedArray
from picamera2.encoders import JpegEncoder
from picamera2.outputs import FileOutput
from libcamera import controls


# **=======================================**
# ||          <<<<< OPTIONS >>>>>          ||
# **=======================================**

# ----- General -----

# The time scanned tickets are remembered after a scan.
# This prevents sending too many requests to the HA server and makes using the
# undo button easier.
# You may want to increase or decrease this value depending on the speed of
# your processor.
TICKET_LIFETIME = 30  # Frames

# The number of frames annotations are left on the camera feed and how long the
# indicator LEDs are active.
# Like for TICKET_LIFETIME, adjust this based on your processor speed.
TICKET_ANNOT_LIFETIME = 20  # Frames

# The minimum number of frames that must occur between switching LED
# indicators.
# This prevents the green LED from engaging after an undo scan has just
# occurred, the button release, and the program quickly scans the ticket again,
# and displaying to the user a false "complete" scan.
LED_SWITCH_TIMEOUT = 7

# ----- Camera Options -----

CAMERA_CONTROLS = {
    "Contrast": 1.2,
    "NoiseReductionMode": controls.draft.NoiseReductionModeEnum.Fast,
}

CAMERA_CONFIG = {
    "main": {
        "size": (1920, 1080),
    }
}

# The size to downsize the image before scanning for QR codes. This helps to
# improve detection rate/speed.
QR_CODE_DOWNSIZE_RES = (512, 512)

# ----- Image Annotation Options -----

IA_COLOR = (0, 255, 0)
IA_FONT = cv2.FONT_HERSHEY_SIMPLEX
IA_SCALE = 1.5
IA_THICKNESS = 2

# ----- Networking -----

NETWORK_PORT = 8000


# **=====================================**
# ||          <<<<< SETUP >>>>>          ||
# **=====================================**

# ----- GPIO Pins -----

UNDO_BUTTON = 23
GREEN_LED = 24
RED_LED = 25

GPIO.setmode(GPIO.BCM)
GPIO.setup(UNDO_BUTTON, GPIO.IN, pull_up_down=GPIO.PUD_UP)
GPIO.setup(GREEN_LED, GPIO.OUT, initial=GPIO.LOW)
GPIO.setup(RED_LED, GPIO.OUT, initial=GPIO.LOW)

led_switch_timeout = 0


# ----- Barcodes -----

barcodes: dict[str, dict[str, Any]] = {}

# ----- Home Assistant -----

hass_url = os.getenv("HASS_URL", None)
hass_access_token = os.getenv("HASS_ACCESS_TOKEN", None)

if hass_url is None or len(hass_url) == 0:
    print(
        """
        Error: Home Assistant URL not set. 

        Set `HASS_URL="http://yourHassServer.local:8123/"` before using.
        """
    )
    exit(1)

if hass_url[-1] != "/":
    hass_url = hass_url + "/"

if hass_access_token is None:
    print(
        f"""
        Error: Home Assistant access token not set. 

        Set `HASS_ACCESS_TOKEN="<TOKEN>"` before using.

        You can create a new access token at "{hass_url}profile/security".
        """
    )
    exit(1)

# ----- General -----

picam2 = None
output = None


# **==============================================**
# ||          <<<<< HOME ASSISTANT >>>>>          ||
# **==============================================**


def complete_todo(uid: str, undo: bool = False):
    """
    Completes a todo item on the home assistant side. Must be using the HA
    pyscript service.

    Assumes that the UIDs of todo items are unique between different todo
    lists.

    Parameters
    ----------
    uid : str
        The UID of the todo item to complete.
    undo : bool
        Whether to undo the completion action. i.e. move the todo item with
        `uid` from "completed" to "needs_action".
    """
    _ = requests.post(
        f"{hass_url}api/services/pyscript/complete_todo",
        headers={
            "Authorization": f"Bearer {hass_access_token}",
            "Content-Type": "application/json",
        },
        json={
            "uid": uid,
            "undo": undo,
        },
    )


# **==========================================**
# ||          <<<<< WEB SERVER >>>>>          ||
# **==========================================**

PAGE = """\
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>RPi Ticket Scanner</title>
    <style>
        :root {
            --bg-color: #121212;
            --card-bg: #1e1e1e;
            --text-primary: #e0e0e0;
            --text-secondary: #a0a0a0;
            --accent-color: #3b82f6;
            --border-radius: 8px;
        }

        body {
            margin: 0;
            padding: 0;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            background-color: var(--bg-color);
            color: var(--text-primary);
            height: 100vh;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
        }

        .container {
            width: 90%;
            max-width: 1200px;
            background-color: var(--card-bg);
            padding: 20px;
            border-radius: var(--border-radius);
            box-shadow: 0 10px 25px rgba(0, 0, 0, 0.5);
            display: flex;
            flex-direction: column;
            gap: 15px;
        }

        .header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-bottom: 1px solid #333;
            padding-bottom: 10px;
        }

        .header h1 {
            margin: 0;
            font-size: 1.25rem;
            font-weight: 600;
        }

        .status-indicator {
            display: flex;
            align-items: center;
            font-size: 0.85rem;
            color: var(--text-secondary);
        }

        .status-dot {
            width: 8px;
            height: 8px;
            background-color: #22c55e; /* Green for live */
            border-radius: 50%;
            margin-right: 8px;
            box-shadow: 0 0 8px rgba(34, 197, 94, 0.4);
            animation: pulse 2s infinite;
        }

        .video-wrapper {
            position: relative;
            width: 100%;
            padding-bottom: 56.25%; /* 16:9 Aspect Ratio */
            background-color: #000;
            border-radius: 4px;
            overflow: hidden;
            display: flex;
            align-items: center;
            justify-content: center;
        }

        .stream-img {
            position: absolute;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            object-fit: contain; /* Ensures the image fits within the box without stretching */
            opacity: 0.95;
        }

        .footer {
            font-size: 0.8rem;
            color: var(--text-secondary);
            text-align: center;
        }

        @keyframes pulse {
            0% { opacity: 1; }
            50% { opacity: 0.4; }
            100% { opacity: 1; }
        }

        /* Mobile adjustments */
        @media (max-width: 600px) {
            .container {
                width: 95%;
                padding: 15px;
            }
            .header h1 {
                font-size: 1rem;
            }
        }
    </style>
</head>
<body>

    <div class="container">
        <div class="header">
            <h1>Camera Feed: RPi Ticket Scanner</h1>
            <div class="status-indicator">
                <div class="status-dot"></div>
                <span>Live</span>
            </div>
        </div>

        <div class="video-wrapper">
            <img 
                src="stream.mjpg" 
                alt="Live Video Stream" 
                class="stream-img"
                crossorigin="anonymous" 
            >
        </div>

        <div class="footer">
            Stream updated automatically • No buffering required
        </div>
</div>

<script>
    const img = document.querySelector('.stream-img');
    
    img.addEventListener('error', function() {
        this.style.display = 'none';
        const wrapper = document.querySelector('.video-wrapper');
        wrapper.innerHTML = '<div style="color: #ef4444; text-align: center;">Stream Connection Failed<br><small>Please check the URL</small></div>';
    });
</script>

</body>
</html>
"""


class StreamingOutput(io.BufferedIOBase):
    def __init__(self):
        self.frame = None
        self.condition = Condition()

    def write(self, buf):
        with self.condition:
            self.frame = buf
            self.condition.notify_all()


class StreamingHandler(server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.send_response(301)
            self.send_header("Location", "/index.html")
            self.end_headers()
        elif self.path == "/index.html":
            content = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            _ = self.wfile.write(content)
        elif self.path == "/stream.mjpg":
            self.send_response(200)
            self.send_header("Age", "0")
            self.send_header("Cache-Control", "no-cache, private")
            self.send_header("Pragma", "no-cache")
            self.send_header(
                "Content-Type", "multipart/x-mixed-replace; boundary=FRAME"
            )
            self.end_headers()
            try:
                while True:
                    with output.condition:
                        output.condition.wait()
                        frame = output.frame
                    self.wfile.write(b"--FRAME\r\n")
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", len(frame))
                    self.end_headers()
                    self.wfile.write(frame)
                    self.wfile.write(b"\r\n")
            except Exception as e:
                logging.warning(
                    "Removed streaming client %s: %s", self.client_address, str(e)
                )
        else:
            self.send_error(404)
            self.end_headers()


class StreamingServer(socketserver.ThreadingMixIn, server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    @override
    def service_actions(self) -> None:
        # Capture a frame and decode any barcodes.
        frame = picam2.capture_array("main")
        small_frame = cv2.resize(
            frame, QR_CODE_DOWNSIZE_RES, interpolation=cv2.INTER_AREA
        )
        new_barcodes = [
            b for b in decode(small_frame) if len(b.data.decode("utf-8")) > 16
        ]

        # Get the state of the undo button.
        undo_button_pressed = not GPIO.input(UNDO_BUTTON)

        # Activate LED if a barcode was detected. GREEN means the ticket will
        # be completed, RED means the ticket completion will be undone.
        global led_switch_timeout
        if led_switch_timeout <= 0 and len(new_barcodes) > 0:
            GPIO.output(GREEN_LED, GPIO.LOW if undo_button_pressed else GPIO.HIGH)
            GPIO.output(RED_LED, GPIO.HIGH if undo_button_pressed else GPIO.LOW)
            led_switch_timeout = LED_SWITCH_TIMEOUT
        elif led_switch_timeout > 0:
            led_switch_timeout -= 1

        # If any new barcodes are found, add/update their value to the main
        # list.
        for code in new_barcodes:
            uid = str(code.data.decode("utf-8"))

            barcodes[uid] = barcodes.get(
                uid,
                {
                    "undo": undo_button_pressed,
                    "action_performed": False,
                },
            )
            barcodes[uid].update(
                {
                    "lifetime": TICKET_LIFETIME,
                    "barcode": code,
                }
            )

        # Make a copy of the barcodes.
        barcodes_items = [e for e in barcodes.items()]

        # Turn off LEDs if once their are no remaining with sufficient
        # lifetime for annotations.
        if (
            len(
                [
                    uid
                    for uid, e in barcodes_items
                    if e["lifetime"] - TICKET_LIFETIME + TICKET_ANNOT_LIFETIME > 0
                ]
            )
            == 0
        ):
            GPIO.output(GREEN_LED, GPIO.LOW)
            GPIO.output(RED_LED, GPIO.LOW)

        # Perform any required actions on the barcodes.
        for uid, e in barcodes_items:
            lifetime = (lambda x: x if type(x) == int else 0)(e.get("lifetime", 0))

            if not e["action_performed"]:
                complete_todo(uid, undo=e.get("undo", False))
                e["action_performed"] = True

            if lifetime > 0:
                e["lifetime"] -= 1
            else:
                barcodes.pop(uid)


# **=================================================**
# ||          <<<<< FRAME ANNOTATIONS >>>>>          ||
# **=================================================**


def scale_for_downsize(p):
    (x, y) = p if type(p) == tuple else (p.x, p.y)
    return (
        round(x * (CAMERA_CONFIG["main"]["size"][0] / QR_CODE_DOWNSIZE_RES[0])),
        round(y * (CAMERA_CONFIG["main"]["size"][1] / QR_CODE_DOWNSIZE_RES[1])),
    )


def draw_barcodes(request):
    with MappedArray(request, "main") as m:
        # Make a copy of the barcodes.
        barcodes_items = [e for e in barcodes.items()]

        # For each detected QR code, display its detection window and text
        # data.
        for uid, e in barcodes_items:
            b = e["barcode"]
            lifetime = e["lifetime"]
            if b.polygon and lifetime - TICKET_LIFETIME + TICKET_ANNOT_LIFETIME > 0:

                # Display the text data of the QR code.
                (x, y) = scale_for_downsize(
                    (min([p.x for p in b.polygon]), min([p.y for p in b.polygon]))
                )
                y -= 30
                cv2.putText(
                    m.array,
                    b.data.decode("utf-8"),
                    (x, y),
                    IA_FONT,
                    IA_SCALE,
                    IA_COLOR,
                    IA_THICKNESS,
                )

                # Display a box around the QR code that was detected.
                poly_num = len(b.polygon)
                for i in range(0, poly_num):
                    u = scale_for_downsize(b.polygon[i])
                    v = scale_for_downsize(b.polygon[(i + 1) % poly_num])
                    cv2.line(m.array, u, v, IA_COLOR, IA_THICKNESS)


# **====================================**
# ||          <<<<< MAIN >>>>>          ||
# **====================================**


def main():
    global picam2, output
    picam2 = Picamera2()

    _camera_config = picam2.create_video_configuration(**CAMERA_CONFIG)
    picam2.configure(_camera_config)
    picam2.set_controls(CAMERA_CONTROLS)

    picam2.post_callback = draw_barcodes

    output = StreamingOutput()
    picam2.start_recording(JpegEncoder(), FileOutput(output))

    try:
        address = ("", NETWORK_PORT)
        server = StreamingServer(address, StreamingHandler)

        server.serve_forever(poll_interval=0.1)
    finally:
        picam2.stop_recording()


if __name__ == "__main__":
    main()
