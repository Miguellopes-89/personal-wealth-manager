"""Alvo da liquidez em meses de despesa (configuração, sem tabela própria). Lógica sem web.

A necessidade de liquidez depende do que se gasta, não do tamanho do património: um alvo em % muda sempre que o resto
sobe ou desce. O dono escreve quantos meses de despesa quer ter à mão; a app mostra o valor em euros, quanto falta ou
sobra e a que % do património corresponde hoje. Não sugere um número nem altera os alvos em %.

Liquidez = a classe "Liquidez" do IPS (contas, numerário, fundo de liberdade e a parte líquida das corretoras).
Despesa = a mesma da cobertura do fundo de liberdade: a média real do extrato com 6 meses completos, senão a manual.
O alvo guarda-se em centésimas de mês (12,5 meses = 1250).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from fractions import Fraction

from app import calc, categorias, configuracao, extrato_resumo, ips

ALVO_MESES = "liquidez_alvo_centesimas_mes"
MAXIMO = 12000  # 120 meses


def despesa_usada(conn: sqlite3.Connection) -> tuple[int | None, int | None, extrato_resumo.ReferenciaReal | None]:
    """(a que conta, a manual, a real)."""
    manual = configuracao.obter_despesa_mensal(conn)
    real = extrato_resumo.despesa_referencia(conn)
    return (real.media_cent if real is not None and real.automatica else manual), manual, real


def obter_alvo(conn: sqlite3.Connection) -> int | None:
    r = conn.execute("SELECT valor FROM configuracao WHERE chave = ?", (ALVO_MESES,)).fetchone()
    return r["valor"] if r else None


def validar_alvo(texto: str) -> int | None:
    """'12' -> 1200; '12,5' -> 1250; em branco -> None (apaga). Levanta ValueError."""
    if not (texto or "").strip():
        return None
    try:
        valor = calc.euros_para_cent(texto)  # mesma leitura da vírgula; centésimas
    except ValueError:
        raise ValueError("Número de meses inválido (ex.: 12 ou 12,5)") from None
    if not 0 < valor <= MAXIMO:
        raise ValueError(f"Tem de ser mais de 0 e no máximo {MAXIMO // 100} meses")
    return valor


def definir_alvo(conn: sqlite3.Connection, valor: int | None) -> None:
    with conn:
        if valor is None:
            conn.execute("DELETE FROM configuracao WHERE chave = ?", (ALVO_MESES,))
        else:
            conn.execute("INSERT INTO configuracao (chave, valor) VALUES (?, ?) "
                         "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor", (ALVO_MESES, valor))


@dataclass(frozen=True)
class Liquidez:
    total_cent: int  # classe Liquidez
    fundo_cent: int  # só as plataformas do fundo de liberdade
    patrimonio_cent: int  # património financeiro
    despesa_cent: int | None
    despesa_real: bool  # a despesa é a média do extrato
    alvo_meses: int | None  # centésimas de mês

    def _meses(self, cent: int) -> float | None:
        return cent / self.despesa_cent if self.despesa_cent else None  # só para mostrar

    @property
    def meses(self) -> float | None:
        return self._meses(self.total_cent)

    @property
    def fundo_meses(self) -> float | None:
        return self._meses(self.fundo_cent)

    @property
    def alvo_cent(self) -> int | None:
        if self.alvo_meses is None or not self.despesa_cent:
            return None
        return extrato_resumo.arredondar(Fraction(self.alvo_meses * self.despesa_cent, 100))

    @property
    def diferenca_cent(self) -> int | None:
        """Liquidez − alvo (negativo = falta)."""
        return None if self.alvo_cent is None else self.total_cent - self.alvo_cent

    @property
    def alvo_pct(self) -> float | None:
        """O alvo em % do património financeiro de hoje (só para mostrar)."""
        return self.alvo_cent * 100 / self.patrimonio_cent if self.alvo_cent is not None and self.patrimonio_cent else None


def resumo(conn: sqlite3.Connection, alocacao: ips.Alocacao) -> Liquidez:
    usada, _, real = despesa_usada(conn)
    fundo = sum(s for _, categoria, s in ips.saldos_atuais(conn) if categoria == categorias.CATEGORIA_FUNDO)
    total = next((l.valor_cent for l in alocacao.linhas if l.classe == "liquidez"), 0)
    return Liquidez(total, fundo, alocacao.total_cent, usada, real is not None and real.automatica, obter_alvo(conn))
