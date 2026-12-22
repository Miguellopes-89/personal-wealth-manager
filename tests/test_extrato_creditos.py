"""Extrato, fase 5: prestações dos créditos separadas em juros (despesa) e capital (poupança) com o check-in do mês
seguinte (app/extrato_resumo.py). Dados fictícios."""
from fractions import Fraction

import pytest
from fastapi.testclient import TestClient

from app import db, extrato
from app import extrato_resumo as er
from app.extrato import Extrato, Movimento
from app.main import app

PRESTACAO = "Prestação crédito habitação"

# Gerado a 08/12: outubro e novembro completos.
MOVS = [
    ("2026-10-01", "Ordenado Empresa A", 200000, "Salário 1"),
    ("2026-10-03", "Supermercado X", -30000, "Mercearia"),
    ("2026-10-08", "Credito Habitacao Geral (5/480)", -60000, PRESTACAO),
    ("2026-10-10", "Corretora A deposito", -20000, "Corretora A"),
    ("2026-11-01", "Ordenado Empresa A", 200000, "Salário 1"),
    ("2026-11-03", "Supermercado X", -25000, "Mercearia"),
    ("2026-11-08", "Credito Habitacao Geral (6/480)", -60000, PRESTACAO),
]


def _cat(conn, nome):
    return conn.execute("SELECT id FROM extrato_categorias WHERE nome = ?", (nome,)).fetchone()[0]


def _gravar(conn, movs=MOVS, geracao="2026-12-08", saldo=100000):
    lista = []
    for data, desc, montante, _ in movs:
        saldo += montante
        lista.append(Movimento(data, data, desc, montante, saldo))
    extrato.gravar(conn, Extrato(geracao, tuple(lista)))
    with conn:
        for data, desc, montante, cat in movs:
            conn.execute(
                "UPDATE extrato_movimentos SET categoria_id = ?, origem = 'manual' "
                "WHERE data_operacao = ? AND descricao = ? AND montante_cent = ?",
                (_cat(conn, cat), data, desc, montante),
            )


def _plataforma(conn, nome, categoria="credito"):
    with conn:
        return conn.execute("INSERT INTO plataformas (nome, categoria, titular) VALUES (?, ?, 'A')",
                            (nome, categoria)).lastrowid


def _ligar(conn, categoria, plataforma_id):
    with conn:
        conn.execute("UPDATE extrato_categorias SET plataforma_id = ? WHERE nome = ?", (plataforma_id, categoria))


def _registo(conn, pid, mes, divida_cent, aporte_cent):
    """Check-in de um crédito: o capital em dívida guarda-se negativo; o aporte é a prestação."""
    with conn:
        conn.execute("INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent) VALUES (?, ?, ?, ?)",
                     (pid, mes, -divida_cent, aporte_cent))


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    yield c
    c.close()


@pytest.fixture
def credito(conn):
    """Crédito fictício ligado à prestação: dívida de 100.000,00 € em 10-2026."""
    _gravar(conn)
    pid = _plataforma(conn, "Crédito fictício")
    _ligar(conn, PRESTACAO, pid)
    _registo(conn, pid, "2026-10", 10000000, 60000)
    return pid


# --- juros e capital --------------------------------------------------------------------------------------------

def test_sem_check_in_seguinte_a_prestacao_conta_inteira(conn, credito):
    r = er.resumo_mes(conn, "2026-10")
    (c,) = r.creditos
    assert c.nome == "Crédito fictício" and c.prestacao_cent == 60000
    assert c.juros_cent is None and c.falta == "2026-11" and not c.confirmado
    assert r.capital_cent == 0 and r.creditos_por_confirmar == (c,)
    assert r.despesas_cent == 90000 and r.poupanca_cent == 20000
    assert r.taxa_poupanca == Fraction(110000, 200000)


def test_com_check_in_seguinte_separa_juros_e_capital_calculado_a_mao(conn, credito):
    # Dívida passa de 100.000,00 para 99.550,00 com uma prestação de 600,00: capital 450,00, juros 150,00.
    _registo(conn, credito, "2026-11", 9955000, 60000)
    r = er.resumo_mes(conn, "2026-10")
    (c,) = r.creditos
    assert c.confirmado and c.juros_cent == 15000 and c.capital_cent == 45000
    assert r.capital_cent == 45000 and r.juros_cent == 15000
    assert r.despesas_cent == 30000 + 15000
    assert r.poupanca_cent == 20000 + 45000
    assert r.taxa_poupanca == Fraction(200000 - 45000, 200000)
    assert r.taxa_texto == "77,5 %"


def test_capital_nao_perde_centimos(conn, credito):
    _registo(conn, credito, "2026-11", 9955000, 60000)
    r = er.resumo_mes(conn, "2026-10")
    assert r.receitas_cent - r.despesas_cent - r.poupanca_cent + r.internos_cent + r.pendentes_cent == r.total_cent
    assert r.total_cent == sum(m for d, _, m, _ in MOVS if d.startswith("2026-10"))


def test_falta_o_check_in_do_proprio_mes(conn):
    _gravar(conn)
    pid = _plataforma(conn, "Crédito fictício")
    _ligar(conn, PRESTACAO, pid)
    _registo(conn, pid, "2026-11", 9955000, 60000)  # primeiro registo do crédito
    (c,) = er.resumo_mes(conn, "2026-10").creditos
    assert c.juros_cent is None and c.falta == "2026-10" and c.sem_saldo_inicial


