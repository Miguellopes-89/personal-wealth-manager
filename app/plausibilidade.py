"""Avisos de variação invulgar: o saldo mudou mais do que o aporte escrito e um mês normal explicam. Lógica sem web.

Serve para apanhar enganos do check-in (um dígito a mais, um depósito que faltou no aporte). Avisa depois de gravar e no
painel; nunca impede. Os limites são largos de propósito e por mês (dois meses sem registo = o dobro):
- plataformas com ganho: rendimento acima do limite da categoria, sobre o saldo anterior mais o aporte. Contas de juro
  1 %, cripto 25 %, o resto (ETF, PPR, categorias criadas na app) 5 %. Uma descida já tem o aviso de ganho negativo;
- créditos: juros acima de 1 % da dívida (12 % ao ano). Juros negativos já têm o seu aviso;
- casa: reavaliação de mais de 10 %, para cima ou para baixo;
- contas sem ganho: entram salários e saem despesas, por isso só um salto de cinco vezes (para cima ou para baixo).
Abaixo de um valor mínimo em euros não avisa. Um depósito pequeno esquecido numa conta grande não se deteta.
"""
from __future__ import annotations

from dataclasses import replace

from app import calc, categorias

RENDIMENTO_ALTO = "rendimento_alto"
JUROS_ALTOS = "juros_altos"
SALTO_CASA = "salto_casa"
SALTO_SALDO = "salto_saldo"
CODIGOS = (RENDIMENTO_ALTO, JUROS_ALTOS, SALTO_CASA, SALTO_SALDO)

# Limites em centésimas de ponto por mês (1 % = 100)
LIMITE_JURO = 100
LIMITE_MERCADO = 500
LIMITE_POR_CATEGORIA = {
    "p2p": LIMITE_JURO, "poupanca": LIMITE_JURO, "viagens": LIMITE_JURO, categorias.CATEGORIA_FUNDO: LIMITE_JURO,
    "conta_corrente": LIMITE_JURO, "transito": LIMITE_JURO, "numerario": LIMITE_JURO, "cripto": 2500,
}
LIMITE_JUROS_CREDITO = 100
LIMITE_CASA = 1000
FATOR_SALDO = 5
MINIMO_CENT = 1000  # 10 €
MINIMO_SALDO_CENT = 100000  # 1.000 €


def _codigo(categoria: str, calcula_ganho: bool, anterior: calc.ResultadoMes, atual: calc.ResultadoMes) -> str | None:
    meses = calc.mes_para_indice(atual.mes) - calc.mes_para_indice(anterior.mes)
    antes, agora = anterior.saldo_cent, atual.saldo_cent
    if categoria == categorias.CATEGORIA_IMOVEL:
        return SALTO_CASA if antes > 0 and abs(agora - antes) * 10000 > antes * LIMITE_CASA * meses else None
    if categoria == categorias.CATEGORIA_CREDITO:
        juros = -(atual.ganho_cent or 0)
        alto = juros >= MINIMO_CENT and antes < 0 and juros * 10000 > -antes * LIMITE_JUROS_CREDITO * meses
        return JUROS_ALTOS if alto else None
    if calcula_ganho:
        ganho, base = atual.ganho_cent or 0, antes + max(atual.aporte_cent, 0)
        limite = LIMITE_POR_CATEGORIA.get(categoria, LIMITE_MERCADO) * meses
        return RENDIMENTO_ALTO if ganho >= MINIMO_CENT and base >= 0 and ganho * 10000 > base * limite else None
    if abs(agora - antes) < MINIMO_SALDO_CENT or antes <= 0 or agora < 0:
        return None
    return SALTO_SALDO if agora >= antes * FATOR_SALDO or agora * FATOR_SALDO <= antes else None


def acrescentar(serie: list[calc.ResultadoMes], categoria: str, calcula_ganho: bool) -> list[calc.ResultadoMes]:
    """A mesma série (de `calc.calcular_serie`) com os avisos de variação invulgar juntos aos que já tinha."""
    resultado = serie[:1]
    for anterior, atual in zip(serie, serie[1:]):
        codigo = _codigo(categoria, calcula_ganho, anterior, atual)
        resultado.append(replace(atual, avisos=atual.avisos + (codigo,)) if codigo else atual)
    return resultado
