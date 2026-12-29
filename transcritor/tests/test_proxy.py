import asyncio
import json
import time
from pathlib import Path

import aiohttp
import pytest
from aiohttp import web
from yarl import URL

from transcritor.cache import Cache
from transcritor.config import carregar
from transcritor.envelope import EM_ANDAMENTO
from transcritor.proxy import criar_app

FIX = Path(__file__).parent / "fixtures"
CHAT = "100000000000001@lid"
SESSAO = "11111111-1111-4111-8111-111111111111"


def wa(i, me=False):
    return f"{'true' if me else 'false'}_{CHAT}_3EB0{i:016X}"


def chamada(nome, args, ident=7):
    return {"jsonrpc": "2.0", "id": ident, "method": "tools/call", "params": {"name": nome, "arguments": args}}


def resultado(texto, ident=7, **extra):
    return {"result": {"content": [{"type": "text", "text": texto}], **extra}, "jsonrpc": "2.0", "id": ident}


def sse(obj):
    return f"event: message\ndata: {json.dumps(obj, ensure_ascii=False, separators=(',', ':'))}\n\n".encode()


class TranscritorDuble:
    def __init__(self):
        self.pedidos = []
        self.demora = 0
        self.terminados = 0
        self.erro = None

    async def transcrever(self, sessao, chat_id, msg_id):
        self.pedidos.append((sessao, chat_id, msg_id))
        if self.erro:
            raise self.erro
        if self.demora:
            await asyncio.sleep(self.demora)
        self.terminados += 1
        return f"fala de {msg_id[-2:]}"


class Destino:
    def __init__(self):
        self.pedidos = []
        self.responder = lambda req, corpo: web.Response(body=sse(resultado((FIX / "message_list.txt").read_text())),
                                                         content_type="text/event-stream")

    async def rota(self, request):
        corpo = await request.read()
        self.pedidos.append({"metodo": request.method, "caminho": request.raw_path, "headers": dict(request.headers), "corpo": corpo})
        return self.responder(request, corpo)


@pytest.fixture
async def amb(aiohttp_server, aiohttp_client, tmp_path):
    destino = Destino()
    app_destino = web.Application()
    app_destino.router.add_route("*", "/{resto:.*}", destino.rota)
    servidor = await aiohttp_server(app_destino)
    cache = Cache(str(tmp_path / "c.sqlite"))
    http = aiohttp.ClientSession()
    duble = TranscritorDuble()

    async def montar(**env):
        cfg = carregar({"OPENROUTER_API_KEY": "k", "OPENWA_API_KEY": "x",
                        "OPENWA_URL": str(servidor.make_url("")).rstrip("/"), **env})
        return await aiohttp_client(criar_app(cfg, duble, cache, http))

    class Amb:
        pass

    a = Amb()
    a.destino, a.cache, a.duble, a.montar = destino, cache, duble, montar
    a.cliente = await montar()
    yield a
    await http.close()
    cache.fechar()


def ler_sse(corpo):
    (linha,) = [l for l in corpo.decode().split("\n") if l.startswith("data: ")]
    return json.loads(linha[6:])


def bloco(texto):
    linhas = texto.split("\n")
    assert linhas[0].startswith("TRANSCRIÇÕES DE ÁUDIO E VÍDEO")
    return json.loads(linhas[2])


async def test_repasse_get_com_query_e_cabecalhos(amb):
    amb.destino.responder = lambda req, corpo: web.Response(body=b"resposta", status=418, headers={"X-Teste": "1"}, content_type="text/plain")
    r = await amb.cliente.get(URL("/api/qualquer/coisa?a=1&b=%40x", encoded=True), headers={"Authorization": "Bearer t", "Host": "exemplo.test"})
    assert r.status == 418 and await r.read() == b"resposta"
    assert r.headers["X-Teste"] == "1" and r.headers["Content-Type"].startswith("text/plain")
    (p,) = amb.destino.pedidos
    assert (p["metodo"], p["caminho"]) == ("GET", "/api/qualquer/coisa?a=1&b=%40x")
    assert p["headers"]["Authorization"] == "Bearer t"
    assert p["headers"]["Host"] != "exemplo.test"


