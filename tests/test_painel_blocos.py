"""Blocos do painel redesenhado (app/painel_blocos.py e a variação por conta em dashboard.Cartao). Valores fictícios."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import dashboard, db, painel_blocos, planos
from app.main import app

HOJE = date(2026, 3, 10)


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    yield c
    c.close()


def _plat(conn, nome, categoria="investimento", plano=0, ganho=1):
    return conn.execute(
        "INSERT INTO plataformas (nome, categoria, titular, plano_mensal_cent, calcula_ganho) VALUES (?, ?, 'Ana', ?, ?)",
        (nome, categoria, plano, ganho),
    ).lastrowid


def _reg(conn, pid, mes, saldo, aporte=0, data=None):
    conn.execute(
        "INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent, data_leitura) VALUES (?, ?, ?, ?, ?)",
        (pid, mes, saldo, aporte, data),
    )


def _indice(conn, nome, perimetro, valores):
    iid = conn.execute("INSERT INTO indices (nome, perimetro) VALUES (?, ?)", (nome, perimetro)).lastrowid
    conn.executemany("INSERT INTO valores_indice (indice_id, mes, valor) VALUES (?, ?, ?)",
                     [(iid, m, v) for m, v in valores.items()])


def _painel(conn, hoje=HOJE):
    return dashboard.construir_painel(conn, hoje)


# --- Destaque -------------------------------------------------------------------------------------------------------

def test_destaque_divide_a_variacao_em_dinheiro_novo_e_rendimento(conn):
    corretora, conta = _plat(conn, "Corretora A"), _plat(conn, "Conta", "conta_corrente", ganho=0)
    _reg(conn, corretora, "2026-01", 100000); _reg(conn, conta, "2026-01", 50000)
    _reg(conn, corretora, "2026-02", 106000, aporte=5000)  # ganho 1.000
    _reg(conn, conta, "2026-02", 47000)  # -30,00: saiu para o aporte
    d = painel_blocos.destaque(_painel(conn))
    assert d.patrimonio_cent == 153000
    assert d.variacao_cent == 3000
    assert d.variacao_pct == pytest.approx(2.0)
    assert (d.novo_cent, d.rendimento_cent, d.outros_cent) == (2000, 1000, 0)
    assert d.novo_cent + d.rendimento_cent + d.outros_cent == d.variacao_cent


def test_destaque_no_primeiro_mes_nao_tem_variacao(conn):
    _reg(conn, _plat(conn, "A"), "2026-01", 1000)
    d = painel_blocos.destaque(_painel(conn))
    assert d.variacao_cent is None and d.novo_cent is None and d.ano_cent is None and d.ano_desde is None


def test_variacao_no_ano_parte_do_checkin_de_janeiro(conn):
    a = _plat(conn, "A")
    _reg(conn, a, "2025-11", 90000); _reg(conn, a, "2025-12", 100000)
    _reg(conn, a, "2026-01", 104000); _reg(conn, a, "2026-02", 110000)
    d = painel_blocos.destaque(_painel(conn))
    assert (d.ano_cent, d.ano_desde) == (6000, "2026-01")


def test_variacao_no_ano_em_janeiro_nao_aparece_nem_soma_plataformas_novas(conn):
    a, casa = _plat(conn, "A"), _plat(conn, "Casa", "imovel", ganho=0)
    _reg(conn, a, "2025-12", 100000); _reg(conn, a, "2026-01", 104000); _reg(conn, casa, "2026-01", 5000000)
    d = painel_blocos.destaque(_painel(conn))
    assert d.variacao_cent == 5004000 and d.ano_cent is None and d.ano_desde is None
    _reg(conn, a, "2026-02", 105000); _reg(conn, casa, "2026-02", 5000000)
    d = painel_blocos.destaque(_painel(conn))
    assert (d.ano_cent, d.ano_desde) == (1000, "2026-01")


def test_variacao_no_ano_com_registos_so_deste_ano_parte_do_primeiro_mes(conn):
    a = _plat(conn, "A")
    _reg(conn, a, "2026-01", 100000); _reg(conn, a, "2026-02", 103000)
    d = painel_blocos.destaque(_painel(conn))
    assert (d.ano_cent, d.ano_desde) == (3000, "2026-01")


def test_plataforma_nova_conta_em_outros_e_nao_em_dinheiro_novo(conn):
    a = _plat(conn, "A")
    _reg(conn, a, "2026-01", 100000); _reg(conn, a, "2026-02", 100000)
    _reg(conn, _plat(conn, "Nova"), "2026-02", 40000)
    d = painel_blocos.destaque(_painel(conn))
    assert (d.variacao_cent, d.novo_cent, d.outros_cent) == (40000, 0, 40000)


def test_variacao_pct_sem_patrimonio_anterior_positivo_e_none(conn):
    _reg(conn, _plat(conn, "Crédito", "credito"), "2026-01", -100000)
    a = _plat(conn, "A")
    _reg(conn, a, "2026-02", 5000)
    assert painel_blocos.destaque(_painel(conn)).variacao_pct is None


# --- Variação por conta -----------------------------------------------------------------------------------------------

def test_cartao_tem_a_variacao_do_mes(conn):
    a, b = _plat(conn, "A"), _plat(conn, "B")
    _reg(conn, a, "2026-01", 1000); _reg(conn, a, "2026-02", 1500)
    _reg(conn, b, "2026-02", 700)  # primeiro registo
    painel = _painel(conn)
    variacoes = {c.nome: c.variacao_cent for c in painel.cartoes}
    assert variacoes == {"A": 500, "B": None}


# --- Indicador do índice ----------------------------------------------------------------------------------------------

def test_indicador_prefere_indice_com_perimetro_e_o_ano(conn):
    a = _plat(conn, "Corretora A")
    for mes, saldo in (("2025-12", 100000), ("2026-01", 101000), ("2026-02", 102010)):
        _reg(conn, a, mes, saldo)
    _indice(conn, "Inflação", None, {"2025-12": 1000000, "2026-02": 1010000})
    _indice(conn, "Ações mundo", "investimento", {"2025-12": 1000000, "2026-01": 1010000, "2026-02": 1030000})
    ind = painel_blocos.indicador_indice(_painel(conn))
    assert ind.nome == "Ações mundo" and ind.periodo == "Este ano"
    assert ind.resultado.mes_inicio == "2026-01"  # o ano começa em janeiro: dezembro não conta
    assert ind.resultado.carteira_pct == pytest.approx(1.0)


def test_indicador_usa_desde_o_inicio_quando_o_ano_nao_tem_dados(conn):
    a = _plat(conn, "Corretora A")
    _reg(conn, a, "2025-11", 100000); _reg(conn, a, "2025-12", 102000); _reg(conn, a, "2026-01", 102000)
    _indice(conn, "Ações mundo", "investimento", {"2025-11": 1000000, "2025-12": 1010000})
    ind = painel_blocos.indicador_indice(_painel(conn))
    assert ind.periodo == "Desde o início" and ind.resultado.carteira_pct == pytest.approx(2.0)


def test_indicador_sem_indices_e_none(conn):
    _reg(conn, _plat(conn, "A"), "2026-01", 1000)
    assert painel_blocos.indicador_indice(_painel(conn)) is None


# --- Precisa de atenção -----------------------------------------------------------------------------------------------

def _textos(itens):
    return [i.texto for i in itens]


def test_tudo_em_dia_so_mostra_o_proximo_check_in(conn):
    _reg(conn, _plat(conn, "Fundo", "emergencia"), "2026-03", 1000)  # classe da categoria: liquidez
    itens = painel_blocos.atencao(conn, _painel(conn), None, HOJE)
    assert [(i.texto, i.href, i.aviso) for i in itens] == [
        ("Próximo check-in a 01/04/2026 (daqui a 22 dias)", "/checkin", False)]


def test_check_in_em_atraso_aparece_primeiro_e_sem_proximo(conn):
    _reg(conn, _plat(conn, "A"), "2026-02", 1000)
    itens = painel_blocos.atencao(conn, _painel(conn), None, HOJE)
    assert itens[0].texto == "Check-in de 03-2026 por fazer" and itens[0].aviso
    assert not any("Próximo check-in" in t for t in _textos(itens))


def test_aportes_em_falta_e_sem_registo_e_ganho_negativo(conn):
    plano, parada, perde = _plat(conn, "Corretora A", plano=5000), _plat(conn, "Conta B"), _plat(conn, "PPR A")
    for pid in (plano, parada, perde):
        _reg(conn, pid, "2026-02", 100000)
    _reg(conn, plano, "2026-03", 102000, aporte=2000)  # 20 de 50
    _reg(conn, perde, "2026-03", 90000)
    itens = painel_blocos.atencao(conn, _painel(conn), None, HOJE)
    textos = _textos(itens)
    assert "1 plataforma sem registo em 03-2026: conta o último saldo" in textos
    assert "Ganho negativo em PPR A em 03-2026: confirma o saldo e o aporte" in textos
    assert "1 aporte abaixo do plano em 03-2026" in textos
    assert next(i for i in itens if "abaixo do plano" in i.texto).href == "/planos#aportes"


def test_credito_com_juros_negativos(conn):
    pid = _plat(conn, "Crédito casa", "credito")
    _reg(conn, pid, "2026-02", -10000000)
    _reg(conn, pid, "2026-03", -9900000, aporte=60000)  # desceu 1.000 € com uma prestação de 600 €
    itens = painel_blocos.atencao(conn, _painel(conn), None, HOJE)
    item = next(i for i in itens if i.texto.startswith("Juros negativos em Crédito casa em 03-2026"))
    assert item.aviso and item.href == "/checkin?mes=2026-03"


def test_desafio_com_semanas_em_falta(conn):
    pid = _plat(conn, "Plataforma P2P", "p2p")
    conn.execute("INSERT INTO planos (plataforma_id, tipo, data_inicio) VALUES (?, ?, '2024-01-01')",
                 (pid, planos.TIPO_DESAFIO_52))
    _reg(conn, pid, "2026-02", 100000, data="2026-01-01")
    _reg(conn, pid, "2026-03", 110000, data="2026-03-01")  # domingos até 01/03 cobertos e não confirmados
    itens = painel_blocos.atencao(conn, _painel(conn), None, HOJE)
    item = next(i for i in itens if i.texto.startswith("Desafio em Plataforma P2P"))
    assert "9 semanas em falta (45,00 €)" in item.texto  # 9 domingos de 04/01 a 01/03: 1 + 2 + ... + 9 and item.href == "/planos#desafio"


def test_movimentos_por_classificar_levam_ao_mes_a_rever(conn):
    _reg(conn, _plat(conn, "A"), "2026-03", 1000)
    imp = conn.execute(
        "INSERT INTO extrato_importacoes (data_geracao, data_min, data_max, linhas_lidas, linhas_novas, importado_em) "
        "VALUES ('2026-03-05', '2026-02-10', '2026-02-11', 2, 2, '2026-03-05 10:00:00')"
    ).lastrowid
    for i, desc in enumerate(("Supermercado", "Farmácia")):
        conn.execute(
            "INSERT INTO extrato_movimentos (importacao_id, data_operacao, data_valor, descricao, montante_cent, "
            "saldo_cent) VALUES (?, '2026-02-1%d', '2026-02-1%d', ?, -1000, %d)" % (i, i, 1000 - i * 1000),
            (imp, desc),
        )
    item = next(i for i in painel_blocos.atencao(conn, _painel(conn), None, HOJE) if "por classificar" in i.texto)
    assert item.texto == "2 movimentos por classificar no extrato"
    assert item.href == "/extrato/revisao?mes=2026-02"


def test_ecra_mostra_nada_pendente_e_os_cinco_blocos(monkeypatch, tmp_path):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "teste.db"))
    with TestClient(app) as cliente:
        c = db.connect()
        a = _plat(c, "Corretora Exemplo")
        _reg(c, a, "2026-01", 100000)
        c.commit()
        c.close()
        r = cliente.get("/")
    assert r.status_code == 200
    for marca in ('aria-label="Património"', 'class="indicadores"', 'id="titulo-contas"', 'id="titulo-alocacao"',
                  'id="titulo-atencao"', 'href="/checkin">Fazer o check-in'):
        assert marca in r.text
    assert "Corretora Exemplo" in r.text
    assert "graf-alocacao" not in r.text  # o donut por categoria saiu: as contas já estão agrupadas


def test_juros_por_confirmar_so_se_ainda_puderem_chegar(conn):
    _reg(conn, _plat(conn, "A"), "2026-03", 1000)
    class Mes:  # só o que `atencao` lê do último mês completo
        mes, mes_seguinte = "2026-02", "2026-03"
        def __init__(self, sem):
            self.creditos_por_confirmar = (type("C", (), {"sem_saldo_inicial": sem, "falta": "2026-03"})(),)
    com = painel_blocos.atencao(conn, _painel(conn), Mes(False), HOJE)
    sem = painel_blocos.atencao(conn, _painel(conn), Mes(True), HOJE)
    assert len(com) == len(sem) + 1
