import asyncio

import pytest
from aiohttp import web

from transcritor import chegada
from transcritor.cache import Cache
from transcritor.chegada import URL_WEBHOOK, criar_app_chegada, manter_webhook
from transcritor.config import carregar
from transcritor.openrouter import FalhaTemporaria

CHAT = "100000000000001@lid"
MSG = f"false_{CHAT}_3EB0AAAA"


def cfg_de(modo):
    return carregar({"OPENROUTER_API_KEY": "k", "OPENWA_API_KEY": "x", "TRANSCRICAO_MODO": modo})


def evento(nome, **data):
    return {"event": nome, "timestamp": "2026-12-29T22:00:00.000Z", "sessionId": "s1", "idempotencyKey": "i", "deliveryId": "d",
            "data": {"id": MSG, "chatId": CHAT, "from": CHAT, "body": "", **data}}


class Duble:
    def __init__(self):
        self.pedidos = []
        self.liberar = asyncio.Event()
        self.terminados = 0

    async def transcrever(self, sessao, chat_id, msg_id):
        self.pedidos.append((sessao, chat_id, msg_id))
        await self.liberar.wait()
        self.terminados += 1
        return "texto"


@pytest.fixture
def cache(tmp_path):
    c = Cache(str(tmp_path / "c.sqlite"))
    yield c
    c.fechar()


@pytest.fixture
async def amb(aiohttp_client, cache):
    duble = Duble()
    cliente = await aiohttp_client(criar_app_chegada(cfg_de("chegada"), duble, cache))
    return cliente, duble, cache


def test_url_do_webhook():
    assert URL_WEBHOOK == "http://transcritor:8081/webhook"


@pytest.mark.parametrize("nome", ["message.received", "message.sent"])
@pytest.mark.parametrize("tipo", ["audio", "ptt", "video"])
async def test_midia_responde_na_hora_e_transcreve_em_segundo_plano(amb, nome, tipo):
    cliente, duble, _ = amb
    r = await cliente.post("/webhook", json=evento(nome, type=tipo))
    assert r.status == 200
    assert duble.pedidos == [("s1", CHAT, MSG)]
    assert duble.terminados == 0
    duble.liberar.set()
    await asyncio.sleep(0.01)
    assert duble.terminados == 1


async def test_id_pode_vir_como_wamessageid(amb):
    cliente, duble, _ = amb
    dados = evento("message.received", type="audio")
    dados["data"]["id"] = "uuid-interno"
    dados["data"]["waMessageId"] = MSG
    await cliente.post("/webhook", json=dados)
    assert duble.pedidos == [("s1", CHAT, MSG)]


@pytest.mark.parametrize("tipo", ["text", "image", "document", None, 5])
async def test_texto_e_foto_nao_disparam_nada(amb, tipo):
    cliente, duble, _ = amb
    r = await cliente.post("/webhook", json=evento("message.received", type=tipo))
    assert r.status == 200 and duble.pedidos == []


async def test_mensagem_apagada_sai_do_cache(amb):
    cliente, duble, cache = amb
    cache.gravar("s1", MSG, CHAT, texto="apagar isto")
    cache.gravar("s1", "outra", CHAT, texto="fica")
    r = await cliente.post("/webhook", json=evento("message.revoked", type="revoked"))
    assert r.status == 200
    assert cache.obter("s1", MSG) is None and cache.obter("s1", "outra") is not None
    assert duble.pedidos == []


@pytest.mark.parametrize("corpo", [b"{nao json", b"[1,2]", b'"x"', b'{"event":"session.status","sessionId":"s1","data":{}}',
                                   b'{"event":"message.received","data":{"type":"audio","id":"a","chatId":"c"}}',
                                   b'{"event":"message.received","sessionId":"s1","data":"x"}',
                                   b'{"event":"message.received","sessionId":"s1","data":{"type":"audio","chatId":"c"}}',
                                   b'{"event":"message.received","sessionId":"s1","data":{"type":"audio","id":"a"}}', b""])
async def test_corpo_invalido_ou_evento_desconhecido_responde_200_sem_fazer_nada(amb, corpo):
    cliente, duble, _ = amb
    r = await cliente.post("/webhook", data=corpo, headers={"Content-Type": "application/json"})
    assert r.status == 200 and duble.pedidos == []


