import asyncio
import subprocess

import pytest

from transcritor.audio import LongaDemais, SemAudio, preparar


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *args], check=True)


def duracao(arquivo):
    saida = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(arquivo)],
                           check=True, capture_output=True, text=True).stdout
    return float(saida.strip())


def tom(caminho, segundos):
    ffmpeg("-f", "lavfi", "-i", f"sine=frequency=440:duration={segundos}", str(caminho))
    return caminho


async def test_wav_curto_vira_um_trecho_ogg(tmp_path):
    origem = tom(tmp_path / "a.wav", 3)
    destino = tmp_path / "out"
    destino.mkdir()
    trechos = await preparar(origem, destino, 60)
    assert len(trechos) == 1
    assert trechos[0].suffix == ".ogg" and trechos[0].parent == destino
    info = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_name,channels,sample_rate",
                           "-of", "csv=p=0", str(trechos[0])], check=True, capture_output=True, text=True).stdout.strip()
    assert info.startswith("opus,") and ",1" in info
    assert 2.5 < duracao(trechos[0]) < 3.5


async def test_25_minutos_viram_3_trechos_em_ordem(tmp_path):
    origem = tom(tmp_path / "longo.ogg", 25 * 60)
    destino = tmp_path / "out"
    destino.mkdir()
    trechos = await preparar(origem, destino, 60)
    assert len(trechos) == 3
    assert trechos == sorted(trechos)
    assert [round(duracao(t) / 60) for t in trechos] == [10, 10, 5]
    assert all(t.stat().st_size < 25 * 1024 * 1024 for t in trechos)


async def test_video_com_audio_vira_um_trecho(tmp_path):
    origem = tmp_path / "v.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=10", "-f", "lavfi", "-i", "sine=frequency=300:duration=2",
           "-shortest", "-pix_fmt", "yuv420p", str(origem))
    destino = tmp_path / "out"
    destino.mkdir()
    assert len(await preparar(origem, destino, 60)) == 1


async def test_video_sem_trilha_de_audio(tmp_path):
    origem = tmp_path / "mudo.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc=duration=2:size=160x120:rate=10", "-pix_fmt", "yuv420p", str(origem))
    destino = tmp_path / "out"
    destino.mkdir()
    with pytest.raises(SemAudio):
        await preparar(origem, destino, 60)
    assert list(destino.iterdir()) == []


async def test_arquivo_de_zero_bytes(tmp_path):
    origem = tmp_path / "vazio.ogg"
    origem.write_bytes(b"")
    with pytest.raises(SemAudio):
        await preparar(origem, tmp_path, 60)


async def test_texto_com_extensao_ogg(tmp_path):
    origem = tmp_path / "falso.ogg"
    origem.write_text("isto não é áudio\n" * 50)
    with pytest.raises(SemAudio):
        await preparar(origem, tmp_path, 60)


async def test_arquivo_inexistente(tmp_path):
    with pytest.raises(SemAudio):
        await preparar(tmp_path / "nao-existe.ogg", tmp_path, 60)


async def test_longa_demais_e_decidida_antes_de_converter(tmp_path):
    origem = tom(tmp_path / "dois.wav", 120)
    destino = tmp_path / "out"
    destino.mkdir()
    with pytest.raises(LongaDemais):
        await preparar(origem, destino, 1)
    assert list(destino.iterdir()) == []


async def test_nome_que_parece_opcao_nao_vira_opcao(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tom(tmp_path / "-y.wav", 1)
    destino = tmp_path / "out"
    destino.mkdir()
    from pathlib import Path
    assert len(await preparar(Path("-y.wav"), destino, 60)) == 1


async def test_falha_do_ffmpeg_com_trilha_de_audio_nao_e_sem_audio(tmp_path, monkeypatch):
    # Disco cheio ou falta de memória na conversão não podem virar "[sem trilha de áudio]" para sempre.
    from transcritor import audio

    origem = tmp_path / "a.ogg"
    origem.write_bytes(b"x" * 10)

    async def rodar(programa, *args, limite):
        return (0, "codec_name=opus\nduration=2.0\n") if programa == "ffprobe" else (1, "")

    monkeypatch.setattr(audio, "_rodar", rodar)
    with pytest.raises(audio.FalhaNaConversao):
        await preparar(origem, tmp_path, 60)


async def test_lista_de_reproducao_nao_e_aberta(tmp_path):
    # Uma playlist faria o ffmpeg abrir outros arquivos ou endereços: só contêineres de mídia são aceitos.
    alvo = tom(tmp_path / "a.wav", 2)
    lista = tmp_path / "midia"
    lista.write_text(f"#EXTM3U\n#EXT-X-TARGETDURATION:3\n#EXTINF:2,\n{alvo}\n#EXT-X-ENDLIST\n")
    destino = tmp_path / "out"
    destino.mkdir()
    with pytest.raises(SemAudio):
        await preparar(lista, destino, 60)
    assert list(destino.iterdir()) == []


@pytest.mark.parametrize("nome,args", [
    ("a.mp3", ["-c:a", "libmp3lame"]),
    ("a.m4a", ["-c:a", "aac"]),
    ("a.aac", ["-c:a", "aac"]),
    ("a.webm", ["-c:a", "libopus"]),
    ("a.flac", []),
    ("a.3gp", ["-c:a", "aac"]),
])
async def test_conteineres_usuais_sao_aceitos(tmp_path, nome, args):
    origem = tmp_path / nome
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=2", *args, str(origem))
    sem_extensao = tmp_path / "midia"
    origem.rename(sem_extensao)
    destino = tmp_path / "out"
    destino.mkdir()
    assert len(await preparar(sem_extensao, destino, 60)) == 1


async def test_ffmpeg_nao_recebe_as_chaves_do_ambiente(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-teste")
    monkeypatch.setenv("OPENWA_API_KEY", "owa-x")
    ambientes = []
    real = asyncio.create_subprocess_exec

    async def espiao(*a, **k):
        ambientes.append(k.get("env"))
        return await real(*a, **k)

    monkeypatch.setattr(asyncio, "create_subprocess_exec", espiao)
    destino = tmp_path / "out"
    destino.mkdir()
    await preparar(tom(tmp_path / "a.wav", 1), destino, 60)
    assert len(ambientes) == 2
    for env in ambientes:
        assert env is not None and "OPENROUTER_API_KEY" not in env and "OPENWA_API_KEY" not in env
