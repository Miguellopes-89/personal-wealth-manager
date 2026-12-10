"""Dados de demonstração (fictícios) para experimentar o PWM sem dados pessoais.

Usa SEMPRE uma base de dados e uma pasta de cópias à parte: defina PWM_DB e PWM_BACKUP antes de
executar, para nunca misturar a demonstração com dados e cópias reais. Só carrega numa base vazia.

    $env:PWM_DB = "$env:LOCALAPPDATA\\pwm\\demo.db"
    $env:PWM_BACKUP = "$env:LOCALAPPDATA\\pwm\\demo-backup"
    python -m scripts.seed_demo
    python -m uvicorn app.main:app

(Na mesma janela do PowerShell, para a aplicação abrir a mesma base de demonstração. No fim:
Remove-Item Env:PWM_DB, Env:PWM_BACKUP)
"""
from __future__ import annotations

import os
import sqlite3
from datetime import date

from app import aforro, checkin, classificacao, configuracao, db, extrato, indices, planos
from app import extrato_conferencia as conferencia
from app.extrato import Extrato, Movimento

# nome, categoria, titular, plano mensal (€), calcula ganho, entra na alocação
PLATAFORMAS = [
    ("Conta Corrente", "conta_corrente", "Conjunto", 0, 0, 0),
    ("Conta Trânsito", "transito", "Ana", 0, 0, 0),
    ("Fundo de Liberdade", "emergencia", "Conjunto", 0, 1, 0),
    ("Conta Viagens", "viagens", "Ana", 20, 1, 0),
    ("Plataforma P2P", "p2p", "Ana", 0, 1, 0),
    ("Corretora ETF A", "investimento", "Ana", 50, 1, 1),
    ("Corretora ETF B", "investimento", "Rui", 50, 1, 1),
    ("Certificados de Poupança", "poupanca", "Ana", 0, 1, 1),
    ("PPR Exemplo A", "reforma", "Ana", 50, 1, 1),
    ("PPR Exemplo B", "reforma", "Rui", 50, 1, 1),
    ("Numerário em casa", "numerario", "Conjunto", 0, 0, 0),
]

NOME_P2P = "Plataforma P2P"  # tem o Desafio das 52 semanas
INICIO_DESAFIO = "2024-01-01"

LEITURAS = [date(2026, 7, 1), date(2026, 8, 1), date(2026, 9, 1)]

DESPESA_MENSAL_EUR = 1500  # referência fictícia para a cobertura do fundo de liberdade

# Índices de referência fictícios (v6): nome, perímetro (categoria ou None = património todo), um valor por leitura.
INDICES = [
    ("Ações mundo (ETF)", "investimento", ["100", "101,2", "100,4"]),
    ("Inflação (IPC)", None, ["118,1", "118,3", "118,6"]),
]

# Certificados de Aforro fictícios (v7): plataforma, data de subscrição, unidades, valor unitário no último extrato.
AFORRO = ("Certificados de Poupança", date(2023, 3, 20), 3000, "1,07215")
AFORRO_TAXA_BASE = "2,8"

# Plataformas com ganho: saldo inicial (€) e rendimento mensal fictício.
INICIAL_EUR = {
    "Fundo de Liberdade": 3000,
    "Conta Viagens": 150,
    "Plataforma P2P": 1200,
    "Corretora ETF A": 2500,
    "Corretora ETF B": 1800,
    "Certificados de Poupança": 5000,
    "PPR Exemplo A": 4000,
    "PPR Exemplo B": 3500,
}
TAXA_MENSAL = {
    "Fundo de Liberdade": 0.002,
    "Conta Viagens": 0.001,
    "Plataforma P2P": 0.005,
    "Corretora ETF A": 0.006,
    "Corretora ETF B": 0.004,
    "Certificados de Poupança": 0.002,
    "PPR Exemplo A": 0.005,
    "PPR Exemplo B": 0.003,
}

# Plataformas só de saldo: um saldo (€) por leitura.
SO_SALDO_EUR = {
    "Conta Corrente": [2310, 2185, 2420],
    "Conta Trânsito": [100, 100, 100],
    "Numerário em casa": [150, 150, 150],
}


