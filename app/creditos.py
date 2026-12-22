"""Simulação dos créditos: prestação com outra Euribor e amortizações antecipadas. Lógica sem web, só contas.

O capital em dívida vem do último check-in; a taxa (TAN) e o mês da última prestação escrevem-se uma vez por crédito
(tabela `creditos_condicoes`, v12). Prestações constantes (sistema francês):
    prestação = D × i ÷ (1 − (1 + i)^−n),  i = TAN ÷ 12,  n = prestações do mês do check-in até à última, inclusive.
Os juros totais somam-se mês a mês, arredondados ao cêntimo, e a última prestação acerta o resto.

Limites (o ecrã diz-os): a taxa fica igual até ao fim; seguros e comissões da conta não entram; a prestação do banco
pode diferir em cêntimos (contagem de dias). A app mostra os números, não diz se se deve amortizar.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext

from app import calc, categorias

CHOQUES = (-1000, 1000, 2000, 3000)  # milésimas de ponto: -1, +1, +2 e +3 p.p.
MAXIMO_TAN = 30000
MAXIMO_MESES = 600
# Teto legal da comissão de reembolso antecipado, em centésimas de ponto (Decreto-Lei n.º 74-A/2017)
COMISSAO_VARIAVEL, COMISSAO_FIXA = 50, 200


@dataclass(frozen=True)
class Condicoes:
    tan: int  # milésimas de ponto (3,412 % = 3412)
    fim: str  # AAAA-MM da última prestação
    indexado: bool


def tan_para_texto(tan: int) -> str:
    inteiro, resto = divmod(tan, 1000)
    return f"{inteiro}" if resto == 0 else f"{inteiro},{resto:03d}".rstrip("0")


def tan_de_texto(texto: str) -> int:
    """'3,412' -> 3412. Até 3 casas decimais, como a Euribor. Levanta ValueError."""
    t = texto.strip().replace("%", "").replace(".", ",")  # numa taxa o ponto só pode ser decimal
    valor = calc.texto_para_decimal(t) * 1000
    if valor != valor.to_integral_value() or not 0 <= valor <= MAXIMO_TAN:
        raise ValueError("Taxa inválida")
    return int(valor)


def condicoes(conn: sqlite3.Connection) -> dict[int, Condicoes]:
    return {r["plataforma_id"]: Condicoes(r["tan"], r["fim"], bool(r["indexado"]))
            for r in conn.execute("SELECT * FROM creditos_condicoes")}


def validar(form: dict[str, str], mes: str) -> tuple[Condicoes | None, dict[str, str]]:
    """Campos tan, fim (AAAA-MM) e indexado. `mes` = mês do último check-in do crédito."""
    erros: dict[str, str] = {}
    tan = 0
    fim = (form.get("fim") or "").strip()
    try:
        tan = tan_de_texto(form.get("tan", ""))
    except ValueError:
        erros["tan"] = "Taxa inválida (0 a 30, até 3 casas: 3,412)"
    try:
        n = calc.mes_para_indice(fim) - calc.mes_para_indice(mes) + 1
        if not 1 <= n <= MAXIMO_MESES:
            erros["fim"] = f"Tem de ser entre {calc.formatar_mes(mes)} e {MAXIMO_MESES // 12} anos depois"
    except ValueError:
        erros["fim"] = "Mês inválido"
    return (None if erros else Condicoes(tan, fim, bool(form.get("indexado")))), erros


def definir(conn: sqlite3.Connection, plataforma_id: int, c: Condicoes) -> None:
    with conn:
        conn.execute(
            """INSERT INTO creditos_condicoes (plataforma_id, tan, fim, indexado) VALUES (?, ?, ?, ?)
               ON CONFLICT (plataforma_id) DO UPDATE SET tan = excluded.tan, fim = excluded.fim,
                   indexado = excluded.indexado""", (plataforma_id, c.tan, c.fim, int(c.indexado)))


# --- Contas -------------------------------------------------------------------------------------------------------

def prestacao(divida_cent: int, tan: int, n: int) -> int:
    """Prestação constante, em cêntimos."""
    if divida_cent <= 0:
        return 0
    with localcontext() as ctx:
        ctx.prec = 40
        i = Decimal(tan) / 1200000
        valor = Decimal(divida_cent) / n if tan == 0 else divida_cent * i / (1 - (1 + i) ** -n)
        return int(valor.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def pagar(divida_cent: int, tan: int, prestacao_cent: int, n_max: int) -> tuple[int, int]:
    """(número de prestações, juros totais). A última, ou a de `n_max`, paga o que faltar."""
    juros_total = n = 0
    while divida_cent > 0:
        n += 1
        juros = (divida_cent * tan + 600000) // 1200000
        juros_total += juros
        if n >= n_max:
            break
        divida_cent -= prestacao_cent - juros
    return n, juros_total


@dataclass(frozen=True)
class Credito:
    plataforma_id: int
    nome: str
    mes: str  # do último check-in
    divida_cent: int
    registada_cent: int  # aporte do último check-in (prestação paga, com seguros se os incluir)
    condicoes: Condicoes | None

    @property
    def n(self) -> int:
        return calc.mes_para_indice(self.condicoes.fim) - calc.mes_para_indice(self.mes) + 1

    @property
    def simulavel(self) -> bool:
        return self.condicoes is not None and self.divida_cent > 0 and self.n >= 1

    def com_choque(self, choque: int) -> int:
        """Prestação com a taxa mudada em `choque` milésimas de ponto (nunca abaixo de 0 %); a taxa fixa não muda."""
        tan = max(0, self.condicoes.tan + choque) if self.condicoes.indexado else self.condicoes.tan
        return prestacao(self.divida_cent, tan, self.n)

    @property
    def prestacao_cent(self) -> int:
        return self.com_choque(0)

    @property
    def comissao_maxima(self) -> int:
        return COMISSAO_VARIAVEL if self.condicoes.indexado else COMISSAO_FIXA


def listar(conn: sqlite3.Connection) -> list[Credito]:
    """Créditos ativos com registo, pela ordem do ecrã."""
    escritas = condicoes(conn)
    lista = []
    for p in conn.execute("SELECT id, nome FROM plataformas WHERE ativa = 1 AND categoria = ? ORDER BY ordem, id",
                          (categorias.CATEGORIA_CREDITO,)):
        r = conn.execute("SELECT mes, saldo_cent, aporte_cent FROM registos_mensais WHERE plataforma_id = ? "
                         "ORDER BY mes DESC LIMIT 1", (p["id"],)).fetchone()
        if r is not None:
            lista.append(Credito(p["id"], p["nome"], r["mes"], -r["saldo_cent"], r["aporte_cent"], escritas.get(p["id"])))
    return lista


@dataclass(frozen=True)
class Opcao:
    prestacao_cent: int
    n: int
    juros_cent: int
    juros_poupados_cent: int

    def liquido_cent(self, comissao_cent: int) -> int:
        return self.juros_poupados_cent - comissao_cent


@dataclass(frozen=True)
class Amortizacao:
    credito: Credito
    valor_cent: int
    comissao_cent: int
    atual: Opcao
    manter_prazo: Opcao  # a prestação desce
    manter_prestacao: Opcao  # acaba mais cedo


def amortizar(c: Credito, valor_cent: int, comissao: int) -> Amortizacao:
    """Amortização antecipada feita agora. `comissao` em centésimas de ponto do valor amortizado."""
    if not 0 < valor_cent <= c.divida_cent:
        raise ValueError(f"Tem de ser mais de 0 e no máximo a dívida ({calc.formatar_euros(c.divida_cent)})")
    tan, n, resto = c.condicoes.tan, c.n, c.divida_cent - valor_cent
    p0 = c.prestacao_cent
    n0, juros0 = pagar(c.divida_cent, tan, p0, n)
    p1 = prestacao(resto, tan, n)
    n1, juros1 = pagar(resto, tan, p1, n)
    n2, juros2 = pagar(resto, tan, p0, n)
    return Amortizacao(
        c, valor_cent, (valor_cent * comissao + 5000) // 10000, Opcao(p0, n0, juros0, 0),
        Opcao(p1, n1, juros1, juros0 - juros1), Opcao(p0 if resto else 0, n2, juros2, juros0 - juros2))
