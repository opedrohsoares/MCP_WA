import asyncio
import inspect
import json

import aiohttp
import pytest
from aiohttp import web

from transcritor import openrouter
from transcritor.config import carregar
from transcritor.openrouter import FalhaTemporaria, transcrever_trecho

CFG = carregar({"OPENROUTER_API_KEY": "sk-or-teste", "OPENWA_API_KEY": "x"})


@pytest.fixture
def arquivo(tmp_path):
    p = tmp_path / "trecho_000.ogg"
    p.write_bytes(b"OggS-bytes-de-teste")
    return p


@pytest.fixture
async def falso(aiohttp_server, monkeypatch):
    estado = {"pedidos": [], "resposta": lambda: web.json_response({"text": " olá ", "usage": {"seconds": 1, "cost": 0.0}})}

    async def rota(request):
        campos = {}
        leitor = await request.multipart()
        async for parte in leitor:
            campos[parte.name] = {"valor": await parte.read(), "arquivo": parte.filename, "tipo": parte.headers.get("Content-Type")}
        estado["pedidos"].append({"auth": request.headers.get("Authorization"), "campos": campos})
        return await estado["resposta"]() if inspect.iscoroutinefunction(estado["resposta"]) else estado["resposta"]()

    app = web.Application()
    app.router.add_post("/api/v1/audio/transcriptions", rota)
    servidor = await aiohttp_server(app)
    monkeypatch.setattr(openrouter, "URL", str(servidor.make_url("/api/v1/audio/transcriptions")))
    return estado


@pytest.fixture
async def http():
    async with aiohttp.ClientSession() as s:
        yield s


async def test_requisicao_multipart_com_zdr(falso, http, arquivo):
    assert await transcrever_trecho(http, CFG, arquivo) == "olá"
    (pedido,) = falso["pedidos"]
    assert pedido["auth"] == "Bearer sk-or-teste"
    campos = pedido["campos"]
    assert campos["model"]["valor"] == b"openai/whisper-large-v3"
    assert campos["language"]["valor"] == b"pt"
    assert json.loads(campos["provider"]["valor"]) == {"zdr": True, "only": ["deepinfra", "together"], "order": ["deepinfra", "together"]}
    assert campos["file"]["valor"] == b"OggS-bytes-de-teste"
    assert campos["file"]["arquivo"] == "trecho_000.ogg"
    assert campos["file"]["tipo"] == "audio/ogg"


async def test_um_so_provedor(falso, http, arquivo):
    cfg = carregar({"OPENROUTER_API_KEY": "k", "OPENWA_API_KEY": "x", "TRANSCRICAO_PROVEDOR": " DeepInfra "})
    await transcrever_trecho(http, cfg, arquivo)
    assert json.loads(falso["pedidos"][0]["campos"]["provider"]["valor"]) == {"zdr": True, "only": ["deepinfra"], "order": ["deepinfra"]}


async def test_sem_idioma_nao_envia_language(falso, http, arquivo):
    cfg = carregar({"OPENROUTER_API_KEY": "k", "OPENWA_API_KEY": "x", "TRANSCRICAO_IDIOMA": ""})
    await transcrever_trecho(http, cfg, arquivo)
    assert "language" not in falso["pedidos"][0]["campos"]


async def test_texto_vazio_e_resposta_valida(falso, http, arquivo):
    falso["resposta"] = lambda: web.json_response({"text": "  "})
    assert await transcrever_trecho(http, CFG, arquivo) == ""


@pytest.mark.parametrize("status", [401, 402, 404, 429, 500, 503])
async def test_status_de_erro_e_falha_temporaria(falso, http, arquivo, status):
    falso["resposta"] = lambda: web.json_response({"error": {"message": "x"}}, status=status)
    with pytest.raises(FalhaTemporaria):
        await transcrever_trecho(http, CFG, arquivo)


@pytest.mark.parametrize("corpo", ["<html>oi</html>", '{"semtexto": 1}', '{"text": 5}', "[1]", '{"error": {"message": "x"}}'])
async def test_corpo_inesperado_e_falha_temporaria(falso, http, arquivo, corpo):
    falso["resposta"] = lambda: web.Response(text=corpo, content_type="application/json")
    with pytest.raises(FalhaTemporaria):
        await transcrever_trecho(http, CFG, arquivo)


async def test_estouro_de_tempo_e_falha_temporaria(falso, http, arquivo, monkeypatch):
    assert openrouter.TEMPO_LIMITE_S == 90
    monkeypatch.setattr(openrouter, "TEMPO_LIMITE_S", 0.1)

    async def lenta():
        await asyncio.sleep(1)
        return web.json_response({"text": "tarde"})

    falso["resposta"] = lenta
    with pytest.raises(FalhaTemporaria):
        await transcrever_trecho(http, CFG, arquivo)


async def test_servidor_fora_do_ar_e_falha_temporaria(http, arquivo, monkeypatch):
    monkeypatch.setattr(openrouter, "URL", "http://127.0.0.1:1/api/v1/audio/transcriptions")
    with pytest.raises(FalhaTemporaria):
        await transcrever_trecho(http, CFG, arquivo)


async def test_falha_nao_carrega_a_chave(falso, http, arquivo):
    falso["resposta"] = lambda: web.json_response({"error": {"message": "x"}}, status=401)
    with pytest.raises(FalhaTemporaria) as erro:
        await transcrever_trecho(http, CFG, arquivo)
    assert "sk-or-teste" not in str(erro.value)


def test_url_padrao():
    assert openrouter.URL == "https://openrouter.ai/api/v1/audio/transcriptions"
