"""Extrato, fase 4: resumo do mês, despesa por categoria e evolução (app/extrato_resumo.py). Dados fictícios."""
from fractions import Fraction

import pytest
from fastapi.testclient import TestClient

from app import db, extrato
from app import extrato_resumo as er
from app.extrato import Extrato, Movimento
from app.main import app

# (data, descrição, montante_cent, categoria ou None = por classificar). Gerado a 08/12: outubro e novembro
# completos, dezembro parcial.
MOVS = [
    ("2026-10-01", "Ordenado Empresa A", 200000, "Salário 1"),
    ("2026-10-03", "Supermercado X", -30000, "Mercearia"),
    ("2026-10-05", "Eletricidade Y", -5000, "Luz"),
    ("2026-10-10", "Corretora A deposito", -50000, "Corretora A"),
    ("2026-10-12", "Deposito Local Z", 10000, "Despesas a reembolsar"),
    ("2026-10-13", "Ap Fees 001", -10150, "Despesas a reembolsar"),
    ("2026-10-20", "Compra desconhecida", -1234, None),
    ("2026-11-01", "Ordenado Empresa A", 200000, "Salário 1"),
    ("2026-11-03", "Supermercado X", -40000, "Mercearia"),
    ("2026-11-04", "Supermercado X estorno", 1000, "Mercearia"),
    ("2026-11-06", "Restaurante W", -6000, "Restaurantes e cafés"),
    ("2026-11-10", "Corretora A deposito", -50000, "Corretora A"),
    ("2026-12-02", "Supermercado X", -2000, "Mercearia"),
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
            if cat:
                conn.execute(
                    "UPDATE extrato_movimentos SET categoria_id = ?, origem = 'manual' "
                    "WHERE data_operacao = ? AND descricao = ? AND montante_cent = ?",
                    (_cat(conn, cat), data, desc, montante),
                )


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    yield c
    c.close()


@pytest.fixture
def com_dados(conn):
    _gravar(conn)
    return conn


# --- auxiliares -------------------------------------------------------------------------------------------------

def test_ultimo_dia_e_mes_anterior():
    assert er.ultimo_dia("2028-02") == "2028-02-29"
    assert er.ultimo_dia("2026-12") == "2026-12-31"
    assert er.mes_anterior("2027-01") == "2026-12"
    with pytest.raises(ValueError):
        er.ultimo_dia("2026-13")


def test_arredondar_metades_para_longe_do_zero():
    assert er.arredondar(Fraction(5, 2)) == 3
    assert er.arredondar(Fraction(-5, 2)) == -3
    assert er.arredondar(Fraction(301, 3)) == 100
    assert er.arredondar(Fraction(0)) == 0


def test_percentagem_texto():
    assert er.percentagem_texto(Fraction(33, 40)) == "82,5 %"
    assert er.percentagem_texto(Fraction(-1, 8)) == "−12,5 %"
    assert er.percentagem_texto(Fraction(1, 3)) == "33,3 %"
    assert er.percentagem_texto(Fraction(2, 3)) == "66,7 %"
    assert er.percentagem_texto(None) == "—"


# --- meses completos --------------------------------------------------------------------------------------------

def test_mes_completo_so_com_extrato_gerado_depois_do_fim(conn):
    _gravar(conn, MOVS[:7] + MOVS[7:12], geracao="2026-11-30")
    assert er.meses_completos(conn) == {"2026-10"}  # gerado no último dia: novembro ainda não acabou
    _gravar(conn, MOVS, geracao="2026-12-01")
    assert er.meses_completos(conn) == {"2026-10", "2026-11"}


def test_sem_movimentos(conn):
    assert er.meses(conn) == []
    assert er.mes_por_defeito(conn) is None
    assert er.evolucao(conn) == []
    r = er.resumo_mes(conn, "2026-10")
    assert r.movimentos == 0 and r.taxa_poupanca is None


def test_mes_por_defeito_e_o_ultimo_completo(com_dados):
    assert er.mes_por_defeito(com_dados) == "2026-11"


def test_mes_por_defeito_sem_completos_e_o_mais_recente(conn):
    _gravar(conn, MOVS[:7], geracao="2026-10-25")
    assert er.mes_por_defeito(conn) == "2026-10"


# --- resumo do mês ----------------------------------------------------------------------------------------------

def test_resumo_de_outubro_calculado_a_mao(com_dados):
    r = er.resumo_mes(com_dados, "2026-10")
    assert r.completo
    assert r.movimentos == 7
    assert r.receitas_cent == 200000
    assert r.despesas_cent == 35000
    assert r.poupanca_cent == 50000
    assert r.internos_cent == -150  # D1: depósito 100,00 e entrega 101,50
    assert (r.pendentes, r.pendentes_cent) == (1, -1234)
    assert r.sobra_cent == 165000
    assert r.taxa_poupanca == Fraction(165000, 200000)
    assert r.taxa_texto == "82,5 %"
    assert [(i.grupo, i.nome, i.liquido_cent) for i in r.internos] == [
        ("Trabalho", "Despesas a reembolsar", -150)]


def test_nenhum_centimo_perdido(com_dados):
    """Receitas − despesas − poupança + internos + pendentes = soma dos montantes do mês (= variação do saldo)."""
    for mes in er.meses(com_dados):
        r = er.resumo_mes(com_dados, mes)
        soma = com_dados.execute(
            "SELECT SUM(montante_cent) FROM extrato_movimentos WHERE data_operacao LIKE ? || '-%'", (mes,)
        ).fetchone()[0]
        assert r.total_cent == soma
        assert r.receitas_cent - r.despesas_cent - r.poupanca_cent + r.internos_cent + r.pendentes_cent == soma


def test_estorno_abate_a_despesa(com_dados):
    r = er.resumo_mes(com_dados, "2026-11")
    assert r.despesas_cent == 40000 - 1000 + 6000
    assert r.taxa_texto == "77,5 %"


def test_mes_sem_receitas_nao_tem_taxa(com_dados):
    r = er.resumo_mes(com_dados, "2026-12")
    assert not r.completo
    assert r.receitas_cent == 0 and r.despesas_cent == 2000
    assert r.taxa_poupanca is None and r.taxa_texto == "—"


def test_despesas_maiores_que_receitas_dao_taxa_negativa(conn):
    _gravar(conn, [("2026-10-01", "Ordenado", 100000, "Salário 1"), ("2026-10-02", "Obras", -112500, "Manutenção/obras")])
    assert er.resumo_mes(conn, "2026-10").taxa_texto == "−12,5 %"


def test_evolucao(com_dados):
    lista = er.evolucao(com_dados)
    assert [(r.mes, r.completo, r.receitas_cent, r.despesas_cent, r.poupanca_cent) for r in lista] == [
        ("2026-10", True, 200000, 35000, 50000),
        ("2026-11", True, 200000, 45000, 50000),
        ("2026-12", False, 0, 2000, 0),
    ]
    g = er.dados_grafico(lista)
    assert g["meses"] == ["2026-10", "2026-11", "2026-12"]
    assert g["despesas_cent"] == [35000, 45000, 2000]
    assert g["completo"] == [True, True, False]


# --- despesa por categoria --------------------------------------------------------------------------------------

def _linhas(d):
    return {c.nome: (c.mes_cent, c.anterior_cent, c.media_cent, c.diferenca_cent) for c in d.categorias}


def test_despesa_por_categoria_lista_simples_ordenada(com_dados):
    d = er.despesa_por_categoria(com_dados, "2026-12")
    assert d.anterior == "2026-11"
    assert d.meses_media == ("2026-10", "2026-11")
    assert not d.mostra_media  # só 2 meses completos: a média repetiria o mês anterior
    assert _linhas(d) == {
        "Mercearia": (2000, 39000, 34500, -37000),
        "Restaurantes e cafés": (0, 6000, 3000, -6000),  # um mês sem despesa conta como zero na média
        "Luz": (0, 0, 2500, 0),
    }
    # Sem linhas de grupo; da que gastou mais no mês para a que gastou menos (empate: o mês anterior).
    assert [c.nome for c in d.categorias] == ["Mercearia", "Restaurantes e cafés", "Luz"]
    assert (d.total.mes_cent, d.total.anterior_cent, d.total.media_cent) == (2000, 45000, 40000)


def test_cada_categoria_traz_os_movimentos_do_mes(com_dados):
    d = er.despesa_por_categoria(com_dados, "2026-11")
    mercearia = next(c for c in d.categorias if c.nome == "Mercearia")
    assert [(m.data, m.descricao, m.montante_cent) for m in mercearia.movimentos] == [
        ("2026-11-03", "Supermercado X", -40000),
        ("2026-11-04", "Supermercado X estorno", 1000),
    ]
    assert -sum(m.montante_cent for m in mercearia.movimentos) == mercearia.mes_cent
    luz = next(c for c in d.categorias if c.nome == "Luz")
    assert luz.mes_cent == 0 and luz.movimentos == ()  # só gastou no mês anterior


def test_media_aparece_com_tres_meses_completos(conn):
    movs = [(f"2026-{m:02d}-05", "Supermercado X", -1000 * m, "Mercearia") for m in range(1, 5)]
    _gravar(conn, movs, geracao="2026-05-02")
    assert not er.despesa_por_categoria(conn, "2026-03").mostra_media  # 2 meses antes
    d = er.despesa_por_categoria(conn, "2026-04")
    assert d.mostra_media and d.meses_media == ("2026-01", "2026-02", "2026-03")
    assert _linhas(d)["Mercearia"] == (4000, 3000, 2000, 1000)  # diferença contra o mês anterior


def test_media_so_com_meses_completos_antes_do_mes(com_dados):
    d = er.despesa_por_categoria(com_dados, "2026-11")
    assert d.meses_media == ("2026-10",)
    assert _linhas(d)["Mercearia"] == (39000, 30000, 30000, 9000)
    assert "Luz" in _linhas(d)  # gastou no mês anterior


def test_sem_meses_completos_antes_nao_ha_media(com_dados):
    d = er.despesa_por_categoria(com_dados, "2026-10")
    assert d.meses_media == ()
    assert _linhas(d)["Mercearia"] == (30000, 0, None, 30000)
    assert d.total.media_cent is None


def test_media_usa_no_maximo_seis_meses(conn):
    movs = [(f"2026-{m:02d}-05", "Supermercado X", -1000 * m, "Mercearia") for m in range(1, 9)]
    _gravar(conn, movs, geracao="2026-09-02")
    d = er.despesa_por_categoria(conn, "2026-08")
    assert d.meses_media == ("2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07")
    assert _linhas(d)["Mercearia"][2] == er.arredondar(Fraction(sum(range(2, 8)) * 1000, 6))


def test_soma_das_categorias_e_a_despesa_do_mes(com_dados):
    for mes in er.meses(com_dados):
        d = er.despesa_por_categoria(com_dados, mes)
        r = er.resumo_mes(com_dados, mes)
        assert sum(c.mes_cent for c in d.categorias) == r.despesas_cent == d.total.mes_cent


def test_pendentes_e_poupanca_fora_da_despesa(com_dados):
    nomes = set(_linhas(er.despesa_por_categoria(com_dados, "2026-10")))
    assert "Corretora A" not in nomes and "Despesas a reembolsar" not in nomes


def test_grafico_com_no_maximo_doze_meses(conn):
    movs = [(f"{2025 + (m - 1) // 12}-{(m - 1) % 12 + 1:02d}-05", "Supermercado X", -100, "Mercearia")
            for m in range(1, 16)]
    _gravar(conn, movs, geracao="2026-04-02")
    lista = er.evolucao(conn)
    assert len(lista) == 15
    g = er.dados_grafico(lista)
    assert g["meses"] == [r.mes for r in lista[-12:]] and g["meses"][0] == "2025-04"
    assert len(g["despesas_cent"]) == len(g["completo"]) == 12


# --- ecrã -------------------------------------------------------------------------------------------------------

@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "teste.db"))
    with TestClient(app) as c:
        yield c


