"""Repassa o tráfego ao OpenWA e acrescenta as transcrições às leituras de mensagens.

Só três ferramentas são tocadas (MessageList, MessageHistory, MessageSearch), e
só para ganhar um segundo bloco de texto. O bloco original do OpenWA nunca é
alterado, e qualquer problema devolve a resposta do OpenWA como veio.
"""

from __future__ import annotations

import asyncio
import json
import logging

import aiohttp
from aiohttp import web
from multidict import CIMultiDict
from yarl import URL

from .cache import Cache, _normalizar
from .config import Config
from .envelope import CORTADA, EM_ANDAMENTO, FALHOU, OMITIDA, extrair, montar_bloco

log = logging.getLogger(__name__)

FERRAMENTAS = {"MessageList", "MessageHistory", "MessageSearch"}
LIMITE_RESPOSTA = 2 * 1024 * 1024
LIMITE_PEDIDO = 16 * 1024 * 1024
LIMITE_BUSCA = 20
LIMITE_BLOCO = 80_000  # caracteres de transcrição por resposta (o OpenWA corta a dele em 100.000 bytes)
VIZINHANCA = 300  # caracteres de cada lado do termo nos achados da busca
TEMPO_CONFERENCIA_S = 10
TEMPO_DESTINO_S = 300

# Cabeçalhos que valem só para um salto; o tamanho e a codificação são recalculados.
_SALTO = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
    "transfer-encoding", "upgrade", "host", "content-length", "accept-encoding",
}

_TAREFAS = web.AppKey("tarefas", set)


def criar_app(cfg: Config, transcritor, cache: Cache, http: aiohttp.ClientSession) -> web.Application:
    app = web.Application(client_max_size=LIMITE_PEDIDO)
    app[_TAREFAS] = set()

    async def repassar(request: web.Request) -> web.StreamResponse:
        corpo = None
        chamada = None
        if request.method == "POST" and request.path == "/mcp":
            corpo = await request.read()
            if cfg.modo != "desligado":
                chamada = _chamada_de_mensagens(corpo)
        cabecalhos = {k: v for k, v in request.headers.items() if k.lower() not in _SALTO}
        # Sem compressão entre os contêineres: a resposta é repassada como veio.
        cabecalhos["Accept-Encoding"] = "identity"
        dados = corpo if corpo is not None else (request.content if request.can_read_body else None)
        try:
            resp = await http.request(
                request.method, URL(cfg.openwa_url + request.raw_path, encoded=True),
                headers=cabecalhos, data=dados, allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=TEMPO_DESTINO_S),
            )
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as erro:
            log.warning("OpenWA sem resposta (%s)", type(erro).__name__)
            return web.Response(status=502, text="OpenWA indisponível\n")
        try:
            saida_cab = [(k, v) for k, v in resp.headers.items() if k.lower() not in _SALTO]
            inicio = b""
            if chamada is not None and resp.status == 200:
                inicio, inteiro = await _ler_ate(resp, LIMITE_RESPOSTA)
                if inteiro:
                    chamada["pode_ler"] = _conferidor(http, cfg, cabecalhos)
                    novo = await _enriquecer(app, cfg, transcritor, cache, chamada, resp.headers.get("Content-Type", ""), inicio)
                    return web.Response(status=200, headers=_multi(saida_cab), body=novo)
            saida = web.StreamResponse(status=resp.status, headers=_multi(saida_cab))
            await saida.prepare(request)
            if inicio:
                await saida.write(inicio)
            async for pedaco in resp.content.iter_any():
                await saida.write(pedaco)
            await saida.write_eof()
            return saida
        finally:
            resp.release()

    app.router.add_route("*", "/{resto:.*}", repassar)
    return app


