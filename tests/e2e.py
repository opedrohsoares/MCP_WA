"""Fluxo OAuth e tentativas de abuso contra a instância local. Chamado por testar.sh."""
import base64, hashlib, http.client, json, re, secrets, socket, ssl, sys
import urllib.parse as U

senha = open(sys.argv[1]).read().strip()
arq_token, fase = sys.argv[2:4]
HOST, CB = "mcp.localhost", "https://claude.ai/api/mcp/auth_callback"
FORM = {"Content-Type": "application/x-www-form-urlencoded"}
TELA = {**FORM, "Origin": "https://" + HOST}  # o navegador informa a origem ao enviar um formulário
JSON = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
tls = ssl._create_unverified_context()  # certificado local do Caddy
cookies, falhas = {}, 0


def req(metodo, caminho, corpo=None, cab={}, navegador=False):
    c = http.client.HTTPSConnection(HOST, 443, timeout=60)
    c.sock = tls.wrap_socket(socket.create_connection(("127.0.0.1", 443)), server_hostname=HOST)
    cab = dict(cab)
    if navegador and cookies:
        cab["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    c.request(metodo, caminho, corpo, cab)
    r = c.getresponse()
    texto = r.read().decode("utf8", "replace")
    if navegador:
        for k, v in r.getheaders():
            if k.lower() == "set-cookie":
                nome, _, resto = v.partition("=")
                cookies[nome] = resto.split(";")[0]
    return r.status, {k.lower(): v for k, v in r.getheaders()}, texto


def confere(nome, obtido, esperado):
    global falhas
    ok = obtido == esperado
    falhas += not ok
    print("OK   " if ok else "FALHA", nome, "" if ok else f"obtido {obtido}, esperado {esperado}")


def rpc(metodo, params={}):
    return json.dumps({"jsonrpc": "2.0", "id": 1, "method": metodo, "params": params})


def registra(retorno):
    return req("POST", "/.idp/register", json.dumps({
        "client_name": "teste", "redirect_uris": [retorno], "response_types": ["code"],
        "grant_types": ["authorization_code", "refresh_token"], "token_endpoint_auth_method": "none"}), JSON)


def estranho():
    for forja in (None, "CF-Connecting-IP", "X-Forwarded-For", "X-Real-IP"):
        h = {forja: "160.79.104.10"} if forja else {}
        for caminho in ("/mcp", "/.idp/token", "/.idp/register"):
            confere(f"{caminho} com {forja or 'IP real'}", req("POST", caminho, "{}", {**JSON, **h})[0], 404)
    cab = req("GET", "/")[1]
    confere("cabeçalhos de segurança", [k for k in ("strict-transport-security", "x-content-type-options", "content-security-policy", "cache-control") if k not in cab], [])


def fechada():
    confere("registro", registra(CB)[0], 404)
    confere("tela de senha", req("GET", "/.auth/login")[0], 404)
    confere("envio de senha", req("POST", "/.auth/login", "password=x", FORM)[0], 404)
    confere("início", req("GET", "/.idp/auth?redirect_uri=" + U.quote(CB, safe=""))[0], 404)
    confere("mcp sem token", req("POST", "/mcp", rpc("tools/list"), JSON)[0], 401)


def aberta():
    for p in ("/", "/api/sessions", "/api/auth/api-keys", "/healthz", "/mcp/../api/sessions", "/config/login-aberto"):
        confere("caminho " + p, req("GET", p)[0], 404)
    s, _, d = registra(CB)
    confere("registro", s, 201)
    cliente = json.loads(d)["client_id"]
    outro = json.loads(registra("https://exemplo.invalid/cb")[2])["client_id"]
    verif = secrets.token_urlsafe(48)
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verif.encode()).digest()).rstrip(b"=").decode()

    def inicio(cid, cb):
        return "/.idp/auth?" + U.urlencode({
            "response_type": "code", "client_id": cid, "redirect_uri": cb, "state": secrets.token_hex(8),
            "code_challenge": desafio, "code_challenge_method": "S256", "resource": f"https://{HOST}/mcp"})

    fora = inicio(outro, "https://exemplo.invalid/cb")
    confere("retorno para outro site", req("GET", fora)[0], 404)
    confere("retorno duplicado", req("GET", fora + "&redirect_uri=" + U.quote(CB, safe=""))[0], 400)
    tela = req("GET", inicio(cliente, CB), navegador=True)[1]["location"]
    login = req("GET", tela, navegador=True)[1]["location"]
    rd = U.parse_qs(U.urlparse(login).query)["rd"][0]
    entra = lambda s, cab=TELA: req("POST", "/.auth/login", U.urlencode({"password": s, "rd": rd}), cab, True)[0]
    confere("senha sem origem", entra(senha, FORM), 404)
    for o in ("https://outro." + HOST, "https://exemplo.invalid", "http://" + HOST, "null"):
        confere("senha vinda de " + o, entra(senha, {**FORM, "Origin": o}), 404)
    confere("senha errada", entra("errada"), 400)
    confere("senha certa", entra(senha), 302)
    confere("confirmação", req("GET", tela, navegador=True)[0], 200)
    confere("confirmação sem origem", req("POST", tela, "", FORM, True)[0], 404)
    confere("confirmação vinda de subdomínio vizinho", req("POST", tela, "", {**FORM, "Origin": "https://outro." + HOST}, True)[0], 404)
    volta = req("POST", tela, "", TELA, True)[1].get("location", "")
    confere("volta ao Claude", volta.startswith(CB + "?"), True)

    def token(**k):
        s, _, d = req("POST", "/.idp/token", U.urlencode({"client_id": cliente, **k}), FORM)
        return s, json.loads(d)

    codigo = U.parse_qs(U.urlparse(volta).query)["code"][0]
    s, t = token(grant_type="authorization_code", code=codigo, redirect_uri=CB, code_verifier=verif)
    confere("token", s, 200)
    s, t = token(grant_type="refresh_token", refresh_token=t["refresh_token"])
    confere("renovação", s, 200)
    json.dump({"cliente": cliente, **t}, open(arq_token, "w"))

    leitura()
    confere("consulta", mcp("tools/call", {"name": "SessionFindAll", "arguments": {}}).get("isError", False), False)


