"""Valores de configuração editáveis na aplicação (tabela `configuracao`).

A despesa mensal de referência (cobertura do fundo de liberdade; com 6 meses completos de extrato o painel usa
a média real, mas o valor manual fica gravado) e a plataforma que é a Conta Principal (saldo do extrato vs check-in).
Fica na base de dados (e não no código) porque é um dado pessoal: o repositório público não o tem,
e entra nas cópias de segurança como o resto.
"""
from __future__ import annotations

import sqlite3

from app import calc

DESPESA_MENSAL = "despesa_mensal_cent"


def obter_despesa_mensal(conn: sqlite3.Connection) -> int | None:
    """Despesa mensal de referência em cêntimos; None se ainda não foi definida."""
    linha = conn.execute("SELECT valor FROM configuracao WHERE chave = ?", (DESPESA_MENSAL,)).fetchone()
    return linha["valor"] if linha else None


def validar_despesa_mensal(texto: str) -> int | None:
    """Texto do formulário -> cêntimos. Em branco = apagar a referência (None). Levanta ValueError."""
    if not (texto or "").strip():
        return None
    cent = calc.euros_para_cent(texto)
    if cent <= 0:
        raise ValueError("A despesa mensal tem de ser maior que zero")
    return cent


def definir_despesa_mensal(conn: sqlite3.Connection, cent: int | None) -> None:
    """Grava (ou apaga, com None) a despesa mensal de referência."""
    if cent is not None and cent <= 0:
        raise ValueError("A despesa mensal tem de ser maior que zero")
    with conn:
        if cent is None:
            conn.execute("DELETE FROM configuracao WHERE chave = ?", (DESPESA_MENSAL,))
        else:
            conn.execute(
                "INSERT INTO configuracao (chave, valor) VALUES (?, ?) "
                "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
                (DESPESA_MENSAL, cent),
            )


# Extrato (fase 5): a plataforma do check-in que é a Conta Principal, para comparar o saldo lido no check-in com o
# saldo corrido do extrato. Guarda-se o id; se a plataforma for apagada, conta como não escolhida.
CONTA_EXTRATO = "extrato_conta_id"


def obter_conta_extrato(conn: sqlite3.Connection) -> int | None:
    """Id da plataforma que é a Conta Principal; None se não foi escolhida ou já não existe."""
    linha = conn.execute(
        "SELECT c.valor FROM configuracao c JOIN plataformas p ON p.id = c.valor WHERE c.chave = ?",
        (CONTA_EXTRATO,),
    ).fetchone()
    return linha["valor"] if linha else None


def definir_conta_extrato(conn: sqlite3.Connection, plataforma_id: int | None) -> None:
    """Grava (ou apaga, com None) a plataforma da Conta Principal. Levanta ValueError se não existir ou for um crédito."""
    if plataforma_id is not None:
        p = conn.execute("SELECT categoria FROM plataformas WHERE id = ?", (plataforma_id,)).fetchone()
        if p is None:
            raise ValueError("Plataforma inexistente")
        if p["categoria"] == "credito":
            raise ValueError("A Conta Principal não pode ser um crédito")
    with conn:
        if plataforma_id is None:
            conn.execute("DELETE FROM configuracao WHERE chave = ?", (CONTA_EXTRATO,))
        else:
            conn.execute(
                "INSERT INTO configuracao (chave, valor) VALUES (?, ?) "
                "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
                (CONTA_EXTRATO, plataforma_id),
            )