def _conferidor(http: aiohttp.ClientSession, cfg: Config, cabecalhos: dict):
    """Pergunta ao OpenWA, com a chave de quem pediu, se ela pode ler a conversa.

    O cache foi preenchido com a chave do transcritor; sem esta conferência a busca
    devolveria transcrições de conversas que a chave de quem pede não alcança.
    """
    sabidos: dict[tuple[str, str], bool] = {}
    cab = {k: v for k, v in cabecalhos.items() if k.lower() != "content-type"}

    async def pode_ler(sessao: str, chat: str) -> bool:
        if (sessao, chat) not in sabidos:
            sabidos[(sessao, chat)] = await _perguntar(sessao, chat)
        return sabidos[(sessao, chat)]

    async def _perguntar(sessao: str, chat: str) -> bool:
        pedido = {"jsonrpc": "2.0", "id": "acesso", "method": "tools/call",
                  "params": {"name": "MessageList", "arguments": {"sessionId": sessao, "chatId": chat, "limit": 1}}}
        try:
            async with http.post(cfg.openwa_url + "/mcp", json=pedido, headers=cab, allow_redirects=False,
                                 timeout=aiohttp.ClientTimeout(total=TEMPO_CONFERENCIA_S)) as resp:
                if resp.status != 200:
                    return False
                texto = (await resp.content.read(LIMITE_RESPOSTA)).decode("utf-8")
            for linha in [l[5:] for l in texto.split("\n") if l.startswith("data:")] or [texto]:
                try:
                    resposta = json.loads(linha)
                except ValueError:
                    continue
                if isinstance(resposta, dict) and resposta.get("id") == "acesso":
                    resultado = resposta.get("result")
                    return isinstance(resultado, dict) and not resultado.get("isError")
        except Exception as erro:
            log.warning("conferência de acesso falhou (%s)", type(erro).__name__)
        return False

    return pode_ler


def _trecho(texto: str, termo: str) -> str:
    """Só a vizinhança do termo, para a busca não devolver transcrições inteiras."""
    if len(texto) <= 2 * VIZINHANCA:
        return texto
    # Posição aproximada: tirar acentos quase não muda o comprimento do texto.
    onde = min(max(_normalizar(texto).find(_normalizar(termo)), 0), len(texto))
    ini, fim = max(onde - VIZINHANCA, 0), min(onde + len(termo) + VIZINHANCA, len(texto))
    return ("…" if ini else "") + texto[ini:fim] + ("…" if fim < len(texto) else "")


def _com_teto(itens: list[tuple]) -> list[tuple]:
    """Limita o total de texto do bloco; o que passa sai cortado ou omitido, com aviso."""
    resta, saida = LIMITE_BLOCO, []
    for item in itens:
        texto = item[1]
        if resta <= 0:
            texto = OMITIDA
        elif len(texto) > resta:
            texto = texto[:resta] + " " + CORTADA
        resta -= len(item[1])
        saida.append((item[0], texto, *item[2:]))
    return saida


def _multi(pares):
    return CIMultiDict(pares)


async def _ler_ate(resp: aiohttp.ClientResponse, limite: int) -> tuple[bytes, bool]:
    """Lê a resposta inteira se couber no limite; senão devolve o que leu e False."""
    partes, total = [], 0
    async for pedaco in resp.content.iter_any():
        partes.append(pedaco)
        total += len(pedaco)
        if total > limite:
            return b"".join(partes), False
    return b"".join(partes), True


def _chamada_de_mensagens(corpo: bytes) -> dict | None:
    """O pedido, se for um único tools/call de uma das três ferramentas de mensagens."""
    try:
        pedido = json.loads(corpo)
    except ValueError:
        return None
    if not isinstance(pedido, dict) or pedido.get("method") != "tools/call" or "id" not in pedido:
        return None
    params = pedido.get("params")
    if not isinstance(params, dict) or params.get("name") not in FERRAMENTAS:
        return None
    args = params.get("arguments")
    return {"id": pedido["id"], "nome": params["name"], "args": args if isinstance(args, dict) else {}}


