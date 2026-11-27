"""Run the gateway: python3 -m pcremote_gateway --config /opt/pcremote/config.json"""
import argparse
import asyncio
import logging
import os

from .app import Gateway
from .config import load_config

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser(description="PC Remote gateway")
    ap.add_argument("--config", default="/opt/pcremote/config.json")
    ap.add_argument("--static", default=os.path.join(HERE, "..", "static"))
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(args.config)

    async def run():
        gw = Gateway(cfg, args.static)
        server = await gw.start(cfg["listen_host"], cfg["listen_port"])
        logging.info("PC Remote gateway on http://%s:%s", cfg["listen_host"], cfg["listen_port"])
        async with server:
            await server.serve_forever()

    asyncio.run(run())


if __name__ == "__main__":
    main()
