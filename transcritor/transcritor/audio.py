"""Prepara a mídia para transcrever: extrai o áudio, reduz e divide em trechos."""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

TRECHO_S = 600
TEMPO_FFPROBE_S = 30
TEMPO_FFMPEG_S = 600
# A mídia vem de terceiros: só arquivo local e só os contêineres que o WhatsApp entrega.
_SO_MIDIA = ("-protocol_whitelist", "file", "-format_whitelist", "ogg,mov,matroska,mp3,aac,wav,amr,flac")


class SemAudio(Exception):
    """O arquivo não tem trilha de áudio legível."""


class FalhaNaConversao(Exception):
    """A conversão falhou numa mídia que tem trilha de áudio (falta de espaço, de memória, arquivo truncado)."""


class LongaDemais(Exception):
    """A mídia passa do limite de minutos."""


async def _rodar(programa: str, *args: str, limite: float) -> tuple[int, str]:
    # Ambiente mínimo: as chaves do serviço não chegam ao ffmpeg.
    ambiente = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "LC_ALL": "C"}
    proc = await asyncio.create_subprocess_exec(
        programa, *args, env=ambiente,
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        saida, _ = await asyncio.wait_for(proc.communicate(), limite)
    except BaseException:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        raise
    return proc.returncode, saida.decode("utf-8", "replace")


async def _duracao_do_audio(origem: str) -> float | None:
    """Duração em segundos; SemAudio se não houver trilha de áudio."""
    codigo, saida = await _rodar(
        "ffprobe", "-v", "error", *_SO_MIDIA, "-select_streams", "a:0",
        "-show_entries", "stream=codec_name:format=duration", "-of", "default=noprint_wrappers=1", origem,
        limite=TEMPO_FFPROBE_S,
    )
    campos = dict(linha.split("=", 1) for linha in saida.splitlines() if "=" in linha)
    if codigo != 0 or not campos.get("codec_name"):
        raise SemAudio()
    try:
        return float(campos.get("duration", ""))
    except ValueError:
        return None


async def preparar(origem: Path, destino: Path, max_minutos: int) -> list[Path]:
    """Trechos Ogg/Opus mono, 16 kHz, 24 kbps, de até 10 minutos, em ordem."""
    origem = Path(origem)
    if not origem.is_file() or origem.stat().st_size == 0:
        raise SemAudio()
    # Caminho absoluto: um nome começado por "-" nunca é lido como opção.
    entrada = str(origem.resolve())
    limite_s = max_minutos * 60
    duracao = await _duracao_do_audio(entrada)
    if duracao is not None and duracao > limite_s:
        raise LongaDemais()
    padrao = str(Path(destino).resolve() / "trecho_%03d.ogg")
    codigo, _ = await _rodar(
        "ffmpeg", "-nostdin", "-loglevel", "error", "-y", *_SO_MIDIA, "-i", entrada,
        "-map", "0:a:0", "-vn", "-sn", "-dn",
        # Sem duração conhecida, o corte garante o limite mesmo assim.
        "-t", str(limite_s),
        "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", "24k",
        "-f", "segment", "-segment_time", str(TRECHO_S), "-reset_timestamps", "1", padrao,
        limite=TEMPO_FFMPEG_S,
    )
    trechos = sorted(p for p in Path(destino).glob("trecho_*.ogg") if p.stat().st_size > 0)
    if codigo != 0 or not trechos:
        for p in Path(destino).glob("trecho_*.ogg"):
            p.unlink(missing_ok=True)
        # A trilha existe (o ffprobe a viu): a falha é da conversão e pode não se repetir.
        raise FalhaNaConversao(f"ffmpeg terminou com código {codigo}")
    return trechos