async def _enriquecer(app, cfg, transcritor, cache, chamada, tipo: str, original: bytes) -> bytes:
    """A resposta com o bloco de transcrições, ou a original se não houver o que acrescentar."""
    try:
        if "text/event-stream" in tipo:
            return await _enriquecer_sse(app, cfg, transcritor, cache, chamada, original)
        if "application/json" in tipo:
            resposta = json.loads(original)
            if await _acrescentar(app, cfg, transcritor, cache, chamada, resposta):
                return _json(resposta)
    except Exception as erro:  # a leitura das mensagens nunca quebra por causa da transcrição
        log.error("enriquecimento falhou (%s); resposta original mantida", type(erro).__name__)
    return original


async def _enriquecer_sse(app, cfg, transcritor, cache, chamada, original: bytes) -> bytes:
    linhas = original.decode("utf-8").split("\n")
    for i, linha in enumerate(linhas):
        if not linha.startswith("data:"):
            continue
        try:
            resposta = json.loads(linha[5:])
        except ValueError:
            continue
        if await _acrescentar(app, cfg, transcritor, cache, chamada, resposta):
            linhas[i] = "data: " + _json(resposta).decode("utf-8")
            return "\n".join(linhas).encode("utf-8")
    return original


def _json(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _texto(valor) -> str | None:
    return valor if isinstance(valor, str) and valor else None


async def _acrescentar(app, cfg, transcritor, cache, chamada, resposta) -> bool:
    """Põe o bloco de transcrições em `resposta`. False se ela não for a resposta esperada."""
    if not isinstance(resposta, dict) or resposta.get("id") != chamada["id"]:
        return False
    resultado = resposta.get("result")
    if not isinstance(resultado, dict) or resultado.get("isError"):
        return False
    conteudo = resultado.get("content")
    if not isinstance(conteudo, list) or not conteudo:
        return False
    primeiro = conteudo[0]
    if not isinstance(primeiro, dict) or primeiro.get("type") != "text" or not isinstance(primeiro.get("text"), str):
        return False

    args = chamada["args"]
    sessao_args = _texto(args.get("sessionId"))
    extracao = extrair(primeiro["text"])

    # Sem sessão nos argumentos (busca), a exclusão vale pelo id da mensagem, em qualquer sessão.
    for apagada in extracao.apagadas:
        cache.apagar(sessao_args, apagada)

    pedidos, vistos = [], set()
    for midia in extracao.midias:
        sessao = sessao_args or midia.sessao
        if not sessao or midia.id in vistos:
            continue
        vistos.add(midia.id)
        tarefa = asyncio.ensure_future(transcritor.transcrever(sessao, midia.chat_id, midia.id))
        # A referência guardada mantém o trabalho vivo depois que a resposta sai.
        app[_TAREFAS].add(tarefa)
        tarefa.add_done_callback(app[_TAREFAS].discard)
        pedidos.append((midia.id, tarefa))

    if pedidos:
        await asyncio.wait([t for _, t in pedidos], timeout=cfg.tempo_resposta_s)
    itens: list[tuple] = []
    for ident, tarefa in pedidos:
        if not tarefa.done():
            itens.append((ident, EM_ANDAMENTO))
        elif tarefa.cancelled() or tarefa.exception() is not None:
            itens.append((ident, FALHOU))
        else:
            itens.append((ident, tarefa.result()))

    if chamada["nome"] == "MessageSearch":
        termo = _texto(args.get("q")) or _texto(args.get("query"))
        if termo:
            fora = set(vistos) | set(extracao.apagadas)
            pode_ler = chamada.get("pode_ler")
            for reg in cache.buscar(sessao_args, termo, chat_id=_texto(args.get("chatId")), limite=LIMITE_BUSCA):
                if reg.msg_id in fora or pode_ler is None or not await pode_ler(reg.sessao, reg.chat_id):
                    continue
                itens.append((reg.msg_id, _trecho(reg.texto, termo), {"origem": "busca", "chatId": reg.chat_id, "sessionId": reg.sessao}))

    if not itens:
        return False
    conteudo.append({"type": "text", "text": montar_bloco(_com_teto(itens))})
    return True