async def test_repasse_post_com_corpo(amb):
    amb.destino.responder = lambda req, corpo: web.json_response({"ok": True})
    r = await amb.cliente.post("/outro", data=b"\x00\x01corpo", headers={"Content-Type": "application/octet-stream"})
    assert await r.json() == {"ok": True}
    assert amb.destino.pedidos[0]["corpo"] == b"\x00\x01corpo"
    assert amb.destino.pedidos[0]["headers"]["Content-Type"] == "application/octet-stream"


@pytest.mark.parametrize("pedido", [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    chamada("SessionGetChats", {"sessionId": SESSAO}),
])
async def test_outras_chamadas_voltam_identicas(amb, pedido):
    original = sse(resultado((FIX / "message_list.txt").read_text(), pedido["id"]))
    amb.destino.responder = lambda req, corpo: web.Response(body=original, content_type="text/event-stream")
    r = await amb.cliente.post("/mcp", json=pedido)
    assert await r.read() == original
    assert json.loads(amb.destino.pedidos[0]["corpo"]) == pedido
    assert amb.duble.pedidos == []


async def test_message_list_ganha_bloco_de_transcricoes_em_sse(amb):
    original = (FIX / "message_list.txt").read_text()
    r = await amb.cliente.post("/mcp", json=chamada("MessageList", {"sessionId": SESSAO, "chatId": CHAT}))
    assert r.status == 200 and r.headers["Content-Type"].startswith("text/event-stream")
    corpo = await r.read()
    assert corpo.startswith(b"event: message\ndata: ") and corpo.endswith(b"\n\n")
    res = ler_sse(corpo)
    assert res["id"] == 7 and res["jsonrpc"] == "2.0"
    conteudo = res["result"]["content"]
    assert len(conteudo) == 2
    assert conteudo[0] == {"type": "text", "text": original}
    assert conteudo[1]["type"] == "text"
    assert bloco(conteudo[1]["text"]) == [
        {"messageId": wa(5), "transcricao": "fala de 05"},
        {"messageId": wa(4), "transcricao": "fala de 04"},
        {"messageId": wa(2, True), "transcricao": "fala de 02"},
    ]
    assert sorted(amb.duble.pedidos) == sorted([(SESSAO, CHAT, wa(5)), (SESSAO, CHAT, wa(4)), (SESSAO, CHAT, wa(2, True))])


async def test_message_history_em_json_usa_sessao_dos_argumentos(amb):
    original = (FIX / "message_history.txt").read_text()
    amb.destino.responder = lambda req, corpo: web.json_response(resultado(original))
    r = await amb.cliente.post("/mcp", json=chamada("MessageHistory", {"sessionId": "sessao-dos-args", "chatId": CHAT}))
    assert r.headers["Content-Type"].startswith("application/json")
    res = await r.json()
    assert res["result"]["content"][0]["text"] == original
    assert [i["messageId"] for i in bloco(res["result"]["content"][1]["text"])] == [wa(2, True), wa(4), wa(5)]
    assert {p[0] for p in amb.duble.pedidos} == {"sessao-dos-args"}


async def test_resposta_sem_audio_nem_video_volta_identica(amb):
    texto = 'UNTRUSTED\n<untrusted_whatsapp_data nonce="a">\n[{"id":"x","chatId":"c","type":"text","body":"oi"}]\n</untrusted_whatsapp_data nonce="a">'
    original = sse(resultado(texto))
    amb.destino.responder = lambda req, corpo: web.Response(body=original, content_type="text/event-stream")
    r = await amb.cliente.post("/mcp", json=chamada("MessageList", {"sessionId": SESSAO}))
    assert await r.read() == original


async def test_envelope_cortado_enriquece_o_que_da(amb):
    amb.destino.responder = lambda req, corpo: web.Response(body=sse(resultado((FIX / "message_list_cortado.txt").read_text())), content_type="text/event-stream")
    r = await amb.cliente.post("/mcp", json=chamada("MessageList", {"sessionId": SESSAO}))
    res = ler_sse(await r.read())
    assert [i["messageId"] for i in bloco(res["result"]["content"][1]["text"])] == [wa(5), wa(4)]


async def test_prazo_devolve_em_andamento_sem_cancelar(amb):
    cliente = await amb.montar(TRANSCRICAO_TEMPO_RESPOSTA_S="0.2")
    amb.duble.demora = 1
    inicio = time.monotonic()
    r = await cliente.post("/mcp", json=chamada("MessageList", {"sessionId": SESSAO}))
    res = ler_sse(await r.read())
    assert time.monotonic() - inicio < 0.5
    assert {i["transcricao"] for i in bloco(res["result"]["content"][1]["text"])} == {EM_ANDAMENTO}
    assert amb.duble.terminados == 0
    await asyncio.sleep(1.1)
    assert amb.duble.terminados == 3