def mcp(metodo, params={}):
    acesso = json.load(open(arq_token))["access_token"]
    d = req("POST", "/mcp", rpc(metodo, params), {**JSON, "Authorization": "Bearer " + acesso})[2]
    return json.loads(re.search(r"^data: (.*)$", d, re.M).group(1))["result"]


def envia():  # a sessão de teste não tem WhatsApp: com a escrita ligada, o erro vem do envio
    sessao = re.search(r'"id": *"([^"]+)"', mcp("tools/call", {"name": "SessionFindAll", "arguments": {}})["content"][0]["text"]).group(1)
    r = mcp("tools/call", {"name": "MessageSendText", "arguments": {"sessionId": sessao, "chatId": "0@c.us", "text": "teste"}})
    return r.get("isError"), r["content"][0]["text"]


def leitura():
    ferramentas = mcp("tools/list")["tools"]
    confere("há ferramentas", len(ferramentas) > 0, True)
    confere("todas só de leitura", all(f["annotations"].get("readOnlyHint") for f in ferramentas), True)
    erro, texto = envia()
    confere("envio não existe", (erro, "not found" in texto), (True, True))
    acesso = {"Authorization": "Bearer " + json.load(open(arq_token))["access_token"]}
    for p in ("/api/sessions/x%2f..%2f..%2f..%2fmcp", "/api/sessions/x/../../../mcp", "/api//sessions", "/mcp/.", "/api/sessions"):
        confere("com token, caminho " + p, req("DELETE", p, None, acesso)[0], 404)


def escrita():
    nomes = {f["name"] for f in mcp("tools/list")["tools"] if not f["annotations"].get("readOnlyHint")}
    confere("há ferramentas de escrita", {"MessageSendText", "MessageReply", "GroupCreate"} <= nomes, True)
    erro, texto = envia()
    print("      resposta do envio:", texto[:150])
    confere("envio chega ao OpenWA", (erro, "not found" in texto), (True, False))


def revogado():
    t = json.load(open(arq_token))
    cab = {**JSON, "Authorization": "Bearer " + t["access_token"]}
    confere("token antigo", req("POST", "/mcp", rpc("tools/list"), cab)[0], 401)
    corpo = U.urlencode({"client_id": t["cliente"], "grant_type": "refresh_token", "refresh_token": t["refresh_token"]})
    confere("renovação antiga recusada", req("POST", "/.idp/token", corpo, FORM)[0] in (400, 401), True)


{"estranho": estranho, "fechada": fechada, "aberta": aberta, "leitura": leitura, "escrita": escrita, "revogado": revogado}[fase]()
sys.exit(1 if falhas else 0)
