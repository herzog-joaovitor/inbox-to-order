import argparse
import logging


def main() -> None:
    parser = argparse.ArgumentParser(prog="inbox-to-order")
    parser.add_argument("command", choices=["serve", "work"])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)

    if args.command == "serve":
        import uvicorn

        uvicorn.run("inbox_to_order.api:create_app", factory=True, host=args.host, port=args.port)
    else:
        from .worker import run_forever

        run_forever()
