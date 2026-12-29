import asyncio
from pathlib import Path

import pytest

from transcritor import servico
from transcritor.audio import LongaDemais, SemAudio
from transcritor.cache import Cache
from transcritor.config import carregar
from transcritor.envelope import FALHOU, GRANDE_DEMAIS, INDISPONIVEL, SEM_AUDIO
from transcritor.openrouter import FalhaTemporaria
from transcritor.openwa import MidiaGrande, MidiaIndisponivel
from transcritor.servico import Transcritor


class Dubles:
    def __init__(self, monkeypatch):
        self.baixadas = []
        self.trechos_pedidos = []
        self.dirs = []
        self.erro_baixar = None
        self.erro_preparar = None
        self.erro_trecho = None
        self.n_trechos = 3
        self.espera = 0
        self.ativos = 0
        self.pico = 0
        monkeypatch.setattr(servico, "baixar_midia", self.baixar)
        monkeypatch.setattr(servico, "preparar", self.preparar)
        monkeypatch.setattr(servico, "transcrever_trecho", self.trecho)

    async def baixar(self, http, cfg, sessao, chat_id, msg_id, destino):
        self.baixadas.append((sessao, chat_id, msg_id))
        self.dirs.append(Path(destino).parent)
        assert Path(destino).parent.is_dir()
        self.ativos += 1
        self.pico = max(self.pico, self.ativos)
        try:
            if self.espera:
                await asyncio.sleep(self.espera)
            if self.erro_baixar:
                raise self.erro_baixar
            Path(destino).write_bytes(b"x")
            return Path(destino)
        finally:
            self.ativos -= 1

    async def preparar(self, origem, destino, max_minutos):
        if self.erro_preparar:
            raise self.erro_preparar
        trechos = []
        for i in range(self.n_trechos):
            p = Path(destino) / f"trecho_{i:03d}.ogg"
            p.write_bytes(b"o")
            trechos.append(p)
        return trechos

    async def trecho(self, http, cfg, arquivo):
        self.trechos_pedidos.append(Path(arquivo).name)
        if self.erro_trecho:
            raise self.erro_trecho
        return f"parte{Path(arquivo).stem[-1]}"


@pytest.fixture
def d(monkeypatch):
    return Dubles(monkeypatch)


@pytest.fixture
def cache(tmp_path):
    c = Cache(str(tmp_path / "c.sqlite"))
    yield c
    c.fechar()


@pytest.fixture
def t(cache, tmp_path, d):
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    cfg = carregar({"OPENROUTER_API_KEY": "k", "OPENWA_API_KEY": "x", "TMP_DIR": str(tmp)})
    return Transcritor(cfg, cache, http=None)


async def test_caminho_feliz_une_os_trechos_e_grava(t, d, cache):
    assert await t.transcrever("s", "chat", "m1") == "parte0 parte1 parte2"
    assert cache.obter("s", "m1").texto == "parte0 parte1 parte2"
    assert cache.obter("s", "m1").chat_id == "chat"
    assert d.trechos_pedidos == ["trecho_000.ogg", "trecho_001.ogg", "trecho_002.ogg"]
    assert t.em_cache("s", "m1") == "parte0 parte1 parte2"
    assert t.em_cache("s", "outra") is None


async def test_segunda_chamada_nao_baixa_nem_transcreve(t, d):
    await t.transcrever("s", "chat", "m1")
    assert await t.transcrever("s", "chat", "m1") == "parte0 parte1 parte2"
    assert len(d.baixadas) == 1 and len(d.trechos_pedidos) == 3


@pytest.mark.parametrize("onde,erro,estado", [
    ("erro_baixar", MidiaIndisponivel(), INDISPONIVEL),
    ("erro_baixar", MidiaGrande(), GRANDE_DEMAIS),
    ("erro_preparar", LongaDemais(), GRANDE_DEMAIS),
    ("erro_preparar", SemAudio(), SEM_AUDIO),
])
async def test_falha_definitiva_e_gravada_e_nao_repetida(t, d, cache, onde, erro, estado):
    setattr(d, onde, erro)
    assert await t.transcrever("s", "chat", "m1") == estado
    assert cache.obter("s", "m1").falha == estado
    assert await t.transcrever("s", "chat", "m1") == estado
    assert t.em_cache("s", "m1") == estado
    assert len(d.baixadas) == 1


@pytest.mark.parametrize("onde", ["erro_baixar", "erro_preparar", "erro_trecho"])
async def test_falha_temporaria_nao_e_gravada_e_tenta_de_novo(t, d, cache, onde):
    setattr(d, onde, FalhaTemporaria("x"))
    assert await t.transcrever("s", "chat", "m1") == FALHOU
    assert cache.obter("s", "m1") is None
    setattr(d, onde, None)
    assert await t.transcrever("s", "chat", "m1") == "parte0 parte1 parte2"
    assert len(d.baixadas) == 2


async def test_excecao_inesperada_vira_falhou_sem_propagar(t, d, cache):
    d.erro_trecho = RuntimeError("bug")
    assert await t.transcrever("s", "chat", "m1") == FALHOU
    assert cache.obter("s", "m1") is None


async def test_chamadas_simultaneas_transcrevem_uma_vez(t, d):
    d.espera = 0.05
    a, b = await asyncio.gather(t.transcrever("s", "chat", "m1"), t.transcrever("s", "chat", "m1"))
    assert a == b == "parte0 parte1 parte2"
    assert len(d.baixadas) == 1 and len(d.trechos_pedidos) == 3


async def test_cancelar_quem_espera_nao_cancela_o_trabalho(t, d, cache):
    d.espera = 0.05
    quem_espera = asyncio.ensure_future(t.transcrever("s", "chat", "m1"))
    await asyncio.sleep(0.01)
    quem_espera.cancel()
    await asyncio.sleep(0.15)
    assert cache.obter("s", "m1").texto == "parte0 parte1 parte2"


@pytest.mark.parametrize("onde,erro", [(None, None), ("erro_preparar", SemAudio()), ("erro_trecho", FalhaTemporaria("x")), ("erro_trecho", RuntimeError("bug"))])
async def test_diretorio_temporario_some_ao_fim(t, d, tmp_path, onde, erro):
    if onde:
        setattr(d, onde, erro)
    await t.transcrever("s", "chat", "m1")
    assert d.dirs and not d.dirs[0].exists()
    assert list((tmp_path / "tmp").iterdir()) == []


async def test_no_maximo_tres_ao_mesmo_tempo(t, d):
    d.espera = 0.03
    await asyncio.gather(*(t.transcrever("s", "chat", f"m{i}") for i in range(8)))
    assert d.pico == 3
    assert len(d.baixadas) == 8


async def test_mesma_mensagem_em_sessoes_diferentes_sao_duas(t, d):
    await asyncio.gather(t.transcrever("s1", "chat", "m1"), t.transcrever("s2", "chat", "m1"))
    assert len(d.baixadas) == 2


async def test_texto_vazio_e_gravado_como_sem_fala(t, d, cache):
    d.n_trechos = 1

    async def mudo(http, cfg, arquivo):
        return ""

    servico.transcrever_trecho = mudo
    assert await t.transcrever("s", "chat", "m1") == servico.SEM_FALA
    assert cache.obter("s", "m1").falha == servico.SEM_FALA
