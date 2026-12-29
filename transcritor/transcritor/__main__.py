"""Sobe o repasse (8080) e o receptor de avisos (8081)."""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys

import aiohttp
from aiohttp import web

from .cache import Cache
from .chegada import criar_app_chegada, manter_webhook
from .config import carregar
from .proxy import criar_app
from .servico import Transcritor

log = logging.getLogger("transcritor")


async def principal() -> None:
    try:
        cfg = carregar(os.environ)
    except ValueError as erro:
        sys.exit(f"transcritor: {erro}")
    cache = Cache(cfg.cache_path)
    async with aiohttp.ClientSession() as http:
        transcritor = Transcritor(cfg, cache, http)
        servidores = []
        for app, porta in ((criar_app(cfg, transcritor, cache, http), 8080), (criar_app_chegada(cfg, transcritor, cache), 8081)):
            servidor = web.AppRunner(app, access_log=None)
            await servidor.setup()
            await web.TCPSite(servidor, "0.0.0.0", porta).start()
            servidores.append(servidor)
        log.info("no ar: modo %s, modelo %s, provedor %s", cfg.modo, cfg.modelo, cfg.provedor)
        webhook = asyncio.ensure_future(manter_webhook(cfg, http))
        parar = asyncio.Event()
        laco = asyncio.get_running_loop()
        for sinal in (signal.SIGTERM, signal.SIGINT):
            laco.add_signal_handler(sinal, parar.set)
        await parar.wait()
        webhook.cancel()
        for servidor in servidores:
            await servidor.cleanup()
    cache.fechar()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(principal())
