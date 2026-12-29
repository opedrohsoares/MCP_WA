import pytest

from transcritor.cache import Cache, Registro


@pytest.fixture
def cache(tmp_path):
    c = Cache(str(tmp_path / "c.sqlite"))
    yield c
    c.fechar()


def test_grava_e_obtem_texto(cache):
    cache.gravar("s", "m1", "chat", texto="olá mundo")
    assert cache.obter("s", "m1") == Registro("s", "m1", "chat", "olá mundo", None)
    assert cache.obter("s", "outro") is None
    assert cache.obter("outra", "m1") is None


def test_grava_falha(cache):
    cache.gravar("s", "m1", "chat", falha="[sem trilha de áudio]")
    assert cache.obter("s", "m1") == Registro("s", "m1", "chat", None, "[sem trilha de áudio]")


def test_regravar_substitui(cache):
    cache.gravar("s", "m1", "chat", falha="x")
    cache.gravar("s", "m1", "chat", texto="agora foi")
    assert cache.obter("s", "m1") == Registro("s", "m1", "chat", "agora foi", None)


def test_apagar_remove(cache):
    cache.gravar("s", "m1", "chat", texto="a")
    cache.apagar("s", "m1")
    cache.apagar("s", "nao-existe")
    assert cache.obter("s", "m1") is None


def test_busca_sem_maiusculas_nem_acentos(cache):
    cache.gravar("s", "m1", "c1", texto="A Reunião ficou para terça")
    assert [r.msg_id for r in cache.buscar("s", "reuniao")] == ["m1"]
    assert [r.msg_id for r in cache.buscar("s", "REUNIÃO FICOU")] == ["m1"]
    assert cache.buscar("s", "quarta") == []


def test_busca_respeita_sessao_conversa_e_limite(cache):
    for i in range(5):
        cache.gravar("s", f"m{i}", "c1" if i < 3 else "c2", texto=f"pagamento {i}")
    cache.gravar("outra", "x", "c1", texto="pagamento")
    assert len(cache.buscar("s", "pagamento")) == 5
    assert {r.msg_id for r in cache.buscar("s", "pagamento", chat_id="c2")} == {"m3", "m4"}
    assert len(cache.buscar("s", "pagamento", limite=2)) == 2
    assert [r.msg_id for r in cache.buscar("outra", "pagamento")] == ["x"]


def test_busca_nao_devolve_falhas(cache):
    cache.gravar("s", "m1", "c", falha="[mídia indisponível]")
    assert cache.buscar("s", "midia") == []


def test_porcento_e_sublinhado_sao_literais(cache):
    cache.gravar("s", "m1", "c", texto="desconto de 10% hoje")
    cache.gravar("s", "m2", "c", texto="arquivo nome_final pronto")
    cache.gravar("s", "m3", "c", texto="nada aqui")
    assert [r.msg_id for r in cache.buscar("s", "%")] == ["m1"]
    assert [r.msg_id for r in cache.buscar("s", "_")] == ["m2"]
    assert cache.buscar("s", "10_") == []


def test_termo_vazio_nao_acha_nada(cache):
    cache.gravar("s", "m1", "c", texto="algo")
    assert cache.buscar("s", "") == []
    assert cache.buscar("s", "   ") == []


def test_reabre_com_os_dados(tmp_path):
    caminho = str(tmp_path / "c.sqlite")
    c = Cache(caminho)
    c.gravar("s", "m1", "chat", texto="persistiu")
    c.fechar()
    c = Cache(caminho)
    assert c.obter("s", "m1").texto == "persistiu"
    c.fechar()


def test_busca_sem_sessao_olha_todas(cache):
    cache.gravar("s1", "m1", "c", texto="contrato assinado")
    cache.gravar("s2", "m2", "c", texto="contrato pendente")
    assert {(r.sessao, r.msg_id) for r in cache.buscar(None, "contrato")} == {("s1", "m1"), ("s2", "m2")}


def test_mensagem_apagada_nao_volta_a_ser_gravada(cache):
    # Uma transcrição que termina depois do aviso de exclusão não pode ressuscitar o texto.
    cache.gravar("s", "m1", "chat", texto="segredo")
    cache.apagar("s", "m1")
    cache.gravar("s", "m1", "chat", texto="segredo")
    cache.gravar("s", "m1", "chat", falha="[x]")
    assert cache.obter("s", "m1") is None
    assert cache.buscar("s", "segredo") == []


def test_apagar_sem_sessao_vale_para_todas(cache):
    cache.gravar("s1", "m1", "chat", texto="segredo")
    cache.gravar("s2", "m1", "chat", texto="segredo")
    cache.gravar("s1", "m2", "chat", texto="fica")
    cache.apagar(None, "m1")
    assert cache.obter("s1", "m1") is None and cache.obter("s2", "m1") is None
    cache.gravar("s2", "m1", "chat", texto="segredo")
    assert cache.obter("s2", "m1") is None
    assert cache.obter("s1", "m2") is not None


def test_apagadas_sobrevivem_a_reabertura(tmp_path):
    caminho = str(tmp_path / "c.sqlite")
    c = Cache(caminho)
    c.apagar("s", "m1")
    c.fechar()
    c = Cache(caminho)
    c.gravar("s", "m1", "chat", texto="segredo")
    assert c.obter("s", "m1") is None
    c.fechar()