# Extrato fictício da Conta Corrente (v10): julho a setembro de 2026, gerado a 01/10. Julho e agosto conferem com os
# check-ins de 08 e 09 (aportes e saldo); setembro ainda não tem check-in (o de 10-2026 está por fazer).
EXTRATO_GERACAO = date(2026, 10, 1)
EXTRATO_MESES = ("2026-07", "2026-08", "2026-09")
# Movimentos fixos de cada mês: (dia, descritivo, euros). O Desafio (domingos) e o acerto da mercearia juntam-se no código.
EXTRATO_MENSAL = [
    (5, "Condominio Edificio Exemplo", "-45,00"),
    (3, "Transferencia para Conta Transito", "-100,00"),
    (3, "Subscricao PPR Exemplo A", "-50,00"),
    (3, "Subscricao PPR Exemplo B", "-50,00"),
    (6, "Electricidade Exemplo Energia", "-62,30"),
    (8, "Agua Servicos Municipais", "-27,80"),
    (10, "Telecom Exemplo Net Tv", "-54,99"),
    (12, "Bomba Combustivel Exemplo", "-55,00"),
    (14, "Restaurante O Exemplo", "-38,50"),
    (17, "Farmacia Central Exemplo", "-18,75"),
    (21, "Streaming Exemplo", "-11,99"),
    (24, "Bomba Combustivel Exemplo", "-50,00"),
    (4, "Creche Exemplo", "-280,00"),
    (9, "Ginasio Exemplo", "-35,00"),
    (15, "Seguro Saude Exemplo", "-42,00"),
    (18, "Loja Roupa Exemplo", "-60,00"),
    (25, "Comissao de manutencao de conta", "-4,16"),
    (27, "Ordenado Empresa Ficticia A", "1080,00"),
    (28, "Ordenado Empresa Ficticia B", "870,00"),
    (28, "Transferencia para Conta Viagens", "-20,00"),
]
EXTRATO_MERCEARIA = "Supermercado Exemplo"
# Saldo (€) no fim de cada mês do extrato; os de julho e agosto são os da Conta Corrente nos check-ins de 08 e 09,
# mais a compra de sábado 01/08 que o banco só lançou a 02/08 (o check-in de 01/08 já a descontava).
EXTRATO_SALDO_FIM_EUR = {"2026-07": "2197,40", "2026-08": "2420,00", "2026-09": "2650,00"}
EXTRATO_TARDIO = (date(2026, 8, 2), "Padaria Exemplo", "-12,40")
EXTRATO_POR_CLASSIFICAR = [  # ficam para a revisão (setembro), sem regra
    (date(2026, 9, 15), "Transferencia de Rui Exemplo", "35,00"),
    (date(2026, 9, 19), "Compra Loja Online 1234", "-29,90"),
]
# Regras: (texto, sentido, categoria inicial do extrato)
EXTRATO_REGRAS = [
    ("ordenado empresa ficticia a", "entrada", "Salário 1"),
    ("ordenado empresa ficticia b", "entrada", "Salário 2"),
    ("condominio", "saida", "Condomínio"),
    ("transferencia para conta transito", "saida", "Para conta intermédia A"),
    ("subscricao ppr exemplo a", "saida", "PPR A"),
    ("subscricao ppr exemplo b", "saida", "PPR B"),
    ("electricidade", "saida", "Luz"),
    ("agua servicos", "saida", "Água"),
    ("telecom exemplo", "saida", "Net+TV+telemóveis"),
    ("bomba combustivel", "saida", "Combustível"),
    ("restaurante", "saida", "Restaurantes e cafés"),
    ("padaria", "saida", "Restaurantes e cafés"),
    ("farmacia", "saida", "Farmácia"),
    ("streaming", "saida", "Subscrições"),
    ("creche exemplo", "saida", "Creche/escola"),
    ("ginasio", "saida", "Desporto"),
    ("seguro saude", "saida", "Seguro de saúde"),
    ("loja roupa", "saida", "Vestuário"),
    ("comissao de manutencao", "saida", "Comissões bancárias"),
    ("transferencia para conta viagens", "saida", "Conta de viagens"),
    ("supermercado exemplo", "saida", "Mercearia"),
    ("desafio p2p", "saida", "Plataforma P2P"),
]
# Categoria do extrato -> plataforma da demo (conferência com os aportes do check-in)
EXTRATO_LIGACOES = {
    "PPR A": "PPR Exemplo A",
    "PPR B": "PPR Exemplo B",
    "Conta de viagens": "Conta Viagens",
    "Plataforma P2P": NOME_P2P,
}
# Rota: (nome, conta intermédia, destinos, categoria ligada)
EXTRATO_ROTA = ("Corretoras", "Conta Trânsito", ("Corretora ETF A", "Corretora ETF B"), "Para conta intermédia A")