async def test_mensagem_apagada_sai_do_cache_e_do_bloco(amb):
    amb.cache.gravar(SESSAO, wa(6), CHAT, texto="isto foi apagado")
    r = await amb.cliente.post("/mcp", json=chamada("MessageList", {"sessionId": SESSAO}))
    res = ler_sse(await r.read())
    assert amb.cache.obter(SESSAO, wa(6)) is None
    assert wa(6) not in [i["messageId"] for i in bloco(res["result"]["content"][1]["text"])]


async def test_busca_inclui_transcricoes_do_cache(amb):
    amb.cache.gravar(SESSAO, "antiga-1", CHAT, texto="A reunião ficou para terça")
    amb.cache.gravar(SESSAO, "antiga-2", "outra@lid", texto="reuniao cancelada")
    amb.cache.gravar(SESSAO, wa(4), CHAT, texto="reunião já listada")
    destino_com_permissao(amb, {CHAT, "outra@lid"}, busca=(FIX / "message_search.txt").read_text())
    r = await amb.cliente.post("/mcp", json=chamada("MessageSearch", {"q": "reuniao"}))
    itens = bloco(ler_sse(await r.read())["result"]["content"][1]["text"])
    assert itens[0] == {"messageId": wa(4), "transcricao": "fala de 04"}
    extras = {i["messageId"]: i for i in itens[1:]}
    assert extras == {
        "antiga-1": {"messageId": "antiga-1", "transcricao": "A reunião ficou para terça", "origem": "busca", "chatId": CHAT, "sessionId": SESSAO},
        "antiga-2": {"messageId": "antiga-2", "transcricao": "reuniao cancelada", "origem": "busca", "chatId": "outra@lid", "sessionId": SESSAO},
    }
    assert amb.duble.pedidos == [(SESSAO, CHAT, wa(4))]


async def test_busca_respeita_a_conversa_e_funciona_sem_hits(amb):
    amb.cache.gravar(SESSAO, "antiga-1", CHAT, texto="A reunião ficou para terça")
    amb.cache.gravar(SESSAO, "antiga-2", "outra@lid", texto="reuniao cancelada")
    destino_com_permissao(amb, {CHAT, "outra@lid"})
    r = await amb.cliente.post("/mcp", json=chamada("MessageSearch", {"q": "REUNIÃO", "chatId": "outra@lid"}))
    itens = bloco(ler_sse(await r.read())["result"]["content"][1]["text"])
    assert [i["messageId"] for i in itens] == ["antiga-2"]


async def test_modo_desligado_nao_mexe_em_nada(amb):
    cliente = await amb.montar(TRANSCRICAO_MODO="desligado")
    original = sse(resultado((FIX / "message_list.txt").read_text()))
    amb.destino.responder = lambda req, corpo: web.Response(body=original, content_type="text/event-stream")
    amb.cache.gravar(SESSAO, wa(6), CHAT, texto="fica")
    r = await cliente.post("/mcp", json=chamada("MessageList", {"sessionId": SESSAO}))
    assert await r.read() == original
    assert amb.duble.pedidos == [] and amb.cache.obter(SESSAO, wa(6)) is not None


@pytest.mark.parametrize("caso", ["erro", "lote", "naojson", "400", "500", "id-diferente", "sem-content", "gigante"])
async def test_respostas_fora_do_padrao_voltam_identicas(amb, caso):
    texto = (FIX / "message_list.txt").read_text()
    pedido = chamada("MessageList", {"sessionId": SESSAO})
    status = 200
    if caso == "erro":
        original = sse(resultado(texto, isError=True))
    elif caso == "lote":
        pedido = [pedido]
        original = sse([resultado(texto)])
    elif caso == "naojson":
        original = b"event: message\ndata: isto nao e json\n\n"
    elif caso in ("400", "500"):
        status = int(caso)
        original = sse(resultado(texto))
    elif caso == "id-diferente":
        original = sse(resultado(texto, ident=99))
    elif caso == "sem-content":
        original = sse({"jsonrpc": "2.0", "id": 7, "result": {"content": "x"}})
    else:
        original = sse(resultado(texto + " " * (2 * 1024 * 1024)))
    amb.destino.responder = lambda req, corpo: web.Response(body=original, status=status, content_type="text/event-stream")
    r = await amb.cliente.post("/mcp", json=pedido)
    assert r.status == status
    assert await r.read() == original
    assert amb.duble.pedidos == []


