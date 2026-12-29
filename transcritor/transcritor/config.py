"""Configuração do transcritor, lida das variáveis de ambiente."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

MODOS = ("leitura", "chegada", "desligado")


@dataclass(frozen=True)
class Config:
    modo: str
    openrouter_key: str
    modelo: str
    provedor: str
    idioma: str | None
    max_minutos: int
    tempo_resposta_s: float
    openwa_url: str
    openwa_key: str
    cache_path: str
    tmp_dir: str


def _texto(env: Mapping[str, str], nome: str, padrao: str) -> str:
    return (env.get(nome) or "").strip() or padrao


def _numero(env: Mapping[str, str], nome: str, padrao, tipo):
    try:
        valor = tipo((env.get(nome) or "").strip())
    except ValueError:
        return padrao
    return valor if math.isfinite(valor) and valor > 0 else padrao


def carregar(env: Mapping[str, str]) -> Config:
    modo = (env.get("TRANSCRICAO_MODO") or "").strip().lower()
    if modo not in MODOS:
        modo = "leitura"
    openrouter_key = (env.get("OPENROUTER_API_KEY") or "").strip()
    openwa_key = (env.get("OPENWA_API_KEY") or "").strip()
    if modo != "desligado":
        if not openrouter_key:
            raise ValueError("falta OPENROUTER_API_KEY (ou use TRANSCRICAO_MODO=desligado)")
        if not openwa_key:
            raise ValueError("falta OPENWA_API_KEY (ou use TRANSCRICAO_MODO=desligado)")
    idioma = env.get("TRANSCRICAO_IDIOMA")
    idioma = "pt" if idioma is None else (idioma.strip() or None)
    return Config(
        modo=modo,
        openrouter_key=openrouter_key,
        modelo=_texto(env, "TRANSCRICAO_MODELO", "openai/whisper-large-v3"),
        provedor=_texto(env, "TRANSCRICAO_PROVEDOR", "deepinfra,together"),
        idioma=idioma,
        max_minutos=_numero(env, "TRANSCRICAO_MAX_MINUTOS", 60, int),
        tempo_resposta_s=_numero(env, "TRANSCRICAO_TEMPO_RESPOSTA_S", 40, float),
        openwa_url=_texto(env, "OPENWA_URL", "http://openwa:2785").rstrip("/"),
        openwa_key=openwa_key,
        cache_path=_texto(env, "CACHE_PATH", "/data/cache.sqlite"),
        tmp_dir=_texto(env, "TMP_DIR", "/tmp"),
    )
