"""Extrato da Conta Principal, fase 4: resumo do mês, despesa por categoria com comparação e evolução mensal.

Só leitura (esquema v10, sem tabelas novas). Os ecrãs estão em `app/rotas_extrato.py` (/extrato).
Regras de docs/especificacao-extratos.md:
- o mês de um movimento é o mês civil da Data Operação;
- sinais: no extrato, saída = negativo. Receitas mostram-se como a soma das entradas (menos estornos); despesas e
  poupança como o que saiu (positivo), com os reembolsos e os levantamentos de plataformas a abater;
- **taxa de poupança = (receitas − despesas) ÷ receitas**, em fração exata, arredondada só na apresentação;
- movimentos internos e por classificar ficam à parte: não são receita, despesa nem poupança;
- um mês está **completo** quando há um extrato gerado depois do último dia desse mês; só meses completos entram na
  média dos últimos 6 meses.
Por agora as prestações dos créditos contam inteiras como despesa: a separação juros/capital (com o check-in do mês
seguinte) é a fase 5.
"""
from __future__ import annotations

import calendar
import sqlite3
from dataclasses import dataclass
from fractions import Fraction

from app import calc

MESES_MEDIA = 6
MESES_GRAFICO = 12


def ultimo_dia(mes: str) -> str:
    """'2026-02' -> '2026-02-28'."""
    calc.mes_para_indice(mes)  # valida
    ano, m = int(mes[:4]), int(mes[5:7])
    return f"{mes}-{calendar.monthrange(ano, m)[1]:02d}"


def mes_anterior(mes: str) -> str:
    i = calc.mes_para_indice(mes) - 1
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


def arredondar(valor: Fraction) -> int:
    """Arredonda ao inteiro mais próximo, metades para longe do zero (o `round` do Python arredonda ao par)."""
    inteiro = (abs(valor.numerator) * 2 + valor.denominator) // (2 * valor.denominator)
    return inteiro if valor >= 0 else -inteiro


def percentagem_texto(valor: Fraction | None) -> str:
    """Fraction(13, 40) -> '32,5 %' (uma casa decimal; '—' sem valor)."""
    if valor is None:
        return "—"
    decimas = arredondar(valor * 1000)
    sinal = "−" if decimas < 0 else ""
    inteiro, resto = divmod(abs(decimas), 10)
    return f"{sinal}{inteiro},{resto} %"


# --- Totais por mês -----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Interno:
    grupo: str
    nome: str
    liquido_cent: int  # com o sinal do extrato: + entrou na conta, − saiu


@dataclass(frozen=True)
class ResumoMes:
    mes: str
    completo: bool
    movimentos: int
    receitas_cent: int
    despesas_cent: int  # o que saiu (positivo); estornos abatem
    poupanca_cent: int  # o que saiu para poupança e investimento (positivo); levantamentos abatem
    internos_cent: int  # líquido, com o sinal do extrato
    pendentes: int
    pendentes_cent: int  # líquido, com o sinal do extrato
    total_cent: int  # soma de todos os montantes do mês = variação do saldo da conta
    internos: tuple[Interno, ...] = ()

    @property
    def sobra_cent(self) -> int:
        """Receitas − despesas: o que o mês deixou para poupar."""
        return self.receitas_cent - self.despesas_cent

    @property
    def taxa_poupanca(self) -> Fraction | None:
        """(Receitas − Despesas) ÷ Receitas; None sem receitas."""
        if self.receitas_cent <= 0:
            return None
        return Fraction(self.sobra_cent, self.receitas_cent)

    @property
    def taxa_texto(self) -> str:
        return percentagem_texto(self.taxa_poupanca)


def meses_completos(conn: sqlite3.Connection) -> set[str]:
    """Meses (com movimentos) para os quais existe um extrato gerado depois do último dia do mês."""
    geracao = conn.execute("SELECT MAX(data_geracao) FROM extrato_importacoes").fetchone()[0]
    if geracao is None:
        return set()
    return {m for m in meses(conn) if ultimo_dia(m) < geracao}


def meses(conn: sqlite3.Connection) -> list[str]:
    """Meses com movimentos, do mais antigo para o mais recente."""
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT substr(data_operacao, 1, 7) FROM extrato_movimentos ORDER BY 1")]