async def test_corpo_do_pedido_que_nao_e_json_e_repassado(amb):
    amb.destino.responder = lambda req, corpo: web.Response(body=b"x", status=400)
    r = await amb.cliente.post("/mcp", data=b"{nao json", headers={"Content-Type": "application/json"})
    assert r.status == 400 and await r.read() == b"x"
    assert amb.destino.pedidos[0]["corpo"] == b"{nao json"


async def test_excecao_no_enriquecimento_devolve_o_original(amb):
    amb.duble.erro = RuntimeError("bug")
    original = sse(resultado((FIX / "message_list.txt").read_text()))
    amb.destino.responder = lambda req, corpo: web.Response(body=original, content_type="text/event-stream")
    r = await amb.cliente.post("/mcp", json=chamada("MessageList", {"sessionId": SESSAO}))
    assert r.status == 200
    res = ler_sse(await r.read())
    assert res["result"]["content"][0]["text"] == (FIX / "message_list.txt").read_text()
    assert all(i["transcricao"] == "[transcrição falhou, tente de novo]" for i in bloco(res["result"]["content"][1]["text"]))


async def test_cache_quebrado_devolve_o_original(amb):
    amb.cache.fechar()
    original = sse(resultado((FIX / "message_search.txt").read_text()))
    amb.destino.responder = lambda req, corpo: web.Response(body=original, content_type="text/event-stream")
    r = await amb.cliente.post("/mcp", json=chamada("MessageSearch", {"q": "x"}))
    assert await r.read() == original
    amb.cache.__init__(":memory:")


async def test_outros_eventos_do_sse_ficam_como_estavam(amb):
    aviso = b'event: message\ndata: {"jsonrpc":"2.0","method":"notifications/progress","params":{"p":1}}\n\n'
    amb.destino.responder = lambda req, corpo: web.Response(body=aviso + sse(resultado((FIX / "message_list.txt").read_text())), content_type="text/event-stream")
    r = await amb.cliente.post("/mcp", json=chamada("MessageList", {"sessionId": SESSAO}))
    corpo = await r.read()
    assert corpo.startswith(aviso)
    dados = [json.loads(l[6:]) for l in corpo.decode().split("\n") if l.startswith("data: ")]
    assert len(dados[1]["result"]["content"]) == 2


async def test_destino_fora_do_ar_responde_502(aiohttp_client, tmp_path):
    cfg = carregar({"OPENROUTER_API_KEY": "k", "OPENWA_API_KEY": "x", "OPENWA_URL": "http://127.0.0.1:1"})
    cache = Cache(str(tmp_path / "c.sqlite"))
    async with aiohttp.ClientSession() as http:
        cliente = await aiohttp_client(criar_app(cfg, TranscritorDuble(), cache, http))
        assert (await cliente.get("/x")).status == 502
        assert (await cliente.post("/mcp", json=chamada("MessageList", {"sessionId": SESSAO}))).status == 502
    cache.fechar()


VAZIO = 'UNTRUSTED\n<untrusted_whatsapp_data nonce="a">\n{"hits":[],"total":0,"tookMs":1,"provider":"x"}\n</untrusted_whatsapp_data nonce="a">'


def destino_com_permissao(amb, permitidas, estado=200, busca=None):
    """Busca sem hits; a conferência de acesso (MessageList) só passa para as conversas permitidas."""
    def responder(req, corpo):
        pedido = json.loads(corpo)
        if pedido["params"]["name"] == "MessageList":
            chat = pedido["params"]["arguments"]["chatId"]
            if estado != 200:
                return web.Response(status=estado)
            return web.Response(body=sse(resultado("ok" if chat in permitidas else "Forbidden", ident=pedido["id"], **({} if chat in permitidas else {"isError": True}))),
                                content_type="text/event-stream")
        return web.Response(body=sse(resultado(busca or VAZIO)), content_type="text/event-stream")
    amb.destino.responder = responder


