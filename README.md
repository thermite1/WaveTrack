# WaveTrack

WaveTrack counts real-time open-palm waves using a USB webcam or a Raspberry Pi CSI camera. A completed wave moves outward and returns near its starting point. Both sideways motion and wrist tilt can register a wave.

The browser dashboard displays the live camera overlay, wave count, tracking state, and system readings. It also provides pause, reset, fullscreen, and sensitivity controls.

## How it works

1. OpenCV or Picamera2 captures each frame.
2. MediaPipe Hand Landmarker tracks up to 21 landmarks on one hand.
3. A Python state machine checks that an open hand moves far enough, reverses direction, and returns within the timing limits.
4. Flask and Waitress serve the shared MJPEG stream and a JSON API. An HTML, CSS, and JavaScript dashboard renders the feed and control state. psutil supplies device metrics.

## Windows setup

Use 64-bit Python 3.11 and run these commands from the repository directory in PowerShell.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m wavetrack
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/) on the machine running WaveTrack. The first start downloads and validates the official MediaPipe hand model. Run `python -m wavetrack --model-only` inside the virtual environment to cache it before an offline demo.

## Raspberry Pi setup

Use 64-bit Raspberry Pi OS Bookworm with Python 3.11 or Trixie with Python 3.13. Run setup as the regular application user. It uses sudo for system packages.

```bash
bash scripts/setup-pi.sh --usb
bash scripts/start-pi.sh
```

For a CSI camera, run setup without `--usb` to install the Picamera2 dependency. To access the loopback dashboard from another computer, forward the port over SSH using your own account and host.

```bash
ssh -N -L 8001:127.0.0.1:8000 user@pi-host
```

Open [http://127.0.0.1:8001/](http://127.0.0.1:8001/) on the computer running the tunnel.

## Configuration

Copy `config.toml` to `config.local.toml` to change the camera backend, resolution, target FPS, or gesture sensitivity. On Windows, launch with `python -m wavetrack --config config.local.toml`. The Pi start script loads that file automatically.

The default server listens on loopback. The optional LAN listener shares the camera and counter controls with the allowed local network. Use it only on a network whose viewers you trust. Keep the camera pointed at the demonstration area.

## Source map

| Component | File |
| --- | --- |
| Camera adapters | [`wavetrack/camera.py`](wavetrack/camera.py) |
| Landmark detection and open-palm checks | [`wavetrack/landmarks.py`](wavetrack/landmarks.py) |
| Wave-counting algorithm | [`wavetrack/gesture.py`](wavetrack/gesture.py) |
| Capture, inference, and frame publishing | [`wavetrack/pipeline.py`](wavetrack/pipeline.py) |
| HTTP status, commands, and stream | [`wavetrack/web.py`](wavetrack/web.py) |
| Browser dashboard | [`wavetrack/templates/`](wavetrack/templates/) and [`wavetrack/static/`](wavetrack/static/) |
| Unit and regression tests | [`tests/`](tests/) |

## Asset and model credits

- The bundled portrait is [Erdoğan (cropped version, 2018)](https://commons.wikimedia.org/wiki/File:Erdo%C4%9Fan_(cropped_version,_2018).jpg). Photograph by [Kremlin.ru](https://www.kremlin.ru/), cropped by Wikimedia Commons contributor Adem, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). WaveTrack scales it at display time.
- Google provides the [MediaPipe Hand Landmarker model](https://developers.google.com/edge/mediapipe/solutions/vision/hand_landmarker). WaveTrack downloads the model when needed.
