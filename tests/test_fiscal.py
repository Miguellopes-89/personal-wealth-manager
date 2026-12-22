"""Visão fiscal (v9): custo de aquisição, ganho e imposto latente. Valores fictícios."""
from datetime import date

import pytest

from app import db, fiscal


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    c.executescript(
        """
        INSERT INTO plataformas (id, nome, categoria, titular, calcula_ganho, ordem) VALUES
            (1, 'Corretora Exemplo', 'investimento', 'Rui', 1, 1),
            (2, 'Reforma Exemplo', 'reforma', 'Ana', 1, 2),
            (3, 'Conta Exemplo', 'conta_corrente', 'Ana', 0, 3),
            (4, 'Crédito Exemplo', 'credito', 'Ana', 1, 4);
        INSERT INTO registos_mensais VALUES
            (1, '2026-10', 100000, 0, '2026-10-01'),
            (1, '2026-11', 110000, 5000, '2026-11-01'),
            (1, '2026-12', 120000, 5000, '2026-12-01'),
            (2, '2026-12', 300000, 0, '2026-12-01'),
            (3, '2026-12', 50000, 0, '2026-12-01'),
            (4, '2026-12', -1000000, 0, '2026-12-01');
        """
    )
    c.commit()
    yield c
    c.close()


def test_sem_dados_lista_as_plataformas_com_ganho(conn):
    r = fiscal.resumo(conn)
    assert r.linhas == () and r.sem_dados == ((1, "Corretora Exemplo"), (2, "Reforma Exemplo"))  # sem conta nem crédito
    assert r.imposto_cent == 0


def test_custo_mais_aportes_posteriores_e_imposto(conn):
    fiscal.definir(conn, 1, 90000, date(2026, 10, 1), 2800)  # custo lido no dia da leitura de outubro
    linha = fiscal.resumo(conn).linhas[0]
    assert linha.aportes_depois_cent == 10000  # novembro e dezembro; o de outubro já está no custo (mesmo dia)
    assert linha.custo_cent == 100000 and linha.ganho_cent == 20000
    assert linha.imposto_cent == 5600 and linha.diferenca_taxa_geral_cent == 0 and not linha.a_atualizar


def test_taxa_mais_baixa_mostra_a_diferenca(conn):
    fiscal.definir(conn, 2, 250000, date(2026, 12, 1), 800)
    linha = fiscal.resumo(conn).linhas[0]
    assert linha.ganho_cent == 50000 and linha.imposto_cent == 4000
    assert linha.diferenca_taxa_geral_cent == 14000 - 4000


def test_perda_nao_da_imposto(conn):
    fiscal.definir(conn, 1, 200000, date(2026, 12, 1), 2800)
    r = fiscal.resumo(conn)
    assert r.linhas[0].ganho_cent == -80000 and r.imposto_cent == 0 and r.diferenca_taxa_geral_cent == 0


def test_arredondamento_ao_centimo():
    linha = fiscal.LinhaFiscal(1, "x", 1003, 1000, date(2026, 1, 1), 2800, 0, False)
    assert linha.imposto_cent == 1  # 3 × 28 % = 0,84 cêntimos -> 1
    linha = fiscal.LinhaFiscal(1, "x", 1001, 1000, date(2026, 1, 1), 2800, 0, False)
    assert linha.imposto_cent == 0  # 0,28 cêntimos -> 0


def test_levantamento_depois_da_data_marca_a_atualizar(conn):
    conn.execute("UPDATE registos_mensais SET aporte_cent = -20000 WHERE plataforma_id = 1 AND mes = '2026-12'")
    conn.commit()
    fiscal.definir(conn, 1, 90000, date(2026, 10, 15), 2800)
    linha = fiscal.resumo(conn).linhas[0]
    assert linha.a_atualizar and linha.aportes_depois_cent == 5000 - 20000


def test_registo_sem_data_de_leitura_conta_pelo_mes(conn):
    conn.execute("UPDATE registos_mensais SET data_leitura = NULL WHERE plataforma_id = 1")
    conn.commit()
    fiscal.definir(conn, 1, 90000, date(2026, 10, 20), 2800)
    assert fiscal.resumo(conn).linhas[0].aportes_depois_cent == 10000  # novembro e dezembro


def test_validar():
    hoje = date(2026, 12, 7)
    dados, erros = fiscal.validar({"custo": "1.234,56", "data_custo": "2026-12-01", "taxa": "28"}, hoje)
    assert erros == {} and dados == {"custo_cent": 123456, "data_custo": date(2026, 12, 1), "taxa": 2800,
                                     "detido_desde": None}
    _, erros = fiscal.validar({"custo": "-1", "data_custo": "2026-12-08", "taxa": "101"}, hoje)
    assert set(erros) == {"custo", "data_custo", "taxa"}
    _, erros = fiscal.validar({"custo": "abc", "data_custo": "ontem", "taxa": ""}, hoje)
    assert set(erros) == {"custo", "data_custo", "taxa"}


def test_definir_substitui_e_apagar(conn):
    fiscal.definir(conn, 1, 90000, date(2026, 10, 1), 2800)
    fiscal.definir(conn, 1, 95000, date(2026, 11, 1), 2800)
    assert fiscal.obter(conn, 1) == fiscal.DadosFiscais(1, 95000, date(2026, 11, 1), 2800)
    fiscal.apagar(conn, 1)
    assert fiscal.obter(conn, 1) is None


