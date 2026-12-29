"""Modo chegada: recebe os avisos do OpenWA e transcreve a mídia assim que ela chega."""

from __future__ import annotations

import asyncio
import json
import logging

from aiohttp import web

from .cache import Cache
from .config import Config
from .envelope import TIPOS_DE_MIDIA
from .openwa import registrar_webhook, remover_webhook

log = logging.getLogger(__name__)

URL_WEBHOOK = "http://transcritor:8081/webhook"
_MENSAGEM = {"message.received", "message.sent"}
_APAGADA = "message.revoked"
_TAREFAS = web.AppKey("tarefas", set)


def _texto(valor) -> str | None:
    return valor if isinstance(valor, str) and valor else None


def criar_app_chegada(cfg: Config, transcritor, cache: Cache) -> web.Application:
    app = web.Application(client_max_size=1024 * 1024)
    app[_TAREFAS] = set()

    async def webhook(request: web.Request) -> web.Response:
        if cfg.modo != "chegada":
            return web.Response(status=404)
        # Sempre 200: uma resposta de erro só faria o OpenWA reenviar o mesmo aviso.
        try:
            aviso = json.loads(await request.read())
            _tratar(aviso)
        except Exception as erro:
            log.warning("aviso ignorado (%s)", type(erro).__name__)
        return web.Response(status=200)

    def _tratar(aviso) -> None:
        if not isinstance(aviso, dict):
            return
        evento, sessao, dados = aviso.get("event"), _texto(aviso.get("sessionId")), aviso.get("data")
        if not sessao or not isinstance(dados, dict):
            return
        msg_id = _texto(dados.get("waMessageId")) or _texto(dados.get("id")) or _texto(dados.get("messageId"))
        if evento == _APAGADA:
            # No whatsapp-web.js o "id" é o do aviso; a mensagem apagada vem em "revokedId".
            for apagada in {_texto(dados.get("revokedId")), msg_id} - {None}:
                cache.apagar(sessao, apagada)
            return
        if not msg_id:
            return
        tipo = dados.get("type")
        chat = _texto(dados.get("chatId"))
        if evento not in _MENSAGEM or not isinstance(tipo, str) or tipo not in TIPOS_DE_MIDIA or not chat:
            return
        tarefa = asyncio.ensure_future(transcritor.transcrever(sessao, chat, msg_id))
        app[_TAREFAS].add(tarefa)
        tarefa.add_done_callback(app[_TAREFAS].discard)

    app.router.add_post("/webhook", webhook)
    return app


async def manter_webhook(cfg: Config, http, intervalo_s: float = 5, repetir_s: float | None = 600) -> None:
    """Deixa o webhook do OpenWA de acordo com o modo; insiste enquanto o OpenWA não responde.

    Em `chegada` repete de tempos em tempos, para alcançar sessões criadas depois.
    """
    if not cfg.openwa_key:
        return
    while True:
        try:
            if cfg.modo == "chegada":
                await registrar_webhook(http, cfg, URL_WEBHOOK)
            else:
                await remover_webhook(http, cfg, URL_WEBHOOK)
        except asyncio.CancelledError:
            raise
        except Exception as erro:
            log.warning("webhook ainda não ajustado (%s); nova tentativa em %s s", erro or type(erro).__name__, intervalo_s)
            await asyncio.sleep(intervalo_s)
            continue
        if cfg.modo != "chegada" or repetir_s is None:
            return
        await asyncio.sleep(repetir_s)
