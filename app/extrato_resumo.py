"""Extrato da Conta Principal, fase 4: resumo do mês, despesa por categoria com comparação e evolução mensal.

Só leitura (esquema v10, sem tabelas novas). Os ecrãs estão em `app/rotas_extrato.py` (/extrato).
Regras de docs/especificacao-extratos.md:
- o mês de um movimento é o mês civil da Data Operação;
- sinais: no extrato, saída = negativo. Receitas mostram-se como a soma das entradas (menos estornos); despesas e
  poupança como o que saiu (positivo), com os reembolsos e os levantamentos de plataformas a abater;
- **taxa de poupança = (receitas − despesas) ÷ receitas**, em fração exata, arredondada só na apresentação;
- movimentos internos e por classificar ficam à parte: não são receita, despesa nem poupança;
- um mês está **completo** quando há um extrato gerado depois do último dia desse mês e os saldos dos seus movimentos
  ligam uns aos outros (`quebras`: um buraco entre extratos deixa o mês parcial); só meses completos entram na média
  dos últimos 6 meses. Um primeiro mês que comece a meio não se deteta: não há saldo anterior a que o ligar.

Créditos (fase 5, secção 7 da especificação): as prestações estão em categorias de despesa ligadas a uma plataforma
da categoria Créditos. Os juros da prestação debitada no mês M são `−ganho` do registo dessa plataforma no check-in
de M+1 (a "fotografia" do dia 1 mostra o mês anterior): `ganho = saldo(M+1) − saldo(M) − aporte(M+1)`, com o saldo
guardado negativo. Nas contas do mês, **juros = despesa** e **capital = prestação − juros = poupança** (Dívida ›
Amortização de capital), calculado aqui, sem mexer nos movimentos. Sem os check-ins de M e M+1, ou com juros
impossíveis (negativos ou maiores do que a prestação), a prestação conta inteira como despesa e o ecrã avisa.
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
class Credito:
    """Prestação de um crédito num mês, separada em juros e capital com o check-in do mês seguinte."""
    plataforma_id: int
    nome: str
    prestacao_cent: int  # o que saiu no mês para este crédito (positivo; estornos abatem)
    juros_cent: int | None  # −ganho do registo de M+1; None = falta um dos check-ins (`falta`)
    falta: str | None = None  # o mês (AAAA-MM) do check-in que falta para saber os juros
    aviso: str | None = None  # juros impossíveis: a prestação conta inteira como despesa
    sem_saldo_inicial: bool = False  # o crédito só entrou no check-in depois deste mês: nunca se separam
    categorias: tuple[tuple[int, int], ...] = ()  # (categoria_id, prestação) de cada categoria ligada

    @property
    def confirmado(self) -> bool:
        return self.juros_cent is not None and self.aviso is None

    @property
    def capital_cent(self) -> int:
        """Prestação − juros; 0 enquanto os juros não estão confirmados (a prestação conta toda como despesa)."""
        return self.prestacao_cent - self.juros_cent if self.confirmado else 0

    def capital_por_categoria(self) -> dict[int, int]:
        """O capital repartido pelas categorias ligadas a este crédito, na proporção da prestação de cada uma
        (o arredondamento fica na última, para a soma bater ao cêntimo). Quase sempre há uma só categoria."""
        capital = self.capital_cent
        if not capital:
            return {}
        itens = sorted(self.categorias)
        resultado, resto = {}, capital
        for i, (cid, prestacao) in enumerate(itens):
            if i == len(itens) - 1:
                resultado[cid] = resto
            else:
                resultado[cid] = arredondar(Fraction(capital * prestacao, self.prestacao_cent))
                resto -= resultado[cid]
        return resultado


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
    creditos: tuple[Credito, ...] = ()
    capital_cent: int = 0  # capital amortizado: já tirado das despesas e somado à poupança
    quebra: tuple[str, str] | None = None  # buraco no extrato que toca neste mês (dias AAAA-MM-DD, ver `quebras`)

    @property
    def mes_seguinte(self) -> str:
        """O check-in que dá os juros das prestações deste mês."""
        return mes_seguinte(self.mes)

    @property
    def juros_cent(self) -> int:
        """Juros confirmados das prestações do mês (fazem parte das despesas)."""
        return sum(c.juros_cent for c in self.creditos if c.confirmado)

    @property
    def creditos_por_confirmar(self) -> tuple[Credito, ...]:
        """Créditos cuja prestação conta inteira como despesa (falta check-in ou juros impossíveis)."""
        return tuple(c for c in self.creditos if not c.confirmado)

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
    """Meses (com movimentos) para os quais existe um extrato gerado depois do último dia do mês, sem quebras."""
    geracao = conn.execute("SELECT MAX(data_geracao) FROM extrato_importacoes").fetchone()[0]
    if geracao is None:
        return set()
    com_quebra = _quebra_por_mes(conn)
    return {m for m in meses(conn) if ultimo_dia(m) < geracao and m not in com_quebra}


def quebras(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Pares (dia, dia seguinte com movimentos) entre os quais faltam movimentos: o saldo do segundo não parte do
    saldo em que o primeiro acabou. O mesmo dia duas vezes = a falha está dentro desse dia.

    Primeiro vê-se o extrato inteiro sem olhar para as datas: se todos os movimentos cabem num só caminho de saldos,
    não falta nada (o banco pode listar um movimento fora da ordem das datas). Só se não couberem se procura o dia.
    A ordem dentro de um dia não fica gravada, por isso cada dia trata-se como um caminho de saldos: cada movimento
    vai de `saldo - montante` a `saldo`. Um saldo de onde se sai mais vezes do que se chega é o início do dia; o
    contrário é o fim. Um dia sem início nem fim volta ao ponto de partida (ex.: uma saída e a sua devolução).
    """
    por_dia: dict[str, list[tuple[int, int]]] = {}
    for r in conn.execute("SELECT data_operacao, montante_cent, saldo_cent FROM extrato_movimentos ORDER BY data_operacao"):
        por_dia.setdefault(r["data_operacao"], []).append((r["saldo_cent"] - r["montante_cent"], r["saldo_cent"]))
    total: dict[int, int] = {}
    for de, para in (p for passos in por_dia.values() for p in passos):
        total[de] = total.get(de, 0) + 1
        total[para] = total.get(para, 0) - 1
    if sum(g for g in total.values() if g > 0) <= 1:
        return []
    resultado: list[tuple[str, str]] = []
    dia_anterior: str | None = None
    fins_anteriores: set[int] = set()
    for dia, passos in por_dia.items():
        grau: dict[int, int] = {}
        for de, para in passos:
            grau[de] = grau.get(de, 0) + 1
            grau[para] = grau.get(para, 0) - 1
        inicios = {s for s, g in grau.items() if g > 0} or set(grau)
        fins = {s for s, g in grau.items() if g < 0}
        liga = fins_anteriores & inicios
        if dia_anterior is not None and not liga:
            resultado.append((dia_anterior, dia))
        if sum(g for g in grau.values() if g > 0) > 1:
            resultado.append((dia, dia))
        dia_anterior, fins_anteriores = dia, fins or liga or set(grau)
    return resultado