@pytest.mark.parametrize("modo", ["leitura", "desligado"])
async def test_fora_do_modo_chegada_a_rota_responde_404(aiohttp_client, cache, modo):
    duble = Duble()
    cfg = cfg_de(modo) if modo != "desligado" else carregar({"TRANSCRICAO_MODO": "desligado"})
    cliente = await aiohttp_client(criar_app_chegada(cfg, duble, cache))
    r = await cliente.post("/webhook", json=evento("message.received", type="audio"))
    assert r.status == 404 and duble.pedidos == []


async def test_outras_rotas_respondem_404(amb):
    cliente, _, _ = amb
    assert (await cliente.get("/webhook")).status == 405
    assert (await cliente.post("/outra")).status == 404


class Chamadas:
    def __init__(self, monkeypatch, falhas=0):
        self.registrar, self.remover, self.falhas = [], [], falhas
        monkeypatch.setattr(chegada, "registrar_webhook", self._registrar)
        monkeypatch.setattr(chegada, "remover_webhook", self._remover)

    async def _registrar(self, http, cfg, url):
        self.registrar.append(url)
        if len(self.registrar) <= self.falhas:
            raise FalhaTemporaria("fora do ar")

    async def _remover(self, http, cfg, url):
        self.remover.append(url)
        if len(self.remover) <= self.falhas:
            raise FalhaTemporaria("fora do ar")


async def test_em_chegada_registra_o_webhook(monkeypatch):
    c = Chamadas(monkeypatch)
    await manter_webhook(cfg_de("chegada"), None, repetir_s=None)
    assert c.registrar == ["http://transcritor:8081/webhook"] and c.remover == []


async def test_em_leitura_remove_o_webhook(monkeypatch):
    c = Chamadas(monkeypatch)
    await manter_webhook(cfg_de("leitura"), None, repetir_s=None)
    assert c.remover == ["http://transcritor:8081/webhook"] and c.registrar == []


async def test_em_desligado_remove_se_tiver_chave_e_nao_faz_nada_sem_ela(monkeypatch):
    c = Chamadas(monkeypatch)
    await manter_webhook(carregar({"TRANSCRICAO_MODO": "desligado"}), None, repetir_s=None)
    assert c.remover == [] and c.registrar == []
    await manter_webhook(carregar({"TRANSCRICAO_MODO": "desligado", "OPENWA_API_KEY": "x"}), None, repetir_s=None)
    assert c.remover == ["http://transcritor:8081/webhook"]


async def test_tenta_de_novo_enquanto_o_openwa_nao_responde(monkeypatch):
    c = Chamadas(monkeypatch, falhas=2)
    await asyncio.wait_for(manter_webhook(cfg_de("chegada"), None, intervalo_s=0.01, repetir_s=None), 1)
    assert len(c.registrar) == 3


async def test_erro_inesperado_tambem_e_tentado_de_novo(monkeypatch):
    c = Chamadas(monkeypatch)
    vezes = []

    async def quebra(http, cfg, url):
        vezes.append(1)
        if len(vezes) < 2:
            raise RuntimeError("bug")

    monkeypatch.setattr(chegada, "registrar_webhook", quebra)
    await asyncio.wait_for(manter_webhook(cfg_de("chegada"), None, intervalo_s=0.01, repetir_s=None), 1)
    assert len(vezes) == 2


async def test_em_chegada_repete_para_alcancar_sessoes_novas(monkeypatch):
    c = Chamadas(monkeypatch)
    tarefa = asyncio.ensure_future(manter_webhook(cfg_de("chegada"), None, intervalo_s=0.01, repetir_s=0.02))
    await asyncio.sleep(0.1)
    tarefa.cancel()
    assert len(c.registrar) >= 3


async def test_apagada_no_whatsapp_web_usa_o_revokedid(amb):
    # No motor whatsapp-web.js o "id" é o do aviso de exclusão; a mensagem apagada vem em "revokedId".
    cliente, _, cache = amb
    cache.gravar("s1", MSG, CHAT, texto="apagar isto")
    dados = evento("message.revoked", type="revoked", revokedId=MSG)
    dados["data"]["id"] = f"false_{CHAT}_AVISO"
    r = await cliente.post("/webhook", json=dados)
    assert r.status == 200 and cache.obter("s1", MSG) is None
