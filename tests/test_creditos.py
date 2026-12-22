"""Simulação dos créditos (app/creditos.py). Valores fictícios."""
import pytest

from app import creditos as cr
from app import db


def _credito(tan=3600, fim="2056-11", divida=10000000, indexado=True, mes="2026-12"):
    return cr.Credito(1, "Exemplo", mes, divida, 0, cr.Condicoes(tan, fim, indexado))


@pytest.mark.parametrize("divida,tan,n,esperado", [
    (10000, 12000, 2, 5075),  # 100 × 1 % ÷ (1 − 1,01^−2) = 50,751
    (10000000, 12000, 12, 888488),
    (120000, 0, 12, 10000),  # sem juros: a dívida a dividir pelos meses
    (10000, 12000, 1, 10100), (0, 3000, 10, 0),
])
def test_prestacao(divida, tan, n, esperado):
    assert cr.prestacao(divida, tan, n) == esperado


def test_plano_de_pagamentos():
    assert cr.pagar(10000, 12000, 5075, 2) == (2, 150)  # 1,00 + 0,50
    assert cr.pagar(0, 12000, 5075, 2) == (0, 0)
    c = _credito()
    n, juros = cr.pagar(c.divida_cent, 3600, c.prestacao_cent, c.n)
    assert c.n == n == 360
    assert abs(juros - (c.prestacao_cent * 360 - c.divida_cent)) < 400  # só o arredondamento das prestações


def test_choques():
    c = _credito()
    assert c.com_choque(-1000) < c.prestacao_cent < c.com_choque(1000) < c.com_choque(2000)
    assert c.com_choque(1000) == cr.prestacao(10000000, 4600, 360)
    assert _credito(tan=500).com_choque(-1000) == cr.prestacao(10000000, 0, 360)  # nunca abaixo de 0 %
    fixo = _credito(indexado=False)
    assert fixo.com_choque(3000) == fixo.prestacao_cent


def test_amortizar():
    c = _credito()
    a = cr.amortizar(c, 1000000, 50)
    assert a.comissao_cent == 5000  # 0,5 % de 10.000 €
    assert a.manter_prazo.n == 360 and abs(a.manter_prazo.prestacao_cent * 10 - c.prestacao_cent * 9) <= 10
    assert a.manter_prestacao.prestacao_cent == c.prestacao_cent and a.manter_prestacao.n < 360
    assert a.manter_prestacao.juros_poupados_cent > a.manter_prazo.juros_poupados_cent > 0
    assert a.manter_prazo.liquido_cent(a.comissao_cent) == a.manter_prazo.juros_poupados_cent - 5000
    tudo = cr.amortizar(c, c.divida_cent, 0)
    for o in (tudo.manter_prazo, tudo.manter_prestacao):
        assert (o.prestacao_cent, o.n, o.juros_cent, o.juros_poupados_cent) == (0, 0, 0, tudo.atual.juros_cent)
    for mau in (0, -1, c.divida_cent + 1):
        with pytest.raises(ValueError):
            cr.amortizar(c, mau, 0)


@pytest.mark.parametrize("texto,tan", [("3,412", 3412), ("3.412", 3412), ("3", 3000), ("0", 0), ("2,85 %", 2850)])
def test_taxa(texto, tan):
    assert cr.tan_de_texto(texto) == tan and cr.tan_de_texto(cr.tan_para_texto(tan)) == tan


@pytest.mark.parametrize("mau", ["", "abc", "30,001", "-1", "3,4125"])
def test_taxa_invalida(mau):
    with pytest.raises(ValueError):
        cr.tan_de_texto(mau)


def test_validar():
    c, erros = cr.validar({"tan": "3,412", "fim": "2050-01", "indexado": "1"}, "2026-12")
    assert c == cr.Condicoes(3412, "2050-01", True) and not erros
    assert not cr.validar({"tan": "3", "fim": "2026-12"}, "2026-12")[0].indexado  # última prestação este mês
    for fim in ("2026-11", "2080-01", "", "2050-13", "x"):
        assert "fim" in cr.validar({"tan": "3", "fim": fim}, "2026-12")[1]


def test_listar_so_creditos_ativos_com_registo():
    conn = db.connect(":memory:")
    db.init_db(conn)
    conn.executescript("""
        INSERT INTO plataformas (id, nome, categoria, titular, ativa) VALUES (1, 'Casa Exemplo', 'credito', 'A', 1),
            (2, 'Sem registo', 'credito', 'A', 1), (3, 'Antigo', 'credito', 'A', 0), (4, 'Conta', 'conta_corrente', 'A', 1);
        INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent) VALUES
            (1, '2026-11', -10040000, 50000), (1, '2026-12', -10000000, 50000), (3, '2026-12', -100, 0), (4, '2026-12', 1, 0);
        """)
    (c,) = cr.listar(conn)
    assert (c.nome, c.divida_cent, c.registada_cent, c.mes, c.simulavel) == ("Casa Exemplo", 10000000, 50000, "2026-12", False)
    cr.definir(conn, 1, cr.Condicoes(3412, "2050-01", True))
    cr.definir(conn, 1, cr.Condicoes(3000, "2050-02", False))
    (c,) = cr.listar(conn)
    assert c.simulavel and c.condicoes == cr.Condicoes(3000, "2050-02", False) and c.comissao_maxima == 200
    conn.close()
