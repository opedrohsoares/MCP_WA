"""Cache das transcrições em SQLite: cada mídia é transcrita uma vez só."""

from __future__ import annotations

import sqlite3
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Registro:
    sessao: str
    msg_id: str
    chat_id: str
    texto: str | None
    falha: str | None


def _normalizar(texto: str) -> str:
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sem_acento.casefold().split())


class Cache:
    def __init__(self, path: str):
        self._db = sqlite3.connect(path)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS transcricoes (
                 sessao TEXT NOT NULL,
                 msg_id TEXT NOT NULL,
                 chat_id TEXT NOT NULL,
                 texto TEXT,
                 falha TEXT,
                 busca TEXT,
                 criado_em INTEGER NOT NULL DEFAULT (strftime('%s','now')),
                 PRIMARY KEY (sessao, msg_id)
               )"""
        )
        # Mensagens apagadas para todos: nada mais é guardado para elas (sessao '' = qualquer sessão).
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS apagadas (
                 sessao TEXT NOT NULL,
                 msg_id TEXT NOT NULL,
                 PRIMARY KEY (sessao, msg_id)
               )"""
        )
        self._db.commit()

    def obter(self, sessao: str, msg_id: str) -> Registro | None:
        linha = self._db.execute(
            "SELECT sessao, msg_id, chat_id, texto, falha FROM transcricoes WHERE sessao = ? AND msg_id = ?",
            (sessao, msg_id),
        ).fetchone()
        return Registro(*linha) if linha else None

    def gravar(self, sessao: str, msg_id: str, chat_id: str, *, texto: str | None = None, falha: str | None = None) -> None:
        apagada = self._db.execute(
            "SELECT 1 FROM apagadas WHERE msg_id = ? AND sessao IN (?, '')", (msg_id, sessao)
        ).fetchone()
        if apagada:
            # A transcrição terminou depois da exclusão: não volta para o cache.
            return
        busca = _normalizar(texto) if texto is not None else None
        self._db.execute(
            "INSERT OR REPLACE INTO transcricoes (sessao, msg_id, chat_id, texto, falha, busca) VALUES (?, ?, ?, ?, ?, ?)",
            (sessao, msg_id, chat_id, texto, falha, busca),
        )
        self._db.commit()

    def apagar(self, sessao: str | None, msg_id: str) -> None:
        """Tira a mensagem do cache e impede que volte. Sem sessão, vale para todas."""
        if sessao:
            self._db.execute("DELETE FROM transcricoes WHERE sessao = ? AND msg_id = ?", (sessao, msg_id))
        else:
            self._db.execute("DELETE FROM transcricoes WHERE msg_id = ?", (msg_id,))
        self._db.execute("INSERT OR IGNORE INTO apagadas (sessao, msg_id) VALUES (?, ?)", (sessao or "", msg_id))
        self._db.commit()

    def buscar(self, sessao: str | None, termo: str, chat_id: str | None = None, limite: int = 20) -> list[Registro]:
        termo = _normalizar(termo or "")
        if not termo:
            return []
        literal = termo.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        sql = (
            "SELECT sessao, msg_id, chat_id, texto, falha FROM transcricoes "
            "WHERE texto IS NOT NULL AND busca LIKE ? ESCAPE '\\'"
        )
        args: list = [f"%{literal}%"]
        if sessao is not None:
            sql += " AND sessao = ?"
            args.append(sessao)
        if chat_id:
            sql += " AND chat_id = ?"
            args.append(chat_id)
        sql += " ORDER BY criado_em DESC, rowid DESC LIMIT ?"
        args.append(max(0, int(limite)))
        return [Registro(*linha) for linha in self._db.execute(sql, args).fetchall()]

    def fechar(self) -> None:
        self._db.close()