def _somas(conn: sqlite3.Connection) -> dict[str, dict[str, tuple[int, int]]]:
    """{mês: {tipo ou 'pendente': (soma dos montantes, n.º de movimentos)}}."""
    resultado: dict[str, dict[str, tuple[int, int]]] = {}
    for r in conn.execute(
        """SELECT substr(m.data_operacao, 1, 7) AS mes, COALESCE(g.tipo, 'pendente') AS tipo,
                  SUM(m.montante_cent) AS soma, COUNT(*) AS n
           FROM extrato_movimentos m
           LEFT JOIN extrato_categorias c ON c.id = m.categoria_id
           LEFT JOIN extrato_grupos g ON g.id = c.grupo_id
           GROUP BY mes, tipo"""
    ):
        resultado.setdefault(r["mes"], {})[r["tipo"]] = (r["soma"], r["n"])
    return resultado


def _resumo(mes: str, somas: dict[str, tuple[int, int]], completo: bool,
            internos: tuple[Interno, ...] = ()) -> ResumoMes:
    def soma(tipo: str) -> int:
        return somas.get(tipo, (0, 0))[0]

    return ResumoMes(
        mes=mes,
        completo=completo,
        movimentos=sum(n for _, n in somas.values()),
        receitas_cent=soma("receita"),
        despesas_cent=-soma("despesa"),
        poupanca_cent=-soma("poupanca"),
        internos_cent=soma("interno"),
        pendentes=somas.get("pendente", (0, 0))[1],
        pendentes_cent=soma("pendente"),
        total_cent=sum(s for s, _ in somas.values()),
        internos=internos,
    )


def _internos(conn: sqlite3.Connection, mes: str) -> tuple[Interno, ...]:
    """Saldo líquido de cada categoria interna com movimentos no mês (ex.: Trabalho › Despesas a reembolsar, D1)."""
    return tuple(
        Interno(r["grupo"], r["nome"], r["soma"])
        for r in conn.execute(
            """SELECT g.nome AS grupo, c.nome, SUM(m.montante_cent) AS soma
               FROM extrato_movimentos m JOIN extrato_categorias c ON c.id = m.categoria_id
               JOIN extrato_grupos g ON g.id = c.grupo_id
               WHERE g.tipo = 'interno' AND m.data_operacao LIKE ? || '-%'
               GROUP BY c.id ORDER BY g.ordem, g.id, c.ordem, c.id""",
            (mes,),
        )
    )


def resumo_mes(conn: sqlite3.Connection, mes: str) -> ResumoMes:
    """Resumo de um mês (AAAA-MM), com o detalhe dos movimentos internos."""
    calc.mes_para_indice(mes)
    return _resumo(mes, _somas(conn).get(mes, {}), mes in meses_completos(conn), _internos(conn, mes))


def evolucao(conn: sqlite3.Connection) -> list[ResumoMes]:
    """Um resumo por mês com movimentos, do mais antigo para o mais recente (sem o detalhe dos internos)."""
    somas = _somas(conn)
    completos = meses_completos(conn)
    return [_resumo(m, somas[m], m in completos) for m in sorted(somas)]


def mes_por_defeito(conn: sqlite3.Connection) -> str | None:
    """O último mês completo; sem nenhum, o mês mais recente com movimentos."""
    lista = meses(conn)
    completos = meses_completos(conn)
    feitos = [m for m in lista if m in completos]
    if feitos:
        return feitos[-1]
    return lista[-1] if lista else None


# --- Despesa por categoria ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class MovimentoDespesa:
    data: str
    descricao: str
    montante_cent: int  # com o sinal do extrato: − saiu, + estorno


@dataclass(frozen=True)
class LinhaDespesa:
    categoria_id: int | None  # None = linha do total
    nome: str
    mes_cent: int
    anterior_cent: int
    media_cent: int | None  # None = sem meses completos antes deste
    movimentos: tuple[MovimentoDespesa, ...] = ()  # os do mês escolhido (o detalhe que dá `mes_cent`)

    @property
    def diferenca_cent(self) -> int:
        """Mês − mês anterior (positivo = gastou mais)."""
        return self.mes_cent - self.anterior_cent


