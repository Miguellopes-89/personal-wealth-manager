"""Visão fiscal (esquema v9): imposto latente sobre o ganho ainda não realizado de cada plataforma. Lógica sem web.

Para cada plataforma escreve-se, à mão, o custo de aquisição numa data (o que a corretora mostra como custo das
posições, ou a soma das entregas num PPR) e a taxa de imposto que se aplicaria a esse ganho. A partir daí:
- custo atual = custo escrito + aportes registados em leituras posteriores à data do custo (cada aporte é uma compra
  ao preço do dia, por isso entra no custo pelo valor);
- ganho latente = saldo do último registo - custo atual;
- imposto latente = ganho latente × taxa (só se o ganho for positivo; uma perda não dá imposto nem reembolso aqui);
- diferença face à taxa geral (28 %): o que uma taxa mais baixa (ex.: um PPR nas condições da lei) poupa, a comparar
  com os custos do produto.

Limites (o ecrã diz-os): uma venda dentro da corretora realiza o ganho e muda o custo (o imposto paga-se no IRS do
ano seguinte); um levantamento tira custo na proporção do que se vendeu, não pelo valor. Nos dois casos o custo tem
de voltar a ser escrito; um aporte negativo depois da data do custo marca a linha como "a atualizar".
As taxas são as que o dono escreve: a app não decide o regime fiscal (englobamento, prazos de um PPR...).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from app import calc, categorias, ips

TAXA_GERAL = 2800  # 28 %, em centésimas de ponto: taxa especial do IRS sobre mais-valias e juros (art. 72.º CIRS)


@dataclass(frozen=True)
class DadosFiscais:
    plataforma_id: int
    custo_cent: int
    data_custo: date
    taxa: int  # centésimas de ponto


def obter(conn: sqlite3.Connection, plataforma_id: int) -> DadosFiscais | None:
    r = conn.execute("SELECT * FROM fiscal_plataforma WHERE plataforma_id = ?", (plataforma_id,)).fetchone()
    return _de_linha(r) if r else None


def _de_linha(r: sqlite3.Row) -> DadosFiscais:
    return DadosFiscais(r["plataforma_id"], r["custo_cent"], date.fromisoformat(r["data_custo"]), r["taxa"])


def validar(form: dict[str, str], hoje: date) -> tuple[dict, dict[str, str]]:
    """Textos do formulário (custo, data_custo, taxa) -> (dados, erros)."""
    dados: dict = {}
    erros: dict[str, str] = {}
    try:
        dados["custo_cent"] = calc.euros_para_cent(form.get("custo", ""))
        if dados["custo_cent"] < 0:
            erros["custo"] = "O custo não pode ser negativo"
    except ValueError:
        erros["custo"] = "Valor inválido (ex.: 1234,56)"
    try:
        dados["data_custo"] = date.fromisoformat((form.get("data_custo") or "").strip())
        if dados["data_custo"] > hoje:
            erros["data_custo"] = "A data não pode ser futura"
    except ValueError:
        erros["data_custo"] = "Data inválida"
    try:
        dados["taxa"] = ips.pct_para_peso(form.get("taxa", ""))
    except ValueError:
        erros["taxa"] = "Taxa inválida (0 a 100)"
    return dados, erros


def definir(conn: sqlite3.Connection, plataforma_id: int, custo_cent: int, data_custo: date, taxa: int) -> None:
    with conn:
        conn.execute(
            """INSERT INTO fiscal_plataforma (plataforma_id, custo_cent, data_custo, taxa) VALUES (?, ?, ?, ?)
               ON CONFLICT (plataforma_id) DO UPDATE SET custo_cent = excluded.custo_cent,
                   data_custo = excluded.data_custo, taxa = excluded.taxa""",
            (plataforma_id, custo_cent, data_custo.isoformat(), taxa),
        )


def apagar(conn: sqlite3.Connection, plataforma_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM fiscal_plataforma WHERE plataforma_id = ?", (plataforma_id,))


def _aportes_depois(conn: sqlite3.Connection, plataforma_id: int, data_custo: date) -> list[int]:
    """Aportes das leituras posteriores à data do custo. Um registo sem data de leitura (anterior à v2) conta pelo
    mês: entra se for de um mês posterior ao da data do custo."""
    d = data_custo.isoformat()
    return [
        r["aporte_cent"] for r in conn.execute(
            """SELECT aporte_cent FROM registos_mensais WHERE plataforma_id = ?
                 AND ((data_leitura IS NOT NULL AND data_leitura > ?) OR (data_leitura IS NULL AND mes > ?))""",
            (plataforma_id, d, d[:7]),
        )
    ]


def _leitura_anterior(conn: sqlite3.Connection, plataforma_id: int, data_custo: date) -> date | None:
    """A última leitura antes de `data_custo`, se a data do custo não for ela própria a de uma leitura."""
    d = conn.execute("SELECT MAX(data_leitura) FROM registos_mensais WHERE plataforma_id = ? AND data_leitura <= ?",
                     (plataforma_id, data_custo.isoformat())).fetchone()[0]
    return date.fromisoformat(d) if d and d != data_custo.isoformat() else None


def _arredondar(valor_cent: int, taxa: int) -> int:
    """valor × taxa (centésimas de ponto), arredondado ao cêntimo (meio cêntimo para cima). valor >= 0."""
    return (valor_cent * taxa + ips.TOTAL // 2) // ips.TOTAL


@dataclass(frozen=True)
class LinhaFiscal:
    plataforma_id: int
    nome: str
    valor_cent: int  # saldo do último registo
    custo_escrito_cent: int
    data_custo: date
    taxa: int
    aportes_depois_cent: int
    a_atualizar: bool  # houve levantamentos depois da data do custo: o custo tem de ser escrito de novo
    # data do custo entre duas leituras: a leitura anterior (None = a data é a de uma leitura). Um depósito feito
    # entre as duas datas já está no custo escrito e volta a entrar pelo aporte do check-in seguinte
    leitura_anterior: date | None = None

    @property
    def custo_cent(self) -> int:
        return max(0, self.custo_escrito_cent + self.aportes_depois_cent)

    @property
    def ganho_cent(self) -> int:
        return self.valor_cent - self.custo_cent

    @property
    def imposto_cent(self) -> int:
        return _arredondar(self.ganho_cent, self.taxa) if self.ganho_cent > 0 else 0

    @property
    def diferenca_taxa_geral_cent(self) -> int:
        """Quanto menos imposto do que à taxa geral (positivo) ou quanto mais (negativo), sobre o ganho latente."""
        if self.ganho_cent <= 0:
            return 0
        return _arredondar(self.ganho_cent, TAXA_GERAL) - self.imposto_cent


@dataclass(frozen=True)
class ResumoFiscal:
    linhas: tuple[LinhaFiscal, ...]
    sem_dados: tuple[tuple[int, str], ...]  # (id, nome) das plataformas com ganho e sem custo escrito

    @property
    def imposto_cent(self) -> int:
        return sum(l.imposto_cent for l in self.linhas)

    @property
    def ganho_cent(self) -> int:
        return sum(l.ganho_cent for l in self.linhas)

    @property
    def diferenca_taxa_geral_cent(self) -> int:
        return sum(l.diferenca_taxa_geral_cent for l in self.linhas)


def resumo(conn: sqlite3.Connection) -> ResumoFiscal:
    """Uma linha por plataforma ativa com dados fiscais; à parte, as que calculam ganho e ainda não os têm.
    Créditos e casa ficam de fora (a casa de morada própria tem regras próprias, fora deste cálculo)."""
    dados = {r["plataforma_id"]: _de_linha(r) for r in conn.execute("SELECT * FROM fiscal_plataforma")}
    linhas: list[LinhaFiscal] = []
    sem: list[tuple[int, str]] = []
    for p in conn.execute(
        """SELECT p.id, p.nome, p.categoria, p.calcula_ganho,
                  (SELECT saldo_cent FROM registos_mensais r WHERE r.plataforma_id = p.id
                   ORDER BY mes DESC LIMIT 1) AS saldo_cent
           FROM plataformas p WHERE p.ativa = 1 ORDER BY p.ordem, p.id"""
    ):
        if p["categoria"] in categorias.FORA_DO_FINANCEIRO:
            continue
        d = dados.get(p["id"])
        if d is None:
            if p["calcula_ganho"]:
                sem.append((p["id"], p["nome"]))
            continue
        aportes = _aportes_depois(conn, p["id"], d.data_custo)
        linhas.append(LinhaFiscal(
            p["id"], p["nome"], p["saldo_cent"] or 0, d.custo_cent, d.data_custo, d.taxa,
            sum(aportes), any(a < 0 for a in aportes), _leitura_anterior(conn, p["id"], d.data_custo),
        ))
    return ResumoFiscal(tuple(linhas), tuple(sem))
