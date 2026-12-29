"""Local dashboard, status and command endpoints, and shared MJPEG stream."""
from ipaddress import IPv4Network, ip_address
from threading import BoundedSemaphore

from flask import Flask, Response, abort, jsonify, render_template, request

from .lan import active_lan_networks

def create_app(pipeline):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 2048
    viewers = BoundedSemaphore(8)
    lan_setting = pipeline.config.server.lan_network
    lan = IPv4Network(lan_setting) if lan_setting and lan_setting != "auto" else None

    @app.before_request
    def restrict_lan():
        if not lan_setting:
            return
        try:
            peer = ip_address(request.remote_addr or "")
        except ValueError:
            abort(403)
        if peer.is_loopback:
            return
        networks = (lan,) if lan is not None else active_lan_networks()
        if not any(peer in network for network in networks):
            abort(403)

    @app.get("/")
    def dashboard():
        return render_template("index.html"), {"Cache-Control": "no-store"}

    @app.get("/api/status")
    def status():
        return jsonify(pipeline.status()), {"Cache-Control": "no-store"}

    @app.post("/api/control")
    def control():
        if not request.is_json:
            return jsonify(error="Send an application/json request."), 415
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or data.get("action") not in ("start", "pause", "reset", "sensitivity"):
            return jsonify(error="Unknown control action."), 400
        action, value = data["action"], data.get("value")
        if action == "sensitivity" and (type(value) is not int or not 0 <= value <= 100):
            return jsonify(error="Sensitivity must be an integer between 0 and 100."), 400
        return jsonify(pipeline.control(action, value)), {"Cache-Control": "no-store"}
    @app.get("/stream")
    def stream():
        if not viewers.acquire(blocking=False):
            return Response("Camera viewer limit reached.", status=503)
        response = Response(pipeline.stream(), mimetype="multipart/x-mixed-replace; boundary=frame",
                            headers={"Cache-Control": "no-store"})
        response.call_on_close(viewers.release)
        return response
    return app
