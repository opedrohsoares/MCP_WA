import asyncio

import aiohttp
import pytest
from aiohttp import web

from transcritor import openwa
from transcritor.config import carregar
from transcritor.openrouter import FalhaTemporaria
from transcritor.openwa import MidiaGrande, MidiaIndisponivel, baixar_midia, registrar_webhook, remover_webhook

SESSAO = "sessao-1"
CHAT = "100000000000001@lid"
MSG = "false_100000000000001@lid_3EB0/ABC"
URL_WEBHOOK = "http://transcritor:8081/webhook"


class OpenWAFalso:
    def __init__(self):
        self.chamadas = []
        self.post = lambda: web.json_response({"mimetype": "audio/ogg", "sizeBytes": 5, "fetched": True})
        self.get = lambda: web.Response(body=b"bytes", content_type="audio/ogg")
        self.sessoes = [{"id": "s1"}, {"id": "s2"}]
        self.webhooks = {"s1": [], "s2": []}
        self.proximo = 1

    def app(self):
        app = web.Application()
        app.router.add_post("/api/sessions/{s}/messages/{chat}/{msg}/media", self._post_midia)
        app.router.add_get("/api/sessions/{s}/messages/{chat}/{msg}/media", self._get_midia)
        app.router.add_get("/api/sessions", self._sessoes)
        app.router.add_get("/api/sessions/{s}/webhooks", self._lista)
        app.router.add_post("/api/sessions/{s}/webhooks", self._cria)
        app.router.add_delete("/api/sessions/{s}/webhooks/{id}", self._apaga)
        return app

    def _nota(self, request, metodo):
        self.chamadas.append((metodo, request.raw_path, request.headers.get("X-API-Key"),
                              request.match_info.get("s"), request.match_info.get("chat"), request.match_info.get("msg")))

    async def _post_midia(self, request):
        self._nota(request, "POST")
        r = self.post()
        return await r if asyncio.iscoroutine(r) else r

    async def _get_midia(self, request):
        self._nota(request, "GET")
        r = self.get()
        return await r if asyncio.iscoroutine(r) else r

    async def _sessoes(self, request):
        return web.json_response(self.sessoes)

    async def _lista(self, request):
        return web.json_response(self.webhooks[request.match_info["s"]])

    async def _cria(self, request):
        dados = await request.json()
        novo = {"id": f"w{self.proximo}", **dados}
        self.proximo += 1
        self.webhooks[request.match_info["s"]].append(novo)
        return web.json_response(novo, status=201)

    async def _apaga(self, request):
        s = request.match_info["s"]
        self.webhooks[s] = [w for w in self.webhooks[s] if w["id"] != request.match_info["id"]]
        return web.Response(status=204)


@pytest.fixture
async def falso(aiohttp_server):
    f = OpenWAFalso()
    servidor = await aiohttp_server(f.app())
    f.cfg = carregar({"OPENROUTER_API_KEY": "k", "OPENWA_API_KEY": "owa-chave", "OPENWA_URL": str(servidor.make_url("")).rstrip("/")})
    return f


@pytest.fixture
async def http():
    async with aiohttp.ClientSession() as s:
        yield s


@pytest.fixture(autouse=True)
def sem_espera(monkeypatch):
    monkeypatch.setattr(openwa, "ESPERA_MAX_429_S", 0.01)


async def test_baixa_com_post_depois_get_e_grava_os_bytes(falso, http, tmp_path):
    destino = tmp_path / "midia"
    assert await baixar_midia(http, falso.cfg, SESSAO, CHAT, MSG, destino) == destino
    assert destino.read_bytes() == b"bytes"
    assert [c[0] for c in falso.chamadas] == ["POST", "GET"]
    assert all(c[2] == "owa-chave" for c in falso.chamadas)


async def test_ids_vao_codificados_no_caminho(falso, http, tmp_path):
    await baixar_midia(http, falso.cfg, SESSAO, CHAT, MSG, tmp_path / "m")
    metodo, caminho, _, s, chat, msg = falso.chamadas[0]
    assert caminho == "/api/sessions/sessao-1/messages/100000000000001%40lid/false_100000000000001%40lid_3EB0%2FABC/media"
    assert (s, chat, msg) == (SESSAO, CHAT, MSG)


async def test_sessao_com_barra_nao_muda_o_caminho(falso, http, tmp_path):
    await baixar_midia(http, falso.cfg, "../../x", CHAT, MSG, tmp_path / "m")
    assert falso.chamadas[0][1].startswith("/api/sessions/..%2F..%2Fx/messages/")
    assert falso.chamadas[0][3] == "../../x"