def _gravar_na_base():
    conn = db.connect()
    try:
        _gravar(conn)
    finally:
        conn.close()


def test_ecra_sem_movimentos_nao_mostra_resumo(cliente):
    r = cliente.get("/extrato")
    assert r.status_code == 200
    assert "Resumo do mês" not in r.text and "chart.umd.js" not in r.text


def test_ecra_mostra_o_ultimo_mes_completo(cliente):
    _gravar_na_base()
    r = cliente.get("/extrato")
    assert r.status_code == 200
    assert "Resumo do mês" in r.text
    assert 'href="/extrato?mes=2026-11#resumo" aria-current="page"' in r.text
    assert "77,5 %" in r.text
    assert "Despesa por categoria" in r.text and "Restaurantes e cafés" in r.text
    assert "Evolução mensal" in r.text and "/static/vendor/chart.umd.js" in r.text


def test_ecra_outubro_mostra_pendentes_e_internos(cliente):
    _gravar_na_base()
    r = cliente.get("/extrato?mes=2026-10")
    assert "82,5 %" in r.text
    assert "1 movimento(s) por classificar (-12,34 €)" in r.text
    assert "/extrato/revisao?mes=2026-10" in r.text
    assert "Trabalho › Despesas a reembolsar" in r.text and "-1,50 €" in r.text
    assert "Diferença = 10-2026 − 09-2026" in r.text


