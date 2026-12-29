"""Orquestra uma transcrição: cache, busca do arquivo, conversão e OpenRouter."""

from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
import time
from pathlib import Path

from .audio import LongaDemais, SemAudio, preparar
from .cache import Cache
from .config import Config
from .envelope import FALHOU, GRANDE_DEMAIS, INDISPONIVEL, SEM_AUDIO
from .openrouter import FalhaTemporaria, transcrever_trecho
from .openwa import MidiaGrande, MidiaIndisponivel, baixar_midia

log = logging.getLogger(__name__)

SIMULTANEAS = 3
SEM_FALA = "[sem fala reconhecida]"


class Transcritor:
    def __init__(self, cfg: Config, cache: Cache, http):
        self._cfg = cfg
        self._cache = cache
        self._http = http
        self._andamento: dict[tuple[str, str], asyncio.Task] = {}
        self._vagas = asyncio.Semaphore(SIMULTANEAS)

    def em_cache(self, sessao: str, msg_id: str) -> str | None:
        """A transcrição (ou o estado definitivo) já guardada, se houver."""
        registro = self._cache.obter(sessao, msg_id)
        if registro is None:
            return None
        return registro.texto if registro.texto is not None else registro.falha

    async def transcrever(self, sessao: str, chat_id: str, msg_id: str) -> str:
        """A transcrição ou um texto de estado. Nunca levanta exceção."""
        pronto = self.em_cache(sessao, msg_id)
        if pronto is not None:
            return pronto
        chave = (sessao, msg_id)
        tarefa = self._andamento.get(chave)
        if tarefa is None:
            tarefa = asyncio.ensure_future(self._trabalhar(sessao, chat_id, msg_id))
            self._andamento[chave] = tarefa
            tarefa.add_done_callback(lambda _: self._andamento.pop(chave, None))
        # shield: quem desiste de esperar não cancela o trabalho.
        return await asyncio.shield(tarefa)

    async def _trabalhar(self, sessao: str, chat_id: str, msg_id: str) -> str:
        inicio = time.monotonic()
        try:
            async with self._vagas:
                texto = await self._transcrever_arquivo(sessao, chat_id, msg_id)
        except MidiaIndisponivel:
            return self._definitiva(sessao, chat_id, msg_id, INDISPONIVEL)
        except (MidiaGrande, LongaDemais):
            return self._definitiva(sessao, chat_id, msg_id, GRANDE_DEMAIS)
        except SemAudio:
            return self._definitiva(sessao, chat_id, msg_id, SEM_AUDIO)
        except FalhaTemporaria as erro:
            log.warning("transcrição falhou (temporário): %s", erro)
            return FALHOU
        except Exception as erro:  # nunca propaga: a leitura das mensagens não pode quebrar
            log.error("transcrição falhou (inesperado): %s", type(erro).__name__)
            return FALHOU
        if not texto:
            return self._definitiva(sessao, chat_id, msg_id, SEM_FALA)
        self._cache.gravar(sessao, msg_id, chat_id, texto=texto)
        log.info("transcrição concluída em %.1f s (%d caracteres)", time.monotonic() - inicio, len(texto))
        return texto

    def _definitiva(self, sessao: str, chat_id: str, msg_id: str, estado: str) -> str:
        self._cache.gravar(sessao, msg_id, chat_id, falha=estado)
        log.info("transcrição encerrada sem texto: %s", estado)
        return estado

    async def _transcrever_arquivo(self, sessao: str, chat_id: str, msg_id: str) -> str:
        pasta = Path(tempfile.mkdtemp(prefix="transcricao-", dir=self._cfg.tmp_dir))
        try:
            origem = await baixar_midia(self._http, self._cfg, sessao, chat_id, msg_id, pasta / "midia")
            trechos = await preparar(origem, pasta, self._cfg.max_minutos)
            partes = [await transcrever_trecho(self._http, self._cfg, trecho) for trecho in trechos]
            return " ".join(p for p in partes if p)
        finally:
            shutil.rmtree(pasta, ignore_errors=True)