def _cent(texto: str) -> int:
    return int(texto.replace(",", "").replace("-", "")) * (-1 if texto.startswith("-") else 1)


def _movimentos_do_extrato() -> list[tuple[date, str, int]]:
    """(data, descritivo, cêntimos) por ordem cronológica, com o Desafio e a mercearia que acerta o saldo do mês."""
    inicio = date.fromisoformat(INICIO_DESAFIO)
    saldos = {m: _cent(t) for m, t in EXTRATO_SALDO_FIM_EUR.items()}
    lista: list[tuple[date, str, int]] = []
    anterior = None
    for mes in EXTRATO_MESES:
        ano, m = int(mes[:4]), int(mes[5:])
        do_mes = [(date(ano, m, d), desc, _cent(eur)) for d, desc, eur in EXTRATO_MENSAL]
        primeiro, seguinte = date(ano, m, 1), date(ano + (m == 12), m % 12 + 1, 1)
        # o movimento tardio vem antes do Desafio do mesmo dia: é o primeiro depois do fim do mês
        do_mes += [(d, desc, _cent(eur)) for d, desc, eur in [EXTRATO_TARDIO, *EXTRATO_POR_CLASSIFICAR]
                   if d.strftime("%Y-%m") == mes]
        do_mes += [(s.data, f"Desafio P2P semana {s.numero}", -s.valor_cent)
                   for s in planos.sugerir_desafio(primeiro, seguinte, inicio).semanas]
        if anterior is not None:  # a mercearia do dia 20 acerta o saldo do fim do mês
            do_mes.append((date(ano, m, 20), EXTRATO_MERCEARIA, saldos[mes] - saldos[anterior] - sum(c for *_, c in do_mes)))
        else:
            do_mes.append((date(ano, m, 20), EXTRATO_MERCEARIA, -41237))
        lista += sorted(do_mes, key=lambda x: x[0])
        anterior = mes
    return lista


def carregar_extrato(conn: sqlite3.Connection) -> None:
    """Extrato fictício da Conta Corrente: movimentos, regras, ligações às plataformas, rota e Conta Principal."""
    movs = _movimentos_do_extrato()
    saldo = _cent(EXTRATO_SALDO_FIM_EUR[EXTRATO_MESES[0]]) - sum(c for d, _, c in movs if d.strftime("%Y-%m") == EXTRATO_MESES[0])
    lista = []
    for d, desc, cent in movs:
        saldo += cent
        lista.append(Movimento(d.isoformat(), d.isoformat(), desc, cent, saldo))
    extrato.gravar(conn, Extrato(EXTRATO_GERACAO.isoformat(), tuple(lista)))

    plataforma = {r["nome"]: r["id"] for r in conn.execute("SELECT id, nome FROM plataformas")}
    categoria = {c.nome: c for c in classificacao.categorias(conn)}
    nome, intermedia, destinos, cat_rota = EXTRATO_ROTA
    rota_id = conferencia.criar_rota(conn, nome, plataforma[intermedia], [plataforma[d] for d in destinos])
    for cat, plat in [*EXTRATO_LIGACOES.items(), (cat_rota, None)]:
        c = categoria[cat]
        classificacao.editar_categoria(conn, c.id, nome=c.nome, grupo_id=c.grupo_id, ativa=True,
                                       plataforma_id=plataforma[plat] if plat else None,
                                       rota_id=None if plat else rota_id)
    for padrao, sinal, cat in EXTRATO_REGRAS:
        classificacao.criar_regra(conn, padrao, sinal, None, categoria[cat].id)
    configuracao.definir_conta_extrato(conn, plataforma["Conta Corrente"])


