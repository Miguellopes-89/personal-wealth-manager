"""Visão fiscal (esquema v9): imposto latente sobre o ganho ainda não realizado de cada plataforma. Lógica sem web.

Para cada plataforma escreve-se, à mão, o custo de aquisição numa data (o que a corretora mostra como custo das
posições, ou a soma das entregas num PPR) e a taxa de imposto que se aplicaria a esse ganho. A partir daí:
- custo atual = custo escrito + aportes registados em leituras posteriores à data do custo (cada aporte é uma compra
  ao preço do dia, por isso entra no custo pelo valor);
- ganho latente = saldo do último registo - custo atual;
- imposto latente = ganho latente × taxa (só se o ganho for positivo; uma perda não dá imposto nem reembolso aqui);
- diferença face à taxa geral (28 %): o que uma taxa mais baixa (ex.: um PPR nas condições da lei) poupa, a comparar
  com os custos do produto.

Tempo de detenção (v12, art. 43.º, n.º 5 do CIRS): nos títulos cotados e nos fundos abertos, 10 % do ganho fica de fora
do imposto entre 2 e 5 anos, 20 % entre 5 e 8 e 30 % a partir de 8. Só se aplica às plataformas em que o dono escreve
desde quando detém o que já estava no custo (`detido_desde`). Como a app não conhece as unidades compradas, o ganho
divide-se por compras (`_lotes`): o custo escrito é a primeira, cada aporte é outra, e todas rendem o mesmo que a
plataforma em cada mês. As partes somam sempre o ganho latente. É uma estimativa: a venda real segue as compras mais
antigas de cada título (FIFO).

Limites (o ecrã diz-os): uma venda dentro da corretora realiza o ganho e muda o custo (o imposto paga-se no IRS do
ano seguinte); um levantamento tira custo na proporção do que se vendeu, não pelo valor. Nos dois casos o custo tem
de voltar a ser escrito; um aporte negativo depois da data do custo marca a linha como "a atualizar".
As taxas são as que o dono escreve: a app não decide o regime fiscal (englobamento, prazos de um PPR...).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction

from app import calc, categorias, checkin, ips
from app.extrato_resumo import arredondar

TAXA_GERAL = 2800  # 28 %, em centésimas de ponto: taxa especial do IRS sobre mais-valias e juros (art. 72.º CIRS)
# (anos de detenção, % do ganho que fica de fora, texto): art. 43.º, n.º 5 do CIRS
ESCALOES = ((0, 0, "até 2 anos"), (2, 10, "2 a 5 anos"), (5, 20, "5 a 8 anos"), (8, 30, "8 anos ou mais"))


@dataclass(frozen=True)
class DadosFiscais:
    plataforma_id: int
    custo_cent: int
    data_custo: date
    taxa: int  # centésimas de ponto
    detido_desde: date | None = None  # None = sem regime por tempo de detenção


def obter(conn: sqlite3.Connection, plataforma_id: int) -> DadosFiscais | None:
    r = conn.execute("SELECT * FROM fiscal_plataforma WHERE plataforma_id = ?", (plataforma_id,)).fetchone()
    return _de_linha(r) if r else None


def _de_linha(r: sqlite3.Row) -> DadosFiscais:
    return DadosFiscais(r["plataforma_id"], r["custo_cent"], date.fromisoformat(r["data_custo"]), r["taxa"],
                        checkin.ler_data(r["detido_desde"]))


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
    dados["detido_desde"] = None
    texto = (form.get("detido_desde") or "").strip()
    if texto:
        try:
            dados["detido_desde"] = date.fromisoformat(texto)
            if "data_custo" in dados and dados["detido_desde"] > dados["data_custo"]:
                erros["detido_desde"] = "Não pode ser depois da data do custo"
        except ValueError:
            erros["detido_desde"] = "Data inválida"
    return dados, erros


def definir(conn: sqlite3.Connection, plataforma_id: int, custo_cent: int, data_custo: date, taxa: int,
            detido_desde: date | None = None) -> None:
    with conn:
        conn.execute(
            """INSERT INTO fiscal_plataforma (plataforma_id, custo_cent, data_custo, taxa, detido_desde)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT (plataforma_id) DO UPDATE SET custo_cent = excluded.custo_cent,
                   data_custo = excluded.data_custo, taxa = excluded.taxa,
                   detido_desde = excluded.detido_desde""",
            (plataforma_id, custo_cent, data_custo.isoformat(), taxa,
             detido_desde.isoformat() if detido_desde else None),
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


def _aniversario(d: date, anos: int) -> date:
    try:
        return d.replace(year=d.year + anos)
    except ValueError:  # 29 de fevereiro
        return date(d.year + anos, 3, 1)


def _inicio_do_escalao(compra: date, escalao: int) -> date:
    """Primeiro dia no escalão. Os 2 anos têm de estar passados ("superior a 2"); 5 e 8 contam no próprio dia."""
    dia = _aniversario(compra, ESCALOES[escalao][0])
    return dia + timedelta(days=1) if escalao == 1 else dia


@dataclass(frozen=True)
class Lote:
    compra: date
    custo_cent: int
    valor: Fraction  # estimado, em cêntimos

    @property
    def ganho(self) -> Fraction:
        return self.valor - self.custo_cent


def _lotes(conn: sqlite3.Connection, d: DadosFiscais) -> tuple[Lote, ...] | None:
    """O custo escrito e cada aporte posterior, com o valor de hoje estimado (somam o último saldo). None se não der
    para estimar: sem registos, ou com levantamentos depois da data do custo (o custo tem de ser escrito de novo)."""
    regs = conn.execute("SELECT mes, saldo_cent, aporte_cent, data_leitura FROM registos_mensais "
                        "WHERE plataforma_id = ? ORDER BY mes", (d.plataforma_id,)).fetchall()
    iso = d.data_custo.isoformat()
    # a mesma regra de `_aportes_depois`
    depois = [r for r in regs if (r["data_leitura"] > iso if r["data_leitura"] else r["mes"] > iso[:7])]
    antes = [r for r in regs if r not in depois]
    if not regs:
        return None
    # valor na data do custo: a última leitura até lá; sem nenhuma, parte-se do próprio custo
    lotes = [Lote(d.detido_desde, d.custo_cent, Fraction(antes[-1]["saldo_cent"] if antes else d.custo_cent))]
    for r in depois:
        aporte = r["aporte_cent"]
        base = sum(l.valor for l in lotes) + aporte
        if aporte < 0 or base <= 0:
            return None
        if aporte:
            data = checkin.ler_data(r["data_leitura"]) or checkin.data_por_defeito(r["mes"], date.max)
            lotes.append(Lote(data, aporte, Fraction(aporte)))
        fator = r["saldo_cent"] / base
        lotes = [Lote(l.compra, l.custo_cent, l.valor * fator) for l in lotes]
    return tuple(lotes)


@dataclass(frozen=True)
class Detencao:
    """O ganho latente dividido por tempo de detenção."""

    ganhos: tuple[Fraction, ...]  # um por ESCALOES; somam o ganho latente
    taxa: int
    proxima: tuple[date, int, Fraction] | None  # (dia, escalão novo, ganho que muda): a próxima descida de taxa

    @property
    def tributavel(self) -> Fraction:
        return sum((g * (100 - e[1]) / 100 for g, e in zip(self.ganhos, ESCALOES)), Fraction(0))

    def taxa_efetiva(self, escalao: int) -> int:
        return _arredondar(self.taxa, (100 - ESCALOES[escalao][1]) * 100)

    @property
    def linhas(self) -> list[tuple[str, int, int, int]]:
        """(escalão, taxa efetiva, ganho de hoje nesse escalão, imposto se todo o ganho de hoje lá estivesse)."""
        total = sum(self.ganhos, Fraction(0))
        partes = [arredondar(g) for g in self.ganhos]
        maior = max(range(len(partes)), key=lambda i: abs(partes[i]))
        partes[maior] += arredondar(total) - sum(partes)  # o cêntimo do arredondamento fica na parte maior
        return [(e[2], self.taxa_efetiva(i), partes[i],
                 arredondar(max(total, Fraction(0)) * (100 - e[1]) * self.taxa / (100 * ips.TOTAL)))
                for i, e in enumerate(ESCALOES)]

    @property
    def proxima_texto(self) -> tuple[date, int, int] | None:
        """(dia, ganho em cêntimos, taxa efetiva nova)."""
        if self.proxima is None:
            return None
        dia, escalao, ganho = self.proxima
        return dia, arredondar(ganho), self.taxa_efetiva(escalao)


def _detencao(lotes: tuple[Lote, ...], taxa: int, hoje: date) -> Detencao:
    ganhos = [Fraction(0)] * len(ESCALOES)
    mudancas: dict[tuple[date, int], Fraction] = {}
    for l in lotes:
        i = max(e for e in range(len(ESCALOES)) if e == 0 or hoje >= _inicio_do_escalao(l.compra, e))
        ganhos[i] += l.ganho
        if i + 1 < len(ESCALOES):
            chave = (_inicio_do_escalao(l.compra, i + 1), i + 1)
            mudancas[chave] = mudancas.get(chave, Fraction(0)) + l.ganho
    proxima = min(mudancas, default=None)
    return Detencao(tuple(ganhos), taxa, (*proxima, mudancas[proxima]) if proxima else None)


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
    detido_desde: date | None = None
    detencao: Detencao | None = None  # None sem `detido_desde` ou se não der para estimar

    @property
    def custo_cent(self) -> int:
        return max(0, self.custo_escrito_cent + self.aportes_depois_cent)

    @property
    def ganho_cent(self) -> int:
        return self.valor_cent - self.custo_cent

    @property
    def imposto_cent(self) -> int:
        if self.detencao is not None:
            return arredondar(max(self.detencao.tributavel, Fraction(0)) * self.taxa / ips.TOTAL)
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


def resumo(conn: sqlite3.Connection, hoje: date | None = None) -> ResumoFiscal:
    """Uma linha por plataforma ativa com dados fiscais; à parte, as que calculam ganho e ainda não os têm.
    Créditos e casa ficam de fora (a casa de morada própria tem regras próprias, fora deste cálculo)."""
    hoje = hoje or date.today()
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
        lotes = _lotes(conn, d) if d.detido_desde else None
        linhas.append(LinhaFiscal(
            p["id"], p["nome"], p["saldo_cent"] or 0, d.custo_cent, d.data_custo, d.taxa,
            sum(aportes), any(a < 0 for a in aportes), _leitura_anterior(conn, p["id"], d.data_custo),
            d.detido_desde, _detencao(lotes, d.taxa, hoje) if lotes else None,
        ))
    return ResumoFiscal(tuple(linhas), tuple(sem))
