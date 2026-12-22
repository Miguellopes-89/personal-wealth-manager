"""Painel do PWM (dashboard v1): lógica sem web.

Tudo o que envolve dinheiro fica aqui, em cêntimos (int), e é testável sem servidor; a camada web
(main.py) só chama `construir_painel` e entrega o resultado ao template.

Regras:
- Os cartões, a alocação e os planos mostram só plataformas ativas.
- Uma plataforma inativa conta no património e no ganho até ao seu último registo, que tem saldo 0
  (só se desativa uma conta fechada, ver `plataformas.py`): desativá-la não reescreve o passado.
- O saldo de um mês sem registo é o do último registo anterior: uma plataforma que não foi tocada
  num check-in não desaparece do património nem faz o gráfico "cair".
- O painel mostra o último mês com registos (`Painel.mes`); `desatualizado` diz se já passou o mês atual.
- A cobertura do fundo de liberdade é o saldo da categoria `emergencia` no mês do painel a dividir pela
  despesa mensal de referência (`configuracao.py`); sem referência, o painel mostra só o saldo.
- Comparação com índices (v6): a rentabilidade de um perímetro (uma categoria ou o património todo) sem contar
  com os aportes, encadeada mês a mês (rentabilidade ponderada no tempo), contra a variação do índice entre os
  mesmos meses. Ver `_rentabilidades` e `_comparar`.
- Créditos e casa (v8): o património é LÍQUIDO (ativos - dívidas): um crédito tem saldo negativo (capital em dívida),
  aporte = prestação paga e ganho = -juros; a casa vale o valor estimado e a reavaliação não é ganho (aparece à parte
  em "De onde veio o crescimento"). Nenhum dos dois entra na alocação nem no perímetro "Património todo" dos índices,
  que mede só o património financeiro.
- Classes de ativo (v9): o património financeiro dividido por classe (ações, obrigações, ouro, liquidez...) segundo a
  composição de cada plataforma, contra os alvos do IPS (ver `ips.py`).
- Desafio das 52 semanas (desde o esquema v4): o previsto pelo plano até hoje divide-se em quatro partes que
  somam sempre o previsto: anteriores ao registo (domingos até à primeira leitura: estão no saldo inicial, não
  foram verificados um a um), confirmados no check-in (`depositos_desafio`), em falta (domingos já cobertos
  por uma leitura e não confirmados) e por confirmar (depois da última leitura: entram no próximo check-in).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from app import calc, categorias, checkin, configuracao, extrato_resumo, indices, ips, planos

CATEGORIA_FUNDO = categorias.CATEGORIA_FUNDO  # código interno; no ecrã, por defeito, "Fundo de liberdade"
CATEGORIA_CREDITO = categorias.CATEGORIA_CREDITO
CATEGORIA_IMOVEL = categorias.CATEGORIA_IMOVEL

TOTAL_DESAFIO_CENT = 100 * sum(range(1, planos.SEMANAS_DO_DESAFIO + 1))  # 1.378,00 €


@dataclass(frozen=True)
class Cartao:
    """Uma plataforma no painel, referida ao mês do painel."""

    plataforma_id: int
    nome: str
    categoria: str
    titular: str
    saldo_cent: int | None  # o do mês, ou o do último registo anterior; None se nunca foi registada
    registado: bool  # há registo no mês do painel
    ganho_cent: int | None
    aporte_cent: int | None  # aporte registado no mês (None se não há registo)
    plano_cent: int | None  # aporte esperado no mês; None = sem plano ou sem termo de comparação
    por_registar: bool  # tem plano e registo anterior, mas nada gravado no mês do painel
    avisos: tuple[str, ...] = ()
    variacao_cent: int | None = None  # saldo do mês - saldo do mês anterior (None no primeiro registo)

    @property
    def em_falta(self) -> bool:
        if self.por_registar:
            return True
        if self.categoria == CATEGORIA_CREDITO:  # a prestação muda com a Euribor: pagar menos não é falhar o plano
            return False
        return self.plano_cent is not None and self.registado and (self.aporte_cent or 0) < self.plano_cent


@dataclass(frozen=True)
class Totais:
    patrimonio_cent: int  # líquido: ativos - dívidas
    variacao_cent: int | None  # face ao mês anterior (inclui aportes e ganho); None no primeiro mês
    ganho_cent: int | None  # soma dos ganhos do mês; None se nenhuma plataforma tem ganho calculável
    dividas_cent: int = 0  # capital em dívida dos créditos no mês (positivo); 0 = sem créditos
    casa_cent: int = 0  # valor estimado da casa no mês

    @property
    def ativos_cent(self) -> int:
        return self.patrimonio_cent + self.dividas_cent


@dataclass(frozen=True)
class SerieCategoria:
    categoria: str
    rotulo: str
    valores_cent: tuple[int, ...]  # um por mês de `Painel.meses`


@dataclass(frozen=True)
class Crescimento:
    """De onde veio a variação do património de um mês face ao anterior (cêntimos).

    As cinco partes somam sempre a variação (`total_cent`):
    - aportes: aportes (e levantamentos) registados nas plataformas com ganho;
    - liquidez: variação do saldo das plataformas sem ganho (contas à ordem, numerário...), por onde entram os
      salários e saem as despesas e os próprios aportes;
    - rendimento: soma dos ganhos do mês (juros, valorização; pode ser negativo);
    - novas: saldo inicial de uma plataforma cujo primeiro registo é neste mês (não é poupança nem rendimento);
    - casa (v8): variação do valor estimado da casa (reavaliação: não é poupança nem rendimento).
    Um crédito conta como plataforma com ganho: a prestação é aporte (amortiza a dívida) e os juros entram no
    rendimento, a negativo.
    Os aportes saem das contas à ordem: "dinheiro novo" (aportes + liquidez) é o que ficou de lado dos salários.
    """

    mes: str
    aportes_cent: int
    liquidez_cent: int
    rendimento_cent: int
    novas_cent: int
    casa_cent: int = 0

    @property
    def dinheiro_novo_cent(self) -> int:
        return self.aportes_cent + self.liquidez_cent

    @property
    def total_cent(self) -> int:
        return self.aportes_cent + self.liquidez_cent + self.rendimento_cent + self.novas_cent + self.casa_cent


@dataclass(frozen=True)
class FatiaAlocacao:
    categoria: str
    rotulo: str
    valor_cent: int
    percentagem: float  # só para mostrar; o valor de verdade é `valor_cent`


@dataclass(frozen=True)
class ProgressoDesafio:
    plataforma: str
    ano: int
    semana: int  # n-ésimo domingo do ano já passado (0 = ainda nenhum)
    previsto_cent: int  # soma do plano até hoje
    total_cent: int
    anteriores_cent: int = 0  # domingos até à primeira leitura: no saldo inicial, não verificados
    confirmado_cent: int = 0  # confirmados no check-in
    em_falta: tuple[planos.Semana, ...] = ()  # cobertos por uma leitura e não confirmados
    por_confirmar: tuple[planos.Semana, ...] = ()  # depois da última leitura

    @property
    def em_falta_cent(self) -> int:
        return sum(s.valor_cent for s in self.em_falta)

    @property
    def por_confirmar_cent(self) -> int:
        return sum(s.valor_cent for s in self.por_confirmar)

    @property
    def feito_cent(self) -> int:
        """Anteriores ao registo + confirmados: o que conta como depositado na barra."""
        return self.anteriores_cent + self.confirmado_cent


@dataclass(frozen=True)
class Cobertura:
    """Quantos meses de despesas o fundo de liberdade paga, no mês do painel."""

    saldo_cent: int
    despesa_mensal_cent: int | None  # a que conta: a média real com 6 meses de extrato, senão a manual; None = nenhuma
    manual_cent: int | None = None  # a escrita à mão (fica gravada mesmo quando a média real a substitui)
    real: extrato_resumo.ReferenciaReal | None = None  # média dos meses completos do extrato (None = sem extrato)

    @property
    def automatica(self) -> bool:
        """A cobertura usa a média real do extrato (6 meses completos), não o valor manual."""
        return self.real is not None and self.real.automatica

    @property
    def meses(self) -> float | None:
        """Só para mostrar (uma casa decimal); os valores de verdade estão em cêntimos."""
        if not self.despesa_mensal_cent:
            return None
        return self.saldo_cent / self.despesa_mensal_cent


@dataclass(frozen=True)
class ComparacaoPeriodo:
    """Rentabilidade do perímetro e variação do índice entre dois meses com valor do índice.

    As variações são frações exatas (Fraction: 1/20 = +5 %), calculadas a partir de cêntimos e de valores
    inteiros; só a apresentação passa a float.
    """

    mes_inicio: str
    mes_fim: str
    carteira: Fraction
    indice: Fraction

    @property
    def n_meses(self) -> int:
        return calc.mes_para_indice(self.mes_fim) - calc.mes_para_indice(self.mes_inicio)

    @property
    def carteira_pct(self) -> float:
        return float(self.carteira * 100)

    @property
    def indice_pct(self) -> float:
        return float(self.indice * 100)

    @property
    def diferenca_pp(self) -> float:
        """Pontos percentuais: positivo = o perímetro rendeu mais do que o índice."""
        return float((self.carteira - self.indice) * 100)

    def _por_ano(self, variacao: Fraction) -> float | None:
        if self.n_meses < 12:  # anualizar meio ano de dados exagera o ruído
            return None
        return ((1 + float(variacao)) ** (12 / self.n_meses) - 1) * 100

    @property
    def carteira_ano_pct(self) -> float | None:
        return self._por_ano(self.carteira)

    @property
    def indice_ano_pct(self) -> float | None:
        return self._por_ano(self.indice)


@dataclass(frozen=True)
class Comparacao:
    indice_id: int
    nome: str
    perimetro: str | None  # código da categoria; None = património todo
    perimetro_rotulo: str
    tudo: ComparacaoPeriodo | None  # "Desde o início"; None = faltam dados
    ano: ComparacaoPeriodo | None  # "Este ano"


@dataclass(frozen=True)
class Painel:
    mes: str
    mes_atual: str
    desatualizado: bool
    totais: Totais
    cartoes: tuple[Cartao, ...]
    meses: tuple[str, ...]  # do primeiro registo até `mes`, sem buracos
    evolucao: tuple[SerieCategoria, ...]
    alocacao: tuple[FatiaAlocacao, ...]
    desafios: tuple[ProgressoDesafio, ...]
    cobertura: Cobertura | None = None  # None se não há plataformas da categoria do fundo de liberdade
    categorias: tuple[categorias.Categoria, ...] = ()  # pela ordem do ecrã: nomes e cores (esquema v5)
    crescimento: tuple[Crescimento | None, ...] = ()  # um por mês de `meses`; None no primeiro (não há anterior)
    comparacoes: tuple[Comparacao, ...] = ()  # uma por índice ativo (v6)
    classes: ips.Alocacao | None = None  # alocação por classe de ativo e alvos do IPS (v9)


def _meses_entre(primeiro: str, ultimo: str) -> list[str]:
    """['2026-07', ..., '2026-09'] com todos os meses do intervalo, tenham ou não registos."""
    inicio, fim = calc.mes_para_indice(primeiro), calc.mes_para_indice(ultimo)
    return [f"{n // 12:04d}-{n % 12 + 1:02d}" for n in range(inicio, fim + 1)]


def _saldo_em(registos: list[sqlite3.Row], mes: str) -> int | None:
    """Saldo do último registo com mês <= `mes` (os registos vêm ordenados por mês)."""
    saldo = None
    for r in registos:
        if r["mes"] > mes:
            break
        saldo = r["saldo_cent"]
    return saldo


def _saldos_por_mes(registos: list[sqlite3.Row], meses: list[str], ativa: bool) -> list[int | None]:
    """Saldo em cada mês. Uma inativa só conta até ao seu último registo (depois disso, None)."""
    ultimo = registos[-1]["mes"] if registos else None
    return [
        _saldo_em(registos, m) if ativa or (ultimo is not None and m <= ultimo) else None for m in meses
    ]


def _esperado_desafio(registos: list[sqlite3.Row], mes: str, inicio: date) -> int | None:
    """Aporte previsto pelo desafio entre a leitura anterior e a deste mês; None se faltarem datas."""
    atual = next((r for r in registos if r["mes"] == mes), None)
    anterior = next((r for r in reversed(registos) if r["mes"] < mes), None)
    if atual is None or anterior is None:
        return None
    d_atual, d_anterior = checkin.ler_data(atual["data_leitura"]), checkin.ler_data(anterior["data_leitura"])
    if d_atual is None or d_anterior is None or d_atual <= d_anterior:
        return None
    return planos.sugerir_desafio(d_anterior, d_atual, inicio).total_cent


def construir_painel(conn: sqlite3.Connection, hoje: date | None = None) -> Painel | None:
    """Painel do último mês com registos; None se ainda não há nenhum registo."""
    hoje = hoje or date.today()
    todas = conn.execute(
        """SELECT id, nome, categoria, titular, plano_mensal_cent, calcula_ganho, entra_alocacao, ativa
           FROM plataformas ORDER BY ordem, id"""
    ).fetchall()
    plataformas = [p for p in todas if p["ativa"]]
    registos: dict[int, list[sqlite3.Row]] = {p["id"]: [] for p in todas}
    for r in conn.execute(
        "SELECT plataforma_id, mes, saldo_cent, aporte_cent, data_leitura FROM registos_mensais ORDER BY mes"
    ):
        registos[r["plataforma_id"]].append(r)

    todos = [r["mes"] for lista in registos.values() for r in lista]
    if not todos:
        return None
    mes = max(todos)
    meses = _meses_entre(min(todos), mes)

    inicio_desafio: dict[int, date | None] = {}  # plataformas com o Desafio das 52 semanas
    for linha in conn.execute(
        "SELECT plataforma_id, data_inicio FROM planos WHERE tipo = ? ORDER BY id", (planos.TIPO_DESAFIO_52,)
    ):
        inicio_desafio.setdefault(linha["plataforma_id"], checkin.ler_data(linha["data_inicio"]))

    lista_categorias = tuple(categorias.listar(conn))
    rotulos = {c.codigo: c.nome for c in lista_categorias}
    saldos = {p["id"]: _saldos_por_mes(registos[p["id"]], meses, bool(p["ativa"])) for p in todas}

    # Evolução: patrimónios por categoria e por mês (inativas incluídas até ao último registo)
    por_categoria: dict[str, list[int]] = {}
    for p in todas:
        acumulado = por_categoria.setdefault(p["categoria"], [0] * len(meses))
        for i, saldo in enumerate(saldos[p["id"]]):
            acumulado[i] += saldo or 0
    evolucao = tuple(
        SerieCategoria(c, rotulos[c], tuple(por_categoria[c]))
        for c in rotulos
        if c in por_categoria
    )
    total_por_mes = [sum(valores[i] for valores in por_categoria.values()) for i in range(len(meses))]

    # Ganho de cada plataforma em cada mês
    resultados: dict[tuple[int, str], calc.ResultadoMes] = {}
    for p in todas:
        lista = [calc.Registo(r["mes"], r["saldo_cent"], r["aporte_cent"]) for r in registos[p["id"]]]
        for res in calc.calcular_serie(
            lista, bool(p["calcula_ganho"]), credito=p["categoria"] == CATEGORIA_CREDITO
        ):
            resultados[(p["id"], res.mes)] = res

    crescimento = _crescimento(todas, registos, saldos, resultados, meses)
    inicio_ano = next(i for i, m in enumerate(meses) if m[:4] == mes[:4])
    comparacoes = []
    for ind in indices.listar(conn, so_ativos=True):
        rent = _rentabilidades(todas, saldos, resultados, meses, ind.perimetro)
        valores = indices.valores(conn, ind.id)
        comparacoes.append(Comparacao(
            ind.id, ind.nome, ind.perimetro,
            rotulos.get(ind.perimetro, ind.perimetro) if ind.perimetro else "Património todo",
            tudo=_comparar(meses, rent, valores, 0),
            ano=_comparar(meses, rent, valores, inicio_ano),
        ))

    cartoes: list[Cartao] = []
    for p in plataformas:
        pid = p["id"]
        res = resultados.get((pid, mes))
        registado = res is not None
        tem_anterior = any(r["mes"] < mes for r in registos[pid])
        tem_plano = pid in inicio_desafio or p["plano_mensal_cent"] > 0
        plano = None
        if registado and tem_anterior:  # no saldo inicial não há aporte a comparar
            if pid in inicio_desafio:
                if inicio_desafio[pid] is not None:
                    plano = _esperado_desafio(registos[pid], mes, inicio_desafio[pid])
            elif p["plano_mensal_cent"] > 0:
                plano = p["plano_mensal_cent"]
        cartoes.append(
            Cartao(
                plataforma_id=pid,
                nome=p["nome"],
                categoria=p["categoria"],
                titular=p["titular"],
                saldo_cent=saldos[pid][-1],
                registado=registado,
                ganho_cent=res.ganho_cent if res else None,
                aporte_cent=res.aporte_cent if res else None,
                plano_cent=plano,
                por_registar=tem_plano and tem_anterior and not registado,
                avisos=res.avisos if res else (),
                variacao_cent=_variacao(saldos[pid]),
            )
        )

    # O ganho do mês inclui o de uma conta fechada nesse mês (já não tem cartão, mas o dinheiro foi real)
    ganhos = [
        res.ganho_cent for p in todas
        if (res := resultados.get((p["id"], mes))) is not None and res.ganho_cent is not None
    ]
    totais = Totais(
        patrimonio_cent=total_por_mes[-1],
        variacao_cent=total_por_mes[-1] - total_por_mes[-2] if len(total_por_mes) > 1 else None,
        ganho_cent=sum(ganhos) if ganhos else None,
        dividas_cent=-por_categoria.get(CATEGORIA_CREDITO, [0])[-1],
        casa_cent=por_categoria.get(CATEGORIA_IMOVEL, [0])[-1],
    )

    # Alocação: só as plataformas marcadas, agrupadas por categoria
    por_categoria_alocacao: dict[str, int] = {}
    for p in plataformas:
        saldo = saldos[p["id"]][-1]
        if p["entra_alocacao"] and p["categoria"] not in categorias.FORA_DO_FINANCEIRO and saldo and saldo > 0:
            por_categoria_alocacao[p["categoria"]] = por_categoria_alocacao.get(p["categoria"], 0) + saldo
    total_alocacao = sum(por_categoria_alocacao.values())
    alocacao = tuple(
        FatiaAlocacao(c, rotulos[c], por_categoria_alocacao[c], por_categoria_alocacao[c] * 100 / total_alocacao)
        for c in rotulos
        if c in por_categoria_alocacao
    )

    # Alocação por classe de ativo (v9): todo o património financeiro das ativas, com os alvos do IPS
    classes = ips.alocacao(conn, [(p["id"], p["categoria"], saldos[p["id"]][-1]) for p in plataformas])

    # Desafio das 52 semanas: o previsto pelo plano até hoje (domingos do ano civil já passados), dividido
    # entre anteriores ao registo, confirmados, em falta e por confirmar
    desafios: list[ProgressoDesafio] = []
    for p in plataformas:
        inicio = inicio_desafio.get(p["id"])
        if inicio is None or inicio > hoje:
            continue
        # O ano anterior continua à vista enquanto tiver semanas por resolver (o check-in continua a pedi-las). Se
        # estiverem todas por confirmar, o ano não foi acompanhado na app (sem leituras com data): não se mostra.
        if inicio.year < hoje.year:
            passado = _progresso_desafio(conn, p["id"], p["nome"], inicio, date(hoje.year - 1, 12, 31))
            if passado.em_falta or 0 < passado.por_confirmar_cent < passado.previsto_cent:
                desafios.append(passado)
        desafios.append(_progresso_desafio(conn, p["id"], p["nome"], inicio, hoje))

    # Fundo de liberdade: mesma regra do património (inativas contam até ao último registo, que é 0)
    cobertura = None
    if CATEGORIA_FUNDO in por_categoria:
        manual = configuracao.obter_despesa_mensal(conn)
        real = extrato_resumo.despesa_referencia(conn)
        usada = real.media_cent if real is not None and real.automatica else manual
        cobertura = Cobertura(por_categoria[CATEGORIA_FUNDO][-1], usada, manual, real)

    mes_atual = checkin.mes_de(hoje)
    return Painel(
        mes=mes,
        mes_atual=mes_atual,
        desatualizado=mes < mes_atual,
        totais=totais,
        cartoes=tuple(cartoes),
        meses=tuple(meses),
        evolucao=evolucao,
        alocacao=alocacao,
        desafios=tuple(desafios),
        cobertura=cobertura,
        categorias=lista_categorias,
        crescimento=crescimento,
        comparacoes=tuple(comparacoes),
        classes=classes,
    )


def _variacao(saldos: list[int | None]) -> int | None:
    """Variação do saldo no último mês do painel; None se não há os dois saldos (ex.: primeiro registo)."""
    if len(saldos) < 2 or saldos[-1] is None or saldos[-2] is None:
        return None
    return saldos[-1] - saldos[-2]


def _crescimento(
    todas: list[sqlite3.Row],
    registos: dict[int, list[sqlite3.Row]],
    saldos: dict[int, list[int | None]],
    resultados: dict[tuple[int, str], calc.ResultadoMes],
    meses: list[str],
) -> tuple[Crescimento | None, ...]:
    """Origem da variação de cada mês (ver `Crescimento`). Usa os mesmos saldos do gráfico da evolução, por isso
    as partes somam exatamente a variação do total: uma plataforma não tocada num mês não muda (saldo do último
    registo) e o ganho de vários meses aparece no mês em que volta a ser registada."""
    resultado: list[Crescimento | None] = [None]
    for i in range(1, len(meses)):
        mes = meses[i]
        aportes = liquidez = rendimento = novas = casa = 0
        for p in todas:
            pid = p["id"]
            antes, agora = saldos[pid][i - 1] or 0, saldos[pid][i] or 0
            if registos[pid] and registos[pid][0]["mes"] == mes:  # primeiro registo desta plataforma
                novas += agora - antes
            elif p["categoria"] == CATEGORIA_IMOVEL:  # reavaliação (a casa nunca calcula ganho)
                casa += agora - antes
            elif p["calcula_ganho"]:
                res = resultados.get((pid, mes))
                if res is not None:
                    aportes += res.aporte_cent
                    rendimento += res.ganho_cent or 0
            else:
                liquidez += agora - antes
        resultado.append(Crescimento(mes, aportes, liquidez, rendimento, novas, casa))
    return tuple(resultado)


def _rentabilidades(
    todas: list[sqlite3.Row],
    saldos: dict[int, list[int | None]],
    resultados: dict[tuple[int, str], calc.ResultadoMes],
    meses: list[str],
    perimetro: str | None,
) -> list[Fraction | None]:
    """Rentabilidade de cada mês do perímetro (categoria, ou None = património todo); None no primeiro mês e
    nos meses em que o perímetro não tinha dinheiro. "Património todo" é o financeiro: sem créditos nem casa (v8).

    rentabilidade = soma dos ganhos ÷ dinheiro em jogo no início do mês, sendo o dinheiro em jogo:
    - numa plataforma com ganho registada no mês: saldo anterior + aporte (os aportes fazem-se no início do mês; um
      levantamento, aporte negativo, conta no fim: tirá-lo no início punha o ganho do mês todo sobre o que sobrou);
    - numa plataforma com ganho não registada no mês: o saldo anterior (rende 0 neste mês; o ganho aparece todo
      no mês em que voltar a ser registada, como no resto do painel);
    - numa plataforma sem ganho (contas à ordem, numerário): o saldo anterior, a render 0. É o custo real do
      dinheiro parado. Os salários entram depois da leitura e não contam como dinheiro em jogo.
    Uma plataforma no seu primeiro registo fica de fora (não tem saldo anterior).
    """
    resultado: list[Fraction | None] = [None]
    for i in range(1, len(meses)):
        mes = meses[i]
        ganho = base = 0
        for p in todas:
            if perimetro is not None and p["categoria"] != perimetro:
                continue
            if perimetro is None and p["categoria"] in categorias.FORA_DO_FINANCEIRO:
                continue
            antes = saldos[p["id"]][i - 1]
            if antes is None:
                continue
            res = resultados.get((p["id"], mes))
            if p["calcula_ganho"] and res is not None and res.ganho_cent is not None:
                ganho += res.ganho_cent
                base += res.saldo_cent - res.ganho_cent - min(res.aporte_cent, 0)  # = saldo anterior + entradas
            else:
                base += antes
        resultado.append(Fraction(ganho, base) if base > 0 else None)
    return resultado


def _comparar(
    meses: list[str], rentabilidades: list[Fraction | None], valores: dict[str, int], inicio: int
) -> ComparacaoPeriodo | None:
    """Comparação desde `inicio` (posição em `meses`): do primeiro ao último mês com valor do índice.

    Precisa de dois meses com valor e de rentabilidade em todos os meses entre eles; se faltar no início
    (perímetro ainda sem dinheiro), começa no mês com valor seguinte. None se não houver dados que cheguem.
    """
    com_valor = [k for k in range(inicio, len(meses)) if meses[k] in valores]
    if len(com_valor) < 2:
        return None
    fim = com_valor[-1]
    for comeco in com_valor[:-1]:
        trecho = rentabilidades[comeco + 1: fim + 1]
        if all(r is not None for r in trecho):
            acumulado = Fraction(1)
            for r in trecho:
                acumulado *= 1 + r
            return ComparacaoPeriodo(
                meses[comeco], meses[fim], acumulado - 1, Fraction(valores[meses[fim]], valores[meses[comeco]]) - 1
            )
    return None


def _progresso_desafio(conn: sqlite3.Connection, pid: int, nome: str, inicio: date, hoje: date) -> ProgressoDesafio:
    sugestao = planos.sugerir_desafio(date(hoje.year - 1, 12, 31), hoje, inicio)
    semana = sugestao.semanas[-1].numero if sugestao.semanas else 0
    datas = [
        d for r in conn.execute(
            "SELECT data_leitura FROM registos_mensais WHERE plataforma_id = ? ORDER BY mes", (pid,)
        ).fetchall()
        if (d := checkin.ler_data(r["data_leitura"])) is not None
    ]
    primeira = datas[0] if datas else None
    ultima = max(datas) if datas else None
    feitos = checkin.confirmados(conn, pid)
    anteriores, confirmado, em_falta, por_confirmar = 0, 0, [], []
    for s in sugestao.semanas:
        if s.data in feitos:
            confirmado += s.valor_cent
        elif primeira is not None and s.data <= primeira:
            anteriores += s.valor_cent
        elif ultima is not None and s.data <= ultima:
            em_falta.append(s)
        else:
            por_confirmar.append(s)
    return ProgressoDesafio(
        nome, hoje.year, semana, sugestao.total_cent, TOTAL_DESAFIO_CENT,
        anteriores_cent=anteriores, confirmado_cent=confirmado,
        em_falta=tuple(em_falta), por_confirmar=tuple(por_confirmar),
    )


def dados_graficos(painel: Painel) -> dict:
    """Os dados dos dois gráficos, em estruturas simples para o template as passar ao JavaScript (em cêntimos).

    `total_cent` é o património de cada mês (soma das categorias). `inicio_ano` é a posição do primeiro mês
    do ano do painel: o filtro "Este ano" mostra a partir daí, "Desde o início" mostra tudo.
    """
    total = [sum(valores) for valores in zip(*(s.valores_cent for s in painel.evolucao))] or [0] * len(painel.meses)
    ano = painel.mes[:4]
    inicio_ano = next(i for i, m in enumerate(painel.meses) if m[:4] == ano)
    return {
        "meses": list(painel.meses),
        "total_cent": total,
        "inicio_ano": inicio_ano,
        "evolucao": [
            {"categoria": s.categoria, "rotulo": s.rotulo, "valores_cent": list(s.valores_cent)}
            for s in painel.evolucao
        ],
        "alocacao": [
            {"categoria": f.categoria, "rotulo": f.rotulo, "valor_cent": f.valor_cent} for f in painel.alocacao
        ],
        # Um por mês (null no primeiro). O filtro soma os meses depois do primeiro do período, como a variação.
        "crescimento": [
            None if c is None else {
                "aportes_cent": c.aportes_cent,
                "liquidez_cent": c.liquidez_cent,
                "rendimento_cent": c.rendimento_cent,
                "novas_cent": c.novas_cent,
                "casa_cent": c.casa_cent,
            }
            for c in painel.crescimento
        ],
    }