def carregar(conn: sqlite3.Connection) -> None:
    """Insere plataformas, o plano do Desafio (com os depósitos confirmados), a despesa de referência, três
    meses de registos fictícios, dois índices de referência com os seus valores, a subscrição de Aforro e o
    extrato fictício da Conta Corrente (julho a setembro).
    """
    with conn:
        conn.execute(
            "INSERT INTO configuracao (chave, valor) VALUES (?, ?)",
            (configuracao.DESPESA_MENSAL, DESPESA_MENSAL_EUR * 100),
        )
        for ordem, (nome, cat, titular, plano_eur, ganho, aloc) in enumerate(PLATAFORMAS, start=1):
            conn.execute(
                """INSERT INTO plataformas
                   (nome, categoria, titular, plano_mensal_cent, calcula_ganho, entra_alocacao, ordem)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (nome, cat, titular, plano_eur * 100, ganho, aloc, ordem),
            )
        p2p = conn.execute("SELECT id FROM plataformas WHERE nome = ?", (NOME_P2P,)).fetchone()
        conn.execute(
            "INSERT INTO planos (plataforma_id, tipo, data_inicio) VALUES (?, ?, ?)",
            (p2p["id"], planos.TIPO_DESAFIO_52, INICIO_DESAFIO),
        )
        inicio = date.fromisoformat(INICIO_DESAFIO)

        for p in conn.execute("SELECT id, nome, plano_mensal_cent, calcula_ganho FROM plataformas").fetchall():
            if p["calcula_ganho"]:
                saldo = INICIAL_EUR[p["nome"]] * 100
                for i, leitura in enumerate(LEITURAS):
                    semanas: tuple[planos.Semana, ...] = ()
                    if i == 0:
                        aporte = 0  # saldo inicial: sem ganho
                    else:
                        if p["nome"] == NOME_P2P:
                            semanas = planos.sugerir_desafio(LEITURAS[i - 1], leitura, inicio).semanas
                            aporte = sum(s.valor_cent for s in semanas)
                        else:
                            aporte = p["plano_mensal_cent"]
                        saldo = round((saldo + aporte) * (1 + TAXA_MENSAL[p["nome"]]))
                    mes = checkin.mes_de(leitura)
                    conn.execute(
                        """INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent, data_leitura)
                           VALUES (?, ?, ?, ?, ?)""",
                        (p["id"], mes, saldo, aporte, leitura.isoformat()),
                    )
                    conn.executemany(  # todos os depósitos do desafio confirmados no check-in
                        "INSERT INTO depositos_desafio (plataforma_id, domingo, valor_cent, mes) VALUES (?, ?, ?, ?)",
                        [(p["id"], s.data.isoformat(), s.valor_cent, mes) for s in semanas],
                    )
            else:
                for leitura, saldo_eur in zip(LEITURAS, SO_SALDO_EUR[p["nome"]]):
                    conn.execute(
                        """INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent, data_leitura)
                           VALUES (?, ?, ?, 0, ?)""",
                        (p["id"], checkin.mes_de(leitura), saldo_eur * 100, leitura.isoformat()),
                    )

        for ordem, (nome, perimetro, textos) in enumerate(INDICES, start=1):
            cur = conn.execute("INSERT INTO indices (nome, perimetro, ordem) VALUES (?, ?, ?)", (nome, perimetro, ordem * 10))
            indices.gravar_valores_varios(conn, cur.lastrowid, {
                checkin.mes_de(leitura): indices.valor_de_texto(t) for leitura, t in zip(LEITURAS, textos)
            })

        nome, data_sub, unidades, vu = AFORRO
        pid = conn.execute("SELECT id FROM plataformas WHERE nome = ?", (nome,)).fetchone()[0]
        conn.execute(
            """INSERT INTO subscricoes_aforro (plataforma_id, serie, data_subscricao, unidades, valor_unitario, data_valor)
               VALUES (?, 'E', ?, ?, ?, ?)""",
            (pid, data_sub.isoformat(), unidades, aforro.vu_de_texto(vu), LEITURAS[-1].isoformat()),
        )
    aforro.definir_taxa(conn, aforro.taxa_de_texto(AFORRO_TAXA_BASE, aforro.SERIES["E"]), LEITURAS[-1])
    carregar_extrato(conn)


def main() -> int:
    em_falta = [v for v in ("PWM_DB", "PWM_BACKUP") if not os.environ.get(v)]
    if em_falta:
        print(
            f"Recusado: defina {' e '.join(em_falta)} para uma base e uma pasta de cópias de demonstração à parte, "
            "para não misturar com os dados reais.\n"
            '  $env:PWM_DB = "$env:LOCALAPPDATA\\pwm\\demo.db"\n'
            '  $env:PWM_BACKUP = "$env:LOCALAPPDATA\\pwm\\demo-backup"'
        )
        return 1
    conn = db.connect()
    try:
        db.init_db(conn)
        if conn.execute("SELECT COUNT(*) FROM plataformas").fetchone()[0]:
            print(f"Recusado: {db.caminho_por_defeito()} já tem plataformas. A demonstração só carrega numa base vazia.")
            return 1
        carregar(conn)
    finally:
        conn.close()
    print(f"Demonstração carregada em {db.caminho_por_defeito()}")
    print("Abra a aplicação nesta mesma janela: python -m uvicorn app.main:app")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
