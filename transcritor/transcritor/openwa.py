"""Cliente do OpenWA: busca o arquivo de uma mensagem e cuida do webhook."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from urllib.parse import quote

import aiohttp
from yarl import URL

from .config import Config
from .openrouter import FalhaTemporaria

log = logging.getLogger(__name__)

TEMPO_LIMITE_S = 120
TETO_BYTES = 64 * 1024 * 1024
TENTATIVAS_429 = 3
ESPERA_MAX_429_S = 5.0
EVENTOS = ["message.received", "message.sent", "message.revoked"]


class MidiaIndisponivel(Exception):
    """O WhatsApp não tem mais o arquivo, ou a mensagem não existe."""


class MidiaGrande(Exception):
    """O arquivo passa do limite de tamanho."""


def _seg(valor: str) -> str:
    return quote(str(valor), safe="")


async def _pedir(http: aiohttp.ClientSession, cfg: Config, metodo: str, caminho: str, **kw):
    """Uma chamada à API do OpenWA; devolve (status, corpo). 429 é tentado de novo."""
    for tentativa in range(TENTATIVAS_429):
        try:
            async with http.request(
                metodo, URL(cfg.openwa_url + caminho, encoded=True),
                headers={"X-API-Key": cfg.openwa_key},
                timeout=aiohttp.ClientTimeout(total=TEMPO_LIMITE_S), **kw,
            ) as resp:
                if resp.status != 429:
                    return resp.status, await resp.read()
                espera = _retry_after(resp)
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as erro:
            raise FalhaTemporaria(f"OpenWA sem resposta ({type(erro).__name__})") from None
        if tentativa + 1 < TENTATIVAS_429:
            await asyncio.sleep(espera)
    raise FalhaTemporaria("OpenWA respondeu 429")


def _retry_after(resp: aiohttp.ClientResponse) -> float:
    try:
        valor = float(resp.headers.get("Retry-After", "1"))
    except ValueError:
        valor = 1.0
    return max(0.0, min(valor, ESPERA_MAX_429_S))


def _conferir(status: int) -> None:
    if status in (200, 201):
        return
    if status == 404:
        raise MidiaIndisponivel()
    if status == 413:
        raise MidiaGrande()
    raise FalhaTemporaria(f"OpenWA respondeu {status}")


async def baixar_midia(http: aiohttp.ClientSession, cfg: Config, sessao: str, chat_id: str, msg_id: str, destino: Path) -> Path:
    """Pede ao OpenWA o arquivo da mensagem (ele busca no WhatsApp) e grava em `destino`."""
    caminho = f"/api/sessions/{_seg(sessao)}/messages/{_seg(chat_id)}/{_seg(msg_id)}/media"
    status, _ = await _pedir(http, cfg, "POST", caminho)
    _conferir(status)
    destino = Path(destino)
    for tentativa in range(TENTATIVAS_429):
        try:
            async with http.get(
                URL(cfg.openwa_url + caminho, encoded=True), headers={"X-API-Key": cfg.openwa_key},
                timeout=aiohttp.ClientTimeout(total=TEMPO_LIMITE_S),
            ) as resp:
                if resp.status == 429 and tentativa + 1 < TENTATIVAS_429:
                    espera = _retry_after(resp)
                else:
                    if resp.status == 429:
                        raise FalhaTemporaria("OpenWA respondeu 429")
                    _conferir(resp.status)
                    total = 0
                    try:
                        with destino.open("wb") as saida:
                            async for pedaco in resp.content.iter_chunked(64 * 1024):
                                total += len(pedaco)
                                if total > TETO_BYTES:
                                    raise MidiaGrande()
                                saida.write(pedaco)
                    except BaseException:
                        destino.unlink(missing_ok=True)
                        raise
                    return destino
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as erro:
            raise FalhaTemporaria(f"OpenWA sem resposta ({type(erro).__name__})") from None
        await asyncio.sleep(espera)
    raise FalhaTemporaria("OpenWA respondeu 429")


async def _json(http, cfg, metodo: str, caminho: str, **kw):
    status, corpo = await _pedir(http, cfg, metodo, caminho, **kw)
    if status not in (200, 201, 204):
        raise FalhaTemporaria(f"OpenWA respondeu {status} em {metodo} de webhook")
    if not corpo:
        return None
    try:
        return json.loads(corpo)
    except ValueError:
        raise FalhaTemporaria("OpenWA respondeu algo que não é JSON") from None


async def _webhooks_por_sessao(http, cfg, url: str):
    sessoes = await _json(http, cfg, "GET", "/api/sessions")
    for sessao in sessoes if isinstance(sessoes, list) else []:
        ident = sessao.get("id") if isinstance(sessao, dict) else None
        if not isinstance(ident, str):
            continue
        lista = await _json(http, cfg, "GET", f"/api/sessions/{_seg(ident)}/webhooks")
        nossos = [w for w in (lista if isinstance(lista, list) else []) if isinstance(w, dict) and w.get("url") == url]
        yield ident, nossos


async def registrar_webhook(http: aiohttp.ClientSession, cfg: Config, url: str) -> None:
    """Garante um webhook para `url` em cada sessão. Idempotente."""
    async for sessao, nossos in _webhooks_por_sessao(http, cfg, url):
        if not nossos:
            await _json(http, cfg, "POST", f"/api/sessions/{_seg(sessao)}/webhooks", json={"url": url, "events": EVENTOS})


async def remover_webhook(http: aiohttp.ClientSession, cfg: Config, url: str) -> None:
    """Remove de todas as sessões os webhooks que apontam para `url`. Idempotente."""
    async for sessao, nossos in _webhooks_por_sessao(http, cfg, url):
        for w in nossos:
            await _json(http, cfg, "DELETE", f"/api/sessions/{_seg(sessao)}/webhooks/{_seg(w.get('id'))}")