async def test_busca_so_devolve_cache_de_conversa_que_a_chave_de_quem_pede_pode_ler(amb):
    amb.cache.gravar(SESSAO, "m1", CHAT, texto="reunião de terça")
    amb.cache.gravar(SESSAO, "m2", "proibida@lid", texto="reunião secreta")
    amb.cache.gravar("outra-sessao", "m3", "proibida@lid", texto="reunião de outra sessão")
    destino_com_permissao(amb, {CHAT})
    r = await amb.cliente.post("/mcp", json=chamada("MessageSearch", {"q": "reuniao"}), headers={"X-API-Key": "chave-de-quem-pede"})
    itens = bloco(ler_sse(await r.read())["result"]["content"][1]["text"])
    assert [i["messageId"] for i in itens] == ["m1"]
    conferencias = [json.loads(p["corpo"]) for p in amb.destino.pedidos[1:]]
    assert sorted((c["params"]["arguments"]["sessionId"], c["params"]["arguments"]["chatId"]) for c in conferencias) == sorted(
        [(SESSAO, CHAT), (SESSAO, "proibida@lid"), ("outra-sessao", "proibida@lid")])
    assert all(c["params"]["name"] == "MessageList" and c["params"]["arguments"]["limit"] == 1 for c in conferencias)
    assert all(p["headers"]["X-API-Key"] == "chave-de-quem-pede" and p["caminho"] == "/mcp" for p in amb.destino.pedidos[1:])


async def test_busca_sem_conferencia_possivel_nao_devolve_cache(amb):
    amb.cache.gravar(SESSAO, "m1", CHAT, texto="reunião de terça")
    destino_com_permissao(amb, {CHAT}, estado=500)
    r = await amb.cliente.post("/mcp", json=chamada("MessageSearch", {"q": "reuniao"}))
    assert len(ler_sse(await r.read())["result"]["content"]) == 1


async def test_busca_devolve_so_o_trecho_em_volta_do_termo(amb):
    longo = "a" * 5000 + " a reunião ficou para terça " + "b" * 5000
    amb.cache.gravar(SESSAO, "m1", CHAT, texto=longo)
    destino_com_permissao(amb, {CHAT})
    r = await amb.cliente.post("/mcp", json=chamada("MessageSearch", {"q": "reunião"}))
    (item,) = bloco(ler_sse(await r.read())["result"]["content"][1]["text"])
    assert "reunião ficou para terça" in item["transcricao"]
    assert len(item["transcricao"]) < 800 and item["transcricao"].startswith("…") and item["transcricao"].endswith("…")


async def test_bloco_de_transcricoes_tem_teto_de_tamanho(amb, monkeypatch):
    from transcritor import proxy
    from transcritor.envelope import CORTADA, OMITIDA

    monkeypatch.setattr(proxy, "LIMITE_BLOCO", 100)

    async def transcrever(sessao, chat_id, msg_id):
        return "x" * 70

    amb.duble.transcrever = transcrever
    r = await amb.cliente.post("/mcp", json=chamada("MessageList", {"sessionId": SESSAO, "chatId": CHAT}))
    textos = [i["transcricao"] for i in bloco(ler_sse(await r.read())["result"]["content"][1]["text"])]
    assert textos == ["x" * 70, "x" * 30 + " " + CORTADA, OMITIDA]


async def test_trecho_da_busca_acha_o_termo_escrito_sem_acento(amb):
    amb.cache.gravar(SESSAO, "m1", CHAT, texto="a" * 5000 + " a reunião ficou para terça " + "b" * 5000)
    destino_com_permissao(amb, {CHAT})
    r = await amb.cliente.post("/mcp", json=chamada("MessageSearch", {"q": "REUNIAO"}))
    (item,) = bloco(ler_sse(await r.read())["result"]["content"][1]["text"])
    assert "reunião ficou para terça" in item["transcricao"]


async def test_apagada_sai_do_cache_mesmo_sem_sessao_nos_argumentos(amb):
    # Sem sessionId na chamada (como na busca), a exclusão vale pelo id da mensagem.
    amb.cache.gravar(SESSAO, wa(6), CHAT, texto="isto foi apagado")
    r = await amb.cliente.post("/mcp", json=chamada("MessageList", {}))
    await r.read()
    assert amb.cache.obter(SESSAO, wa(6)) is None