@pytest.mark.parametrize("sql", [
    "INSERT INTO fiscal_plataforma VALUES (1, -1, '2026-12-01', 2800, NULL)",
    "INSERT INTO fiscal_plataforma VALUES (1, 100, '2026-02-30', 2800, NULL)",
    "INSERT INTO fiscal_plataforma VALUES (1, 100, '2026-12-01', 10001, NULL)",
    "INSERT INTO fiscal_plataforma VALUES (1, 100, '2026-12-01', 2800, '2024-02-30')",
    "INSERT INTO fiscal_plataforma VALUES (99, 100, '2026-12-01', 2800, NULL)",
])
def test_tabela_valida_os_dados(conn, sql):
    with pytest.raises(Exception):
        conn.execute(sql)


def test_data_do_custo_entre_leituras_avisa(conn):
    fiscal.definir(conn, 1, 95000, date(2026, 11, 15), 2800)
    assert fiscal.resumo(conn).linhas[0].leitura_anterior == date(2026, 11, 1)
    fiscal.definir(conn, 1, 95000, date(2026, 11, 1), 2800)  # a data de uma leitura
    assert fiscal.resumo(conn).linhas[0].leitura_anterior is None
    fiscal.definir(conn, 1, 95000, date(2026, 9, 15), 2800)  # antes da primeira leitura: nada a comparar
    assert fiscal.resumo(conn).linhas[0].leitura_anterior is None


# --- tempo de detenção (v12) --------------------------------------------------------------------------------------

HOJE = date(2026, 12, 22)


def test_sem_data_de_compra_a_taxa_e_fixa(conn):
    fiscal.definir(conn, 1, 90000, date(2026, 10, 1), 2800)
    linha = fiscal.resumo(conn, date(2040, 1, 1)).linhas[0]
    assert linha.detencao is None and linha.imposto_cent == 5600


def test_ganho_dividido_por_compras(conn):
    fiscal.definir(conn, 1, 90000, date(2026, 10, 1), 2800, date(2023, 6, 1))
    assert fiscal.obter(conn, 1).detido_desde == date(2023, 6, 1)
    linha = fiscal.resumo(conn, HOJE).linhas[0]
    # 1000 € -> 1100/1050 e depois 1200/1150: 1.093,17 € (ganho 193,17); as duas compras de 50 € ganham o resto (6,83)
    assert [(t, g) for _, t, g, _ in linha.detencao.linhas] == [(2800, 683), (2520, 19317), (2240, 0), (1960, 0)]
    assert sum(linha.detencao.ganhos) == linha.ganho_cent == 20000
    assert linha.imposto_cent == 5059  # (6,83 + 193,17 × 90 %) × 28 %
    assert [i for *_, i in linha.detencao.linhas] == [5600, 5040, 4480, 3920]
    dia, ganho, taxa = linha.detencao.proxima_texto
    assert (dia, taxa) == (date(2028, 6, 1), 2240) and ganho == 19317


@pytest.mark.parametrize("hoje,imposto", [
    (date(2026, 6, 1), 1400), (date(2026, 6, 2), 1260),  # "superior a 2 anos": só no dia seguinte
    (date(2029, 5, 31), 1260), (date(2029, 6, 1), 1120), (date(2032, 5, 31), 1120), (date(2032, 6, 1), 980),
])
def test_limites_dos_escaloes(conn, hoje, imposto):
    fiscal.definir(conn, 1, 115000, date(2026, 12, 1), 2800, date(2024, 6, 1))  # ganho de 50 €, uma só compra
    linha = fiscal.resumo(conn, hoje).linhas[0]
    assert linha.ganho_cent == 5000 and linha.imposto_cent == imposto
    assert (linha.detencao.proxima is None) == (hoje >= date(2032, 6, 1))


def test_compra_a_29_de_fevereiro(conn):
    fiscal.definir(conn, 1, 115000, date(2026, 12, 1), 2800, date(2024, 2, 29))
    assert fiscal.resumo(conn, date(2026, 3, 1)).linhas[0].detencao.proxima[0] == date(2026, 3, 2)


def test_levantamento_nao_se_estima(conn):
    conn.execute("UPDATE registos_mensais SET aporte_cent = -1000 WHERE plataforma_id = 1 AND mes = '2026-12'")
    fiscal.definir(conn, 1, 90000, date(2026, 10, 1), 2800, date(2020, 1, 1))
    linha = fiscal.resumo(conn, HOJE).linhas[0]
    assert linha.detencao is None and linha.detido_desde and linha.imposto_cent == round(linha.ganho_cent * 0.28)


def test_perda_por_detencao_nao_da_imposto(conn):
    fiscal.definir(conn, 1, 200000, date(2026, 12, 1), 2800, date(2020, 1, 1))
    linha = fiscal.resumo(conn, HOJE).linhas[0]
    assert linha.ganho_cent == -80000 and linha.imposto_cent == 0


def test_validar_data_de_compra():
    base = {"custo": "100", "data_custo": "2026-12-01", "taxa": "28"}
    assert fiscal.validar(base, HOJE)[0]["detido_desde"] is None
    dados, erros = fiscal.validar({**base, "detido_desde": "2024-01-05"}, HOJE)
    assert dados["detido_desde"] == date(2024, 1, 5) and not erros
    assert "detido_desde" in fiscal.validar({**base, "detido_desde": "2026-12-02"}, HOJE)[1]
    assert "detido_desde" in fiscal.validar({**base, "detido_desde": "x"}, HOJE)[1]