def test_ecra_mes_parcial_avisa(cliente):
    _gravar_na_base()
    r = cliente.get("/extrato?mes=2026-12")
    assert "ainda é um mês <strong>parcial</strong>" in r.text
    assert "12-2026</a> <span class=\"sub\">parcial</span>" in r.text  # na tabela da evolução


def test_ecra_diferenca_positiva_com_mais(cliente):
    _gravar_na_base()
    r = cliente.get("/extrato?mes=2026-11")
    assert "+90,00 €" in r.text  # mercearia: 390 € contra 300 € no mês anterior
    assert '<details class="despesa-linha">' in r.text and "Supermercado X estorno" in r.text
    assert "aparece quando houver 3 meses completos" in r.text
    assert "Alimentação" not in r.text  # sem linhas de grupo


@pytest.mark.parametrize("mes", ["2025-01", "abc", "2026-13", ""])
def test_ecra_mes_invalido_cai_no_por_defeito(cliente, mes):
    _gravar_na_base()
    r = cliente.get("/extrato", params={"mes": mes})
    assert r.status_code == 200
    assert 'href="/extrato?mes=2026-11#resumo" aria-current="page"' in r.text


# --- mês completo: os saldos têm de ligar -----------------------------------------------------------------------

def _gravar_extrato(conn, movs, saldo, geracao):
    lista = []
    for data, montante in movs:
        saldo += montante
        lista.append(Movimento(data, data, "Movimento fictício", montante, saldo))
    extrato.gravar(conn, Extrato(geracao, tuple(lista)))
    return saldo


