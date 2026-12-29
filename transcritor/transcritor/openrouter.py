"""Cliente de transcrição da OpenRouter, sempre em provedor sem retenção de dados."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

import aiohttp

from .config import Config

log = logging.getLogger(__name__)

URL = "https://openrouter.ai/api/v1/audio/transcriptions"
TEMPO_LIMITE_S = 90


class FalhaTemporaria(Exception):
    """Falha que pode passar sozinha: a transcrição deve ser tentada de novo."""


def _provedores(cfg: Config) -> list[str]:
    return [p.strip().lower() for p in cfg.provedor.split(",") if p.strip()]


async def transcrever_trecho(http: aiohttp.ClientSession, cfg: Config, arquivo: Path) -> str:
    provedores = _provedores(cfg)
    form = aiohttp.FormData()
    form.add_field("model", cfg.modelo)
    if cfg.idioma:
        form.add_field("language", cfg.idioma)
    # zdr: só endpoints sem retenção de dados (o que também exclui uso para treino).
    form.add_field("provider", json.dumps({"zdr": True, "only": provedores, "order": provedores}))
    form.add_field("file", Path(arquivo).read_bytes(), filename=Path(arquivo).name, content_type="audio/ogg")
    try:
        async with http.post(
            URL, data=form,
            headers={"Authorization": f"Bearer {cfg.openrouter_key}"},
            timeout=aiohttp.ClientTimeout(total=TEMPO_LIMITE_S),
        ) as resp:
            status = resp.status
            corpo = await resp.read()
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as erro:
        raise FalhaTemporaria(f"OpenRouter sem resposta ({type(erro).__name__})") from None
    if status != 200:
        raise FalhaTemporaria(f"OpenRouter respondeu {status}: {_motivo(corpo)}")
    try:
        texto = json.loads(corpo)["text"]
    except (ValueError, KeyError, TypeError):
        raise FalhaTemporaria("OpenRouter respondeu sem texto") from None
    if not isinstance(texto, str):
        raise FalhaTemporaria("OpenRouter respondeu sem texto")
    return texto.strip()


def _motivo(corpo: bytes) -> str:
    """A mensagem de erro da OpenRouter, curta, para o log."""
    try:
        mensagem = json.loads(corpo)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return "sem detalhe"
    return str(mensagem)[:200]