@dataclass(frozen=True)
class DespesaPorCategoria:
    mes: str
    anterior: str
    meses_media: tuple[str, ...]  # os meses completos usados na média (até 6, antes do mês escolhido)
    categorias: tuple[LinhaDespesa, ...]  # da que gastou mais no mês para a que gastou menos
    total: LinhaDespesa

    @property
    def mostra_media(self) -> bool:
        """Com menos de 3 meses completos a média só repete o mês anterior: não se mostra."""
        return len(self.meses_media) >= MINIMO_MESES_MEDIA


MINIMO_MESES_MEDIA = 3


def _media(valores: list[int]) -> int | None:
    return arredondar(Fraction(sum(valores), len(valores))) if valores else None


def despesa_por_categoria(conn: sqlite3.Connection, mes: str) -> DespesaPorCategoria:
    """Despesa de cada categoria no mês, no mês anterior e em média nos últimos 6 meses completos antes do mês.

    Lista simples (sem linhas de grupo), da categoria que gastou mais no mês para a que gastou menos; cada linha traz
    os movimentos do mês que dão o seu valor. Só aparecem as categorias com despesa em algum desses meses (inativas
    incluídas: os movimentos contam na mesma). A média soma as despesas de cada mês da janela e divide pelo número de
    meses (um mês sem despesa numa categoria conta como zero); é arredondada ao cêntimo só no fim.
    """
    calc.mes_para_indice(mes)
    anterior = mes_anterior(mes)
    completos = meses_completos(conn)
    janela = tuple(sorted(m for m in completos if m < mes)[-MESES_MEDIA:])
    usados = {mes, anterior, *janela}

    por_cat: dict[int, dict[str, int]] = {}
    nomes: dict[int, str] = {}
    for r in conn.execute(
        """SELECT c.id, c.nome, substr(m.data_operacao, 1, 7) AS mes, SUM(m.montante_cent) AS soma
           FROM extrato_movimentos m JOIN extrato_categorias c ON c.id = m.categoria_id
           JOIN extrato_grupos g ON g.id = c.grupo_id
           WHERE g.tipo = 'despesa'
           GROUP BY c.id, mes"""
    ):
        if r["mes"] in usados:
            por_cat.setdefault(r["id"], {})[r["mes"]] = -r["soma"]
            nomes[r["id"]] = r["nome"]

    detalhe: dict[int, list[MovimentoDespesa]] = {}
    for r in conn.execute(
        """SELECT m.categoria_id, m.data_operacao, m.descricao, m.montante_cent
           FROM extrato_movimentos m JOIN extrato_categorias c ON c.id = m.categoria_id
           JOIN extrato_grupos g ON g.id = c.grupo_id
           WHERE g.tipo = 'despesa' AND m.data_operacao LIKE ? || '-%'
           ORDER BY m.data_operacao, m.id""",
        (mes,),
    ):
        detalhe.setdefault(r["categoria_id"], []).append(
            MovimentoDespesa(r["data_operacao"], r["descricao"], r["montante_cent"]))

    def linha(cat_id: int | None, nome: str, valores: dict[str, int]) -> LinhaDespesa:
        return LinhaDespesa(cat_id, nome, valores.get(mes, 0), valores.get(anterior, 0),
                            _media([valores.get(m, 0) for m in janela]), tuple(detalhe.get(cat_id, ())))

    linhas = [linha(i, nomes[i], v) for i, v in por_cat.items() if any(v.values())]
    linhas.sort(key=lambda l: (-l.mes_cent, -l.anterior_cent, l.nome.lower()))
    total: dict[str, int] = {}
    for v in por_cat.values():
        for m, valor in v.items():
            total[m] = total.get(m, 0) + valor
    return DespesaPorCategoria(mes, anterior, janela, tuple(linhas), linha(None, "Total", total))


def dados_grafico(lista: list[ResumoMes]) -> dict:
    """Séries para o gráfico de evolução: no máximo os últimos 12 meses, para as barras continuarem legíveis
    (a tabela da evolução tem todos). Cêntimos; os meses em AAAA-MM."""
    lista = lista[-MESES_GRAFICO:]
    return {
        "meses": [r.mes for r in lista],
        "receitas_cent": [r.receitas_cent for r in lista],
        "despesas_cent": [r.despesas_cent for r in lista],
        "poupanca_cent": [r.poupanca_cent for r in lista],
        "completo": [r.completo for r in lista],
    }