def test_buraco_entre_extratos_deixa_os_meses_parciais(conn):
    fim = _gravar_extrato(conn, [("2026-09-02", -100), ("2026-09-20", -200)], 100000, "2026-10-01")
    fim = _gravar_extrato(conn, [("2026-10-02", -300), ("2026-10-15", -400)], fim, "2026-10-16")
    # faltam os movimentos de 16 a 31 de outubro (-5000)
    _gravar_extrato(conn, [("2026-11-02", -500), ("2026-12-01", -600)], fim - 5000, "2026-12-02")
    assert er.quebras(conn) == [("2026-10-15", "2026-11-02")]
    assert er.meses_completos(conn) == {"2026-09"}
    r = er.resumo_mes(conn, "2026-10")
    assert not r.completo and r.quebra == ("2026-10-15", "2026-11-02")

    _gravar_extrato(conn, [("2026-10-20", -5000)], fim, "2026-12-03")  # o extrato que faltava
    assert er.quebras(conn) == [] and er.meses_completos(conn) == {"2026-09", "2026-10", "2026-11"}


def test_dia_que_volta_ao_mesmo_saldo_nao_e_quebra(conn):
    _gravar_extrato(conn, [("2026-10-01", -100), ("2026-10-02", -5000), ("2026-10-02", 5000), ("2026-10-02", -5000),
                           ("2026-10-02", 5000), ("2026-10-03", 0), ("2026-10-04", -1)], 100000, "2026-11-01")
    assert er.quebras(conn) == []


def test_movimento_fora_da_ordem_das_datas_nao_e_quebra(conn):
    _gravar_extrato(conn, [("2026-10-01", -100), ("2026-10-03", -200), ("2026-10-02", -300), ("2026-10-04", -400)],
                    100000, "2026-11-01")
    assert er.quebras(conn) == []
    assert er.meses_completos(conn) == {"2026-10"}
