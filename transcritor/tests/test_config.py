import pytest

from transcritor.config import carregar

BASE = {"OPENROUTER_API_KEY": "sk-or-x", "OPENWA_API_KEY": "owa-x"}


def test_padroes_do_desenho():
    cfg = carregar(BASE)
    assert cfg.modo == "leitura"
    assert cfg.openrouter_key == "sk-or-x"
    assert cfg.openwa_key == "owa-x"
    assert cfg.modelo == "openai/whisper-large-v3"
    assert cfg.provedor == "deepinfra,together"
    assert cfg.idioma == "pt"
    assert cfg.max_minutos == 60
    assert cfg.tempo_resposta_s == 40
    assert cfg.openwa_url == "http://openwa:2785"
    assert cfg.cache_path == "/data/cache.sqlite"
    assert cfg.tmp_dir == "/tmp"


@pytest.mark.parametrize("valor,esperado", [("CHEGADA ", "chegada"), ("xyz", "leitura"), ("", "leitura"), ("desligado", "desligado"), (" Leitura", "leitura")])
def test_modo(valor, esperado):
    assert carregar({**BASE, "TRANSCRICAO_MODO": valor}).modo == esperado


def test_falta_chave_da_openrouter():
    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        carregar({"OPENWA_API_KEY": "x"})
    with pytest.raises(ValueError, match="OPENROUTER_API_KEY"):
        carregar({"OPENWA_API_KEY": "x", "OPENROUTER_API_KEY": "  "})


def test_falta_chave_do_openwa():
    with pytest.raises(ValueError, match="OPENWA_API_KEY"):
        carregar({"OPENROUTER_API_KEY": "x"})
    with pytest.raises(ValueError, match="OPENWA_API_KEY"):
        carregar({"OPENROUTER_API_KEY": "x", "TRANSCRICAO_MODO": "chegada"})


def test_desligado_nao_exige_chaves():
    cfg = carregar({"TRANSCRICAO_MODO": "desligado"})
    assert cfg.modo == "desligado"
    assert cfg.openrouter_key == ""


def test_idioma_vazio_vira_none():
    assert carregar({**BASE, "TRANSCRICAO_IDIOMA": ""}).idioma is None
    assert carregar({**BASE, "TRANSCRICAO_IDIOMA": " "}).idioma is None


def test_valores_proprios():
    cfg = carregar({**BASE, "TRANSCRICAO_MODELO": "m", "TRANSCRICAO_PROVEDOR": "p", "TRANSCRICAO_IDIOMA": "en",
                    "TRANSCRICAO_MAX_MINUTOS": "5", "TRANSCRICAO_TEMPO_RESPOSTA_S": "1.5",
                    "OPENWA_URL": "http://x:1/", "CACHE_PATH": "/c", "TMP_DIR": "/t"})
    assert (cfg.modelo, cfg.provedor, cfg.idioma, cfg.max_minutos, cfg.tempo_resposta_s) == ("m", "p", "en", 5, 1.5)
    assert (cfg.openwa_url, cfg.cache_path, cfg.tmp_dir) == ("http://x:1", "/c", "/t")


@pytest.mark.parametrize("nome,valor", [("TRANSCRICAO_MAX_MINUTOS", "abc"), ("TRANSCRICAO_MAX_MINUTOS", "0"), ("TRANSCRICAO_TEMPO_RESPOSTA_S", "-1"), ("TRANSCRICAO_TEMPO_RESPOSTA_S", "nan")])
def test_numero_invalido_usa_o_padrao(nome, valor):
    cfg = carregar({**BASE, nome: valor})
    assert (cfg.max_minutos, cfg.tempo_resposta_s) == (60, 40)