def _quebra_por_mes(conn: sqlite3.Connection) -> dict[str, tuple[str, str]]:
    """{mês: primeira quebra que lhe toca}. Não se sabe em que dia está o buraco: contam o mês de antes e o de depois."""
    resultado: dict[str, tuple[str, str]] = {}
    for de, ate in quebras(conn):
        for mes in (de[:7], ate[:7]):
            resultado.setdefault(mes, (de, ate))
    return resultado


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
            internos: tuple[Interno, ...] = (), creditos: tuple[Credito, ...] = (),
            quebra: tuple[str, str] | None = None) -> ResumoMes:
    def soma(tipo: str) -> int:
        return somas.get(tipo, (0, 0))[0]

    capital = sum(c.capital_cent for c in creditos)
    return ResumoMes(
        mes=mes,
        completo=completo,
        movimentos=sum(n for _, n in somas.values()),
        receitas_cent=soma("receita"),
        despesas_cent=-soma("despesa") - capital,
        poupanca_cent=-soma("poupanca") + capital,
        internos_cent=soma("interno"),
        pendentes=somas.get("pendente", (0, 0))[1],
        pendentes_cent=soma("pendente"),
        total_cent=sum(s for s, _ in somas.values()),
        internos=internos,
        creditos=creditos,
        capital_cent=capital,
        quebra=quebra,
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


def mes_seguinte(mes: str) -> str:
    i = calc.mes_para_indice(mes) + 1
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


def creditos(conn: sqlite3.Connection) -> dict[str, tuple[Credito, ...]]:
    """{mês: créditos com prestação nesse mês}, com os juros tirados do check-in do mês seguinte.

    Prestação = o que saiu nas categorias de despesa ligadas a uma plataforma da categoria Créditos (`credito`).
    """
    prestacoes: dict[str, dict[int, dict[int, int]]] = {}
    nomes: dict[int, str] = {}
    for r in conn.execute(
        """SELECT substr(m.data_operacao, 1, 7) AS mes, p.id AS pid, p.nome, c.id AS cid,
                  SUM(m.montante_cent) AS soma
           FROM extrato_movimentos m JOIN extrato_categorias c ON c.id = m.categoria_id
           JOIN extrato_grupos g ON g.id = c.grupo_id JOIN plataformas p ON p.id = c.plataforma_id
           WHERE g.tipo = 'despesa' AND p.categoria = 'credito'
           GROUP BY mes, p.id, c.id"""
    ):
        prestacoes.setdefault(r["mes"], {}).setdefault(r["pid"], {})[r["cid"]] = -r["soma"]
        nomes[r["pid"]] = r["nome"]
    if not prestacoes:
        return {}
    registos = {
        (r["plataforma_id"], r["mes"]): (r["saldo_cent"], r["aporte_cent"])
        for r in conn.execute(
            """SELECT r.plataforma_id, r.mes, r.saldo_cent, r.aporte_cent FROM registos_mensais r
               JOIN plataformas p ON p.id = r.plataforma_id WHERE p.categoria = 'credito'""")
    }
    primeiro_registo: dict[int, str] = {}
    for pid, mes_registo in sorted(registos):
        primeiro_registo.setdefault(pid, mes_registo)
    # Um crédito ainda sem registos só pode entrar num check-in depois do último que já foi feito.
    ultimo_checkin = conn.execute("SELECT MAX(mes) FROM registos_mensais").fetchone()[0] or ""
    resultado: dict[str, tuple[Credito, ...]] = {}
    for mes, por_plataforma in prestacoes.items():
        seguinte = mes_seguinte(mes)
        lista = []
        for pid, por_categoria in sorted(por_plataforma.items(), key=lambda x: nomes[x[0]].lower()):
            prestacao = sum(por_categoria.values())
            antes, depois = registos.get((pid, mes)), registos.get((pid, seguinte))
            juros = falta = aviso = None
            sem_saldo_inicial = primeiro_registo[pid] > mes if pid in primeiro_registo else ultimo_checkin >= mes
            if depois is None:
                falta = seguinte
            elif antes is None:
                falta = mes
            else:
                juros = -(depois[0] - antes[0] - depois[1])
                if prestacao <= 0:
                    aviso = "sem prestação a separar neste mês (estornos?)"
                elif juros < 0:
                    aviso = (f"juros negativos ({calc.formatar_euros(-juros)} a menos) no check-in de "
                             f"{calc.formatar_mes(seguinte)}: confira o capital em dívida e a prestação")
                elif juros > prestacao:
                    aviso = (f"juros ({calc.formatar_euros(juros)}) maiores do que a prestação: confira o check-in "
                             f"de {calc.formatar_mes(seguinte)}")
            lista.append(Credito(pid, nomes[pid], prestacao, juros, falta, aviso, sem_saldo_inicial,
                                 tuple(sorted(por_categoria.items()))))
        resultado[mes] = tuple(lista)
    return resultado


def resumo_mes(conn: sqlite3.Connection, mes: str) -> ResumoMes:
    """Resumo de um mês (AAAA-MM), com o detalhe dos movimentos internos."""
    calc.mes_para_indice(mes)
    return _resumo(mes, _somas(conn).get(mes, {}), mes in meses_completos(conn), _internos(conn, mes),
                   creditos(conn).get(mes, ()), _quebra_por_mes(conn).get(mes))


def evolucao(conn: sqlite3.Connection) -> list[ResumoMes]:
    """Um resumo por mês com movimentos, do mais antigo para o mais recente (sem o detalhe dos internos)."""
    somas = _somas(conn)
    completos = meses_completos(conn)
    por_mes = creditos(conn)
    return [_resumo(m, somas[m], m in completos, creditos=por_mes.get(m, ())) for m in sorted(somas)]


def mes_por_defeito(conn: sqlite3.Connection) -> str | None:
    """O último mês completo; sem nenhum, o mês mais recente com movimentos."""
    lista = meses(conn)
    completos = meses_completos(conn)
    feitos = [m for m in lista if m in completos]
    if feitos:
        return feitos[-1]
    return lista[-1] if lista else None


def ultimo_mes_completo(conn: sqlite3.Connection) -> ResumoMes | None:
    """Resumo do último mês completo (cartão do painel, secção 9); None sem nenhum mês completo."""
    completos = meses_completos(conn)
    return resumo_mes(conn, max(completos)) if completos else None


# --- Despesa de referência (fundo de liberdade, secção 9) ---------------------------------------------------------

@dataclass(frozen=True)
class ReferenciaReal:
    """Média da saída de dinheiro para despesas nos últimos meses completos (até 6).

    Cada mês conta `despesas + capital amortizado`, isto é, as despesas **com a prestação inteira** dos créditos (é o
    que sai da conta todos os meses), sem os internos nem os pendentes.
    """

    media_cent: int
    meses: tuple[str, ...]  # do mais antigo para o mais recente
    valores_cent: tuple[int, ...]  # um por mês, pela mesma ordem

    @property
    def n_meses(self) -> int:
        return len(self.meses)

    @property
    def automatica(self) -> bool:
        """Com 6 meses completos (e média positiva) substitui o valor escrito à mão; com menos só se mostra ao lado."""
        return self.n_meses >= MESES_MEDIA and self.media_cent > 0


def despesa_referencia(conn: sqlite3.Connection) -> ReferenciaReal | None:
    """Média dos últimos 6 meses completos (ou dos que houver); None sem nenhum mês completo."""
    completos = [r for r in evolucao(conn) if r.completo][-MESES_MEDIA:]
    if not completos:
        return None
    valores = tuple(r.despesas_cent + r.capital_cent for r in completos)
    return ReferenciaReal(arredondar(Fraction(sum(valores), len(valores))), tuple(r.mes for r in completos), valores)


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
    movimentos: tuple[MovimentoDespesa, ...] = ()  # os do mês escolhido
    capital_cent: int = 0  # prestação de crédito: capital do mês escolhido, já tirado de `mes_cent` (vai à poupança)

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

    # Créditos: em cada mês, o capital amortizado sai da categoria da prestação (fica só os juros).
    capital: dict[str, dict[int, int]] = {}
    for m, lista in creditos(conn).items():
        if m in usados:
            for c in lista:
                for cid, valor in c.capital_por_categoria().items():
                    capital.setdefault(m, {})[cid] = valor
                    por_cat[cid][m] -= valor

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
        capital_mes = sum(capital.get(mes, {}).values()) if cat_id is None else capital.get(mes, {}).get(cat_id, 0)
        return LinhaDespesa(cat_id, nome, valores.get(mes, 0), valores.get(anterior, 0),
                            _media([valores.get(m, 0) for m in janela]), tuple(detalhe.get(cat_id, ())), capital_mes)

    com_capital = {cid for por in capital.values() for cid in por}
    linhas = [linha(i, nomes[i], v) for i, v in por_cat.items() if any(v.values()) or i in com_capital]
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
