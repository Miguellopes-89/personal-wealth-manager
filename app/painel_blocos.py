"""Blocos do painel redesenhado (especificação em `docs/especificacao-painel.md`): só leitura, sem web.

O painel responde a uma pergunta ("estamos melhor do que no mês passado e porquê?"). Aqui ficam as contas dos blocos
novos, a partir do `dashboard.Painel` já construído (os números são os mesmos do resto da app):
- `destaque`: património líquido, variação do mês dividida em dinheiro novo e rendimento, variação no ano;
- `indicador_indice`: a comparação com índices a mostrar num cartão (uma só);
- `atencao`: a lista curta "Precisa de atenção" (links para o ecrã onde se resolve cada coisa).
Dinheiro em cêntimos (int); percentagens só para mostrar.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from app import calc, classificacao, dashboard, extrato_resumo, ips, liquidez, plausibilidade


def totais_por_mes(painel: dashboard.Painel) -> list[int]:
    """Património líquido de cada mês de `painel.meses` (soma das categorias, como no gráfico da evolução)."""
    return [sum(valores) for valores in zip(*(s.valores_cent for s in painel.evolucao))] or [0] * len(painel.meses)


@dataclass(frozen=True)
class Destaque:
    patrimonio_cent: int
    variacao_cent: int | None  # face ao mês anterior; None no primeiro mês
    variacao_pct: float | None  # só para mostrar; None sem mês anterior ou com património anterior <= 0
    novo_cent: int | None  # dinheiro novo do mês (aportes + contas sem ganho)
    rendimento_cent: int | None  # ganhos do mês (juros e valorização, já sem os juros dos créditos)
    outros_cent: int  # plataformas novas + reavaliação da casa: não são poupança nem rendimento
    ano_cent: int | None  # variação desde o primeiro check-in do ano (a fotografia do fim do ano anterior); None nesse mês
    ano_desde: str | None  # o mês de partida dessa variação (AAAA-MM)


def destaque(painel: dashboard.Painel) -> Destaque:
    totais = totais_por_mes(painel)
    atual = totais[-1]
    variacao = pct = None
    novo = rendimento = None
    outros = 0
    if len(totais) > 1:
        variacao = atual - totais[-2]
        if totais[-2] > 0:
            pct = variacao * 100 / totais[-2]
        c = painel.crescimento[-1]
        if c is not None:
            novo, rendimento, outros = c.dinheiro_novo_cent, c.rendimento_cent, c.novas_cent + c.casa_cent
    # O check-in de janeiro é a fotografia do fim do ano anterior: o ano parte daí, como no gráfico e nos índices
    # (partir do de dezembro metia a variação de dezembro, e as plataformas criadas em janeiro, no ano novo).
    base = next(i for i, m in enumerate(painel.meses) if m[:4] == painel.mes[:4])
    ultimo = len(totais) - 1
    ano = atual - totais[base] if base < ultimo else None
    return Destaque(atual, variacao, pct, novo, rendimento, outros, ano,
                    painel.meses[base] if ano is not None else None)


@dataclass(frozen=True)
class IndicadorIndice:
    nome: str
    perimetro_rotulo: str
    periodo: str  # "Este ano" ou "Desde o início"
    resultado: dashboard.ComparacaoPeriodo


def indicador_indice(painel: dashboard.Painel) -> IndicadorIndice | None:
    """Uma comparação para o cartão: a de um índice com perímetro (ex.: Investimento) antes da do património todo;
    o ano civil antes de "desde o início" (só se o ano ainda não tiver dois valores do índice). None sem dados."""
    ordenadas = sorted(painel.comparacoes, key=lambda c: c.perimetro is None)  # estável: mantém a ordem dos índices
    for campo, rotulo in (("ano", "Este ano"), ("tudo", "Desde o início")):
        for c in ordenadas:
            resultado = getattr(c, campo)
            if resultado is not None:
                return IndicadorIndice(c.nome, c.perimetro_rotulo, rotulo, resultado)
    return None


@dataclass(frozen=True)
class ItemAtencao:
    texto: str
    href: str
    aviso: bool = True  # False = só informação (ex.: data do próximo check-in)


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def _pendentes_extrato(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM extrato_movimentos WHERE categoria_id IS NULL").fetchone()[0]


def atencao(conn: sqlite3.Connection, painel: dashboard.Painel, ultimo_mes: extrato_resumo.ResumoMes | None,
            hoje: date) -> list[ItemAtencao]:
    """O que pede uma ação, primeiro os avisos e no fim a informação. Lista vazia = nada pendente."""
    mes = calc.formatar_mes(painel.mes)
    itens: list[ItemAtencao] = []
    if painel.desatualizado:
        itens.append(ItemAtencao(f"Check-in de {calc.formatar_mes(painel.mes_atual)} por fazer", "/checkin"))
    sem_registo = [c for c in painel.cartoes if not c.registado and c.saldo_cent is not None and not c.por_registar]
    if sem_registo:
        itens.append(ItemAtencao(
            f"{_plural(len(sem_registo), 'plataforma', 'plataformas')} sem registo em {mes}: conta o último saldo",
            f"/checkin?mes={painel.mes}"))
    for c in painel.cartoes:
        if calc.AVISO_GANHO_NEGATIVO in c.avisos:
            itens.append(ItemAtencao(f"Ganho negativo em {c.nome} em {mes}: confirma o saldo e o aporte",
                                     f"/checkin?mes={painel.mes}"))
        if calc.AVISO_JUROS_NEGATIVOS in c.avisos:
            itens.append(ItemAtencao(f"Juros negativos em {c.nome} em {mes}: confirma a dívida e a prestação",
                                     f"/checkin?mes={painel.mes}"))
        if any(a in plausibilidade.CODIGOS for a in c.avisos):
            itens.append(ItemAtencao(f"Variação fora do habitual em {c.nome} em {mes}: confirma o saldo e o aporte",
                                     f"/checkin?mes={painel.mes}"))
    em_falta = [c for c in painel.cartoes if c.em_falta]
    if em_falta:
        itens.append(ItemAtencao(
            f"{_plural(len(em_falta), 'aporte abaixo do plano', 'aportes abaixo do plano')} em {mes}",
            "/planos#aportes"))
    for d in painel.desafios:
        if d.em_falta:
            itens.append(ItemAtencao(
                f"Desafio{'' if d.ano == hoje.year else f' de {d.ano}'} em {d.plataforma}: "
                f"{_plural(len(d.em_falta), 'semana', 'semanas')} em falta "
                f"({calc.formatar_euros(d.em_falta_cent)})", "/planos#desafio"))
    pendentes = _pendentes_extrato(conn)
    if pendentes:
        mes_rever = classificacao.mes_a_rever(conn)
        itens.append(ItemAtencao(
            f"{_plural(pendentes, 'movimento', 'movimentos')} por classificar no extrato",
            f"/extrato/revisao?mes={mes_rever}" if mes_rever else "/extrato/revisao"))
    if painel.classes is not None and painel.classes.fora_da_banda:
        nomes = ", ".join(l.rotulo for l in painel.classes.fora_da_banda)
        itens.append(ItemAtencao(f"Alocação fora da margem do IPS: {nomes}", "/ips"))
    if painel.classes is not None:
        liq = liquidez.resumo(conn, painel.classes)
        if liq.diferenca_cent is not None and liq.diferenca_cent < 0:
            itens.append(ItemAtencao(
                f"Liquidez abaixo do alvo de {ips.peso_para_texto(liq.alvo_meses)} meses de despesa: faltam "
                f"{calc.formatar_euros(-liq.diferenca_cent)}", "/ips#liquidez"))
    # Informação: não pede nada já, mas ajuda a ler os números
    # Um crédito que só entrou no check-in depois desse mês nunca terá os juros separados: não há nada a esperar.
    if ultimo_mes is not None and any(not c.sem_saldo_inicial for c in ultimo_mes.creditos_por_confirmar):
        itens.append(ItemAtencao(
            f"Juros dos créditos de {calc.formatar_mes(ultimo_mes.mes)} por confirmar no check-in de "
            f"{calc.formatar_mes(ultimo_mes.mes_seguinte)}", f"/extrato?mes={ultimo_mes.mes}", aviso=False))
    if painel.classes is not None and painel.classes.por_classificar_cent:
        itens.append(ItemAtencao(
            f"{calc.formatar_euros(painel.classes.por_classificar_cent)} sem classe de ativo (composição por escrever)",
            "/ips#plataformas", aviso=False))
    if not painel.desatualizado:
        proximo = date.fromisoformat(extrato_resumo.mes_seguinte(painel.mes_atual) + "-01")
        dias = (proximo - hoje).days
        itens.append(ItemAtencao(
            f"Próximo check-in a {proximo.strftime('%d/%m/%Y')} ({'amanhã' if dias == 1 else f'daqui a {dias} dias'})",
            "/checkin", aviso=False))
    return itens