@pytest.mark.parametrize("corpo", [{"code": "MEDIA_GONE", "statusCode": 404}, {"message": "Message x not found", "statusCode": 404}])
async def test_404_e_midia_indisponivel(falso, http, tmp_path, corpo):
    falso.post = lambda: web.json_response(corpo, status=404)
    with pytest.raises(MidiaIndisponivel):
        await baixar_midia(http, falso.cfg, SESSAO, CHAT, MSG, tmp_path / "m")
    assert not (tmp_path / "m").exists()


async def test_404_no_get_e_midia_indisponivel(falso, http, tmp_path):
    falso.get = lambda: web.json_response({}, status=404)
    with pytest.raises(MidiaIndisponivel):
        await baixar_midia(http, falso.cfg, SESSAO, CHAT, MSG, tmp_path / "m")


async def test_413_e_midia_grande(falso, http, tmp_path):
    falso.post = lambda: web.json_response({}, status=413)
    with pytest.raises(MidiaGrande):
        await baixar_midia(http, falso.cfg, SESSAO, CHAT, MSG, tmp_path / "m")


async def test_arquivo_acima_do_teto_e_midia_grande(falso, http, tmp_path, monkeypatch):
    monkeypatch.setattr(openwa, "TETO_BYTES", 3)
    with pytest.raises(MidiaGrande):
        await baixar_midia(http, falso.cfg, SESSAO, CHAT, MSG, tmp_path / "m")
    assert not (tmp_path / "m").exists()


@pytest.mark.parametrize("status", [400, 401, 403, 409, 500, 503])
async def test_outros_erros_sao_falha_temporaria(falso, http, tmp_path, status):
    falso.post = lambda: web.json_response({}, status=status)
    with pytest.raises(FalhaTemporaria):
        await baixar_midia(http, falso.cfg, SESSAO, CHAT, MSG, tmp_path / "m")


async def test_429_tenta_de_novo_e_depois_desiste(falso, http, tmp_path):
    respostas = [web.json_response({}, status=429, headers={"Retry-After": "1"}), web.json_response({"fetched": True})]
    falso.post = lambda: respostas.pop(0)
    await baixar_midia(http, falso.cfg, SESSAO, CHAT, MSG, tmp_path / "m")
    assert [c[0] for c in falso.chamadas] == ["POST", "POST", "GET"]

    falso.chamadas.clear()
    falso.post = lambda: web.json_response({}, status=429)
    with pytest.raises(FalhaTemporaria):
        await baixar_midia(http, falso.cfg, SESSAO, CHAT, MSG, tmp_path / "n")
    assert [c[0] for c in falso.chamadas] == ["POST"] * 3


async def test_tempo_esgotado_e_falha_temporaria(falso, http, tmp_path, monkeypatch):
    monkeypatch.setattr(openwa, "TEMPO_LIMITE_S", 0.1)

    async def lenta():
        await asyncio.sleep(1)
        return web.json_response({})

    falso.post = lenta
    with pytest.raises(FalhaTemporaria):
        await baixar_midia(http, falso.cfg, SESSAO, CHAT, MSG, tmp_path / "m")


async def test_openwa_fora_do_ar_e_falha_temporaria(http, tmp_path):
    cfg = carregar({"OPENROUTER_API_KEY": "k", "OPENWA_API_KEY": "x", "OPENWA_URL": "http://127.0.0.1:1"})
    with pytest.raises(FalhaTemporaria):
        await baixar_midia(http, cfg, SESSAO, CHAT, MSG, tmp_path / "m")


async def test_registrar_webhook_duas_vezes_cria_um_so_por_sessao(falso, http):
    await registrar_webhook(http, falso.cfg, URL_WEBHOOK)
    await registrar_webhook(http, falso.cfg, URL_WEBHOOK)
    for s in ("s1", "s2"):
        (w,) = falso.webhooks[s]
        assert w["url"] == URL_WEBHOOK
        assert set(w["events"]) == {"message.received", "message.sent", "message.revoked"}


async def test_remover_webhook_tira_so_o_nosso(falso, http):
    falso.webhooks["s1"].append({"id": "outro", "url": "https://exemplo.test/x", "events": ["*"]})
    await registrar_webhook(http, falso.cfg, URL_WEBHOOK)
    await remover_webhook(http, falso.cfg, URL_WEBHOOK)
    await remover_webhook(http, falso.cfg, URL_WEBHOOK)
    assert [w["id"] for w in falso.webhooks["s1"]] == ["outro"]
    assert falso.webhooks["s2"] == []


async def test_webhook_com_openwa_fora_do_ar_e_falha_temporaria(http):
    cfg = carregar({"OPENROUTER_API_KEY": "k", "OPENWA_API_KEY": "x", "OPENWA_URL": "http://127.0.0.1:1"})
    with pytest.raises(FalhaTemporaria):
        await registrar_webhook(http, cfg, URL_WEBHOOK)
    with pytest.raises(FalhaTemporaria):
        await remover_webhook(http, cfg, URL_WEBHOOK)
