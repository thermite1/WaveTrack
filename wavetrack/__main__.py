from argparse import ArgumentParser
import logging
from pathlib import Path
import signal

from waitress import create_server

from .config import ROOT, load
from .landmarks import model_path
from .pipeline import Pipeline
from .web import create_app


def main():
    parser = ArgumentParser(description="WaveTrack local hand wave counter")
    parser.add_argument("--config", type=Path, default=ROOT / "config.toml")
    parser.add_argument("--model-only", action="store_true", help="Download and validate the model, then exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        settings = load(args.config)
        model = model_path()
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"WaveTrack setup failed: {exc}\n")
    if args.model_only:
        print(model)
        return
    pipeline = Pipeline(settings, model)
    http = settings.server
    if http.lan_network:
        host = f"[{http.host}]" if ":" in http.host else http.host
        listeners = {"listen": f"{host}:{http.port} 0.0.0.0:{http.lan_port}"}
    else:
        listeners = {"host": http.host, "port": http.port}
    server = create_server(create_app(pipeline), **listeners,
                           threads=12, outbuf_overflow=262144, outbuf_high_watermark=524288,
                           channel_timeout=15, cleanup_interval=3)

    def stop_on_signal(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop_on_signal)
    pipeline.start()
    logging.info("WaveTrack dashboard at http://%s:%s", settings.server.host, settings.server.port)
    if http.lan_network:
        logging.info("Wave Counter LAN listener on port %d for %s", http.lan_port, http.lan_network)
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        pipeline.stop()
        server.task_dispatcher.shutdown()
        server.close()


if __name__ == "__main__":
    main()