def test_credito_sem_registos_depois_do_check_in_do_mes(conn):
    _gravar(conn)
    pid = _plataforma(conn, "Crédito fictício")
    _ligar(conn, PRESTACAO, pid)
    assert not er.resumo_mes(conn, "2026-10").creditos[0].sem_saldo_inicial  # check-in de outubro ainda por fazer
    outra = _plataforma(conn, "Conta fictícia", "conta_corrente")
    _registo(conn, outra, "2026-10", 100000, 0)  # feito sem o crédito: os juros de outubro já não se sabem
    assert er.resumo_mes(conn, "2026-10").creditos[0].sem_saldo_inicial


def test_credito_com_saldo_inicial_espera_pelo_check_in(conn, credito):
    (c,) = er.resumo_mes(conn, "2026-10").creditos
    assert not c.sem_saldo_inicial


def test_juros_maiores_do_que_a_prestacao_avisam(conn, credito):
    _registo(conn, credito, "2026-11", 10010000, 60000)  # dívida subiu: juros 700,00 > 600,00
    r = er.resumo_mes(conn, "2026-10")
    (c,) = r.creditos
    assert c.juros_cent == 70000 and not c.confirmado and "maiores do que a prestação" in c.aviso
    assert r.capital_cent == 0 and r.despesas_cent == 90000


def test_juros_negativos_avisam(conn, credito):
    _registo(conn, credito, "2026-11", 9930000, 60000)  # desceu 700,00 com prestação de 600,00
    (c,) = er.resumo_mes(conn, "2026-10").creditos
    assert c.juros_cent == -10000 and not c.confirmado and "negativos" in c.aviso


def test_credito_a_zero_por_cento_e_todo_capital(conn, credito):
    _registo(conn, credito, "2026-11", 9940000, 60000)
    r = er.resumo_mes(conn, "2026-10")
    assert r.juros_cent == 0 and r.capital_cent == 60000 and r.despesas_cent == 30000
    d = er.despesa_por_categoria(conn, "2026-10")
    linha = next(l for l in d.categorias if l.nome == PRESTACAO)
    assert linha.mes_cent == 0 and linha.capital_cent == 60000 and len(linha.movimentos) == 1


def test_categoria_ligada_a_plataforma_que_nao_e_credito_nao_separa(conn):
    _gravar(conn)
    pid = _plataforma(conn, "Conta fictícia", "conta_corrente")
    _ligar(conn, PRESTACAO, pid)
    _registo(conn, pid, "2026-10", 0, 0)
    _registo(conn, pid, "2026-11", 0, 0)
    r = er.resumo_mes(conn, "2026-10")
    assert r.creditos == () and r.despesas_cent == 90000


def test_despesa_por_categoria_mostra_so_os_juros(conn, credito):
    _registo(conn, credito, "2026-11", 9955000, 60000)
    _registo(conn, credito, "2026-12", 9910000, 60000)  # novembro: capital 450,00, juros 150,00
    d = er.despesa_por_categoria(conn, "2026-11")
    linha = next(l for l in d.categorias if l.nome == PRESTACAO)
    assert (linha.mes_cent, linha.anterior_cent, linha.capital_cent) == (15000, 15000, 45000)
    assert linha.movimentos[0].montante_cent == -60000  # o movimento mostra-se como saiu da conta
    assert d.total.mes_cent == sum(l.mes_cent for l in d.categorias) == er.resumo_mes(conn, "2026-11").despesas_cent
    assert d.total.capital_cent == 45000


def test_duas_categorias_no_mesmo_credito_repartem_o_capital(conn):
    movs = MOVS[:3] + [("2026-10-09", "Seguro do credito", -20000, "Seguro multifunções")]
    _gravar(conn, movs)
    pid = _plataforma(conn, "Crédito fictício")
    _ligar(conn, PRESTACAO, pid)
    _ligar(conn, "Seguro multifunções", pid)
    _registo(conn, pid, "2026-10", 10000000, 80000)
    _registo(conn, pid, "2026-11", 9950000, 80000)  # 80.000 de prestação, capital 50.000, juros 30.000
    (c,) = er.resumo_mes(conn, "2026-10").creditos
    assert c.prestacao_cent == 80000 and c.capital_cent == 50000
    partes = c.capital_por_categoria()
    assert sum(partes.values()) == 50000
    assert partes[_cat(conn, PRESTACAO)] == 37500 and partes[_cat(conn, "Seguro multifunções")] == 12500


def test_evolucao_separa_o_capital(conn, credito):
    _registo(conn, credito, "2026-11", 9955000, 60000)
    out, nov = er.evolucao(conn)
    assert out.capital_cent == 45000 and out.despesas_cent == 45000
    assert nov.capital_cent == 0 and nov.despesas_cent == 85000  # sem check-in de 12-2026
    g = er.dados_grafico([out, nov])
    assert g["poupanca_cent"] == [65000, 0]


# --- ecrã -------------------------------------------------------------------------------------------------------

@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "teste.db"))
    with TestClient(app) as c:
        yield c


def test_ecra_mostra_juros_por_confirmar_e_depois_os_valores(cliente):
    conn = db.connect()
    try:
        _gravar(conn)
        pid = _plataforma(conn, "Crédito fictício")
        _ligar(conn, PRESTACAO, pid)
        _registo(conn, pid, "2026-10", 10000000, 60000)
    finally:
        conn.close()
    r = cliente.get("/extrato?mes=2026-10")
    assert "Juros por confirmar no check-in de 11-2026" in r.text
    assert "a parte de capital amortizado ainda não é separada" not in r.text

    conn = db.connect()
    try:
        _registo(conn, pid, "2026-11", 9955000, 60000)
    finally:
        conn.close()
    r = cliente.get("/extrato?mes=2026-10")
    assert "Juros por confirmar" not in r.text
    assert "150,00 €" in r.text and "450,00 €" in r.text and "77,5 %" in r.text
    assert "passaram para a poupança" in r.text
