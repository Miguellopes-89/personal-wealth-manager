"""Fase 2 do extrato: pré-visualização, gravação sem duplicados e avisos de buraco. Dados fictícios."""
import json
from datetime import datetime

import pytest

from app import db, extrato
from app.extrato import ErroExtrato, Extrato, Movimento


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    yield c
    c.close()


def _extrato(movs, saldo_inicial=50000, geracao="2026-12-08"):
    """movs: (data_operacao AAAA-MM-DD, descrição, montante_cent), por ordem cronológica; o saldo é corrido."""
    saldo, lista = saldo_inicial, []
    for data, desc, montante in movs:
        saldo += montante
        lista.append(Movimento(data, data, desc, montante, saldo))
    return Extrato(data_geracao=geracao, movimentos=tuple(lista))


OUTUBRO = [
    ("2026-10-01", "Supermercado X", -5000),
    ("2026-10-05", "Farmacia Y", -730),
    ("2026-10-28", "Ordenado de Empresa A", 150000),
    ("2026-10-31", "Compra *1234 Loja Z", -1290),
]
# Novembro continua outubro: saldo inicial = saldo final de outubro.
SALDO_FIM_OUTUBRO = 50000 + sum(m for _, _, m in OUTUBRO)
NOVEMBRO = [
    ("2026-11-02", "Supermercado X", -4210),
    ("2026-11-15", "Servicos Municip", -2500),
]


def _contar(conn, tabela="extrato_movimentos"):
    return conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]


# --- pré-visualização e gravação -------------------------------------------------------------------------------

def test_base_vazia_tudo_novo_e_sem_avisos(conn):
    p = extrato.pre_visualizar(conn, _extrato(OUTUBRO))
    assert (p.linhas, p.novas, p.existentes) == (4, 4, 0)
    assert (p.data_min, p.data_max) == ("2026-10-01", "2026-10-31")
    assert (p.saldo_inicial_cent, p.saldo_final_cent) == (50000, SALDO_FIM_OUTUBRO)
    assert p.por_mes == (("2026-10", 4, 4),)
    assert p.avisos == ()
    assert _contar(conn) == 0  # pré-visualizar não grava


def test_gravar_e_carregar_o_mesmo_ficheiro_outra_vez_nao_duplica(conn):
    e = _extrato(OUTUBRO)
    _, novas = extrato.gravar(conn, e, agora=datetime(2026, 12, 8, 10, 0, 0))
    assert novas == 4 and _contar(conn) == 4

    p = extrato.pre_visualizar(conn, e)
    assert (p.novas, p.existentes) == (0, 4) and p.avisos == ()
    _, novas = extrato.gravar(conn, e, agora=datetime(2026, 12, 8, 10, 5, 0))
    assert novas == 0 and _contar(conn) == 4
    # A segunda importação fica registada (a data de geração é o que torna o mês completo).
    imps = extrato.importacoes(conn)
    assert [(i["linhas_lidas"], i["linhas_novas"]) for i in imps] == [(4, 0), (4, 4)]
    assert imps[0]["importado_em"] == "2026-12-08 10:05:00" and imps[0]["data_geracao"] == "2026-12-08"


def test_movimentos_gravados_ficam_ligados_a_importacao_que_os_trouxe(conn):
    id1, _ = extrato.gravar(conn, _extrato(OUTUBRO))
    id2, _ = extrato.gravar(conn, _extrato(OUTUBRO + NOVEMBRO))
    por_imp = dict(conn.execute(
        "SELECT importacao_id, COUNT(*) FROM extrato_movimentos GROUP BY importacao_id").fetchall())
    assert por_imp == {id1: 4, id2: 2}


def test_extratos_sobrepostos_nao_duplicam_e_nao_avisam(conn):
    extrato.gravar(conn, _extrato(OUTUBRO[:3]))
    e = _extrato(OUTUBRO + NOVEMBRO)  # repete 3 movimentos de outubro
    p = extrato.pre_visualizar(conn, e)
    assert (p.novas, p.existentes) == (3, 3)
    assert p.por_mes == (("2026-10", 4, 1), ("2026-11", 2, 2))
    assert p.avisos == ()
    extrato.gravar(conn, e)
    assert _contar(conn) == 6


def test_extratos_seguidos_sem_sobreposicao_nao_avisam(conn):
    extrato.gravar(conn, _extrato(OUTUBRO))
    p = extrato.pre_visualizar(conn, _extrato(NOVEMBRO, saldo_inicial=SALDO_FIM_OUTUBRO))
    assert p.avisos == ()


def test_buraco_entre_o_ultimo_gravado_e_o_ficheiro_avisa_sem_bloquear(conn):
    extrato.gravar(conn, _extrato(OUTUBRO))
    e = _extrato(NOVEMBRO, saldo_inicial=SALDO_FIM_OUTUBRO + 999)  # faltam movimentos pelo meio
    p = extrato.pre_visualizar(conn, e)
    assert len(p.avisos) == 1 and "faltar um extrato entre 31-10-2026 e 02-11-2026" in p.avisos[0]
    _, novas = extrato.gravar(conn, e)
    assert novas == 2


def test_buraco_entre_o_ficheiro_e_o_que_ja_esta_gravado_a_seguir(conn):
    extrato.gravar(conn, _extrato(NOVEMBRO, saldo_inicial=SALDO_FIM_OUTUBRO + 999))
    p = extrato.pre_visualizar(conn, _extrato(OUTUBRO))  # carregado depois, mas é anterior
    assert len(p.avisos) == 1 and "entre 31-10-2026 e 02-11-2026" in p.avisos[0]
    assert "saldo final do ficheiro" in p.avisos[0]


def test_extrato_anterior_que_liga_ao_seguinte_nao_avisa(conn):
    extrato.gravar(conn, _extrato(NOVEMBRO, saldo_inicial=SALDO_FIM_OUTUBRO))
    assert extrato.pre_visualizar(conn, _extrato(OUTUBRO)).avisos == ()


def test_movimento_gravado_no_periodo_que_falta_no_ficheiro_avisa(conn):
    extrato.gravar(conn, _extrato(OUTUBRO))
    # Outro "extrato" do mesmo período sem a farmácia: os saldos seguintes mudam, logo 3 gravados não aparecem.
    sem_um = _extrato(OUTUBRO[:1] + OUTUBRO[2:])
    p = extrato.pre_visualizar(conn, sem_um)
    assert any("3 movimento(s) já gravado(s) entre 01-10-2026 e 31-10-2026" in a for a in p.avisos)


def test_sem_data_de_geracao_avisa(conn):
    p = extrato.pre_visualizar(conn, _extrato(OUTUBRO, geracao=None))
    assert len(p.avisos) == 1 and "data de geração" in p.avisos[0]
    extrato.gravar(conn, _extrato(OUTUBRO, geracao=None))
    assert extrato.importacoes(conn)[0]["data_geracao"] is None


def test_duas_compras_iguais_no_mesmo_dia_distinguem_se_pelo_saldo(conn):
    e = _extrato([("2026-10-03", "Cafe Exemplo", -120), ("2026-10-03", "Cafe Exemplo", -120)])
    assert extrato.pre_visualizar(conn, e).novas == 2
    _, novas = extrato.gravar(conn, e)
    assert novas == 2


def test_regravar_nao_mexe_na_categoria_de_um_movimento_ja_gravado(conn):
    extrato.gravar(conn, _extrato(OUTUBRO))
    cat = conn.execute("SELECT id FROM extrato_categorias WHERE nome = 'Farmácia'").fetchone()[0]
    conn.execute("UPDATE extrato_movimentos SET categoria_id = ?, origem = 'manual' WHERE descricao = 'Farmacia Y'",
                 (cat,))
    conn.commit()
    extrato.gravar(conn, _extrato(OUTUBRO + NOVEMBRO))
    linha = conn.execute("SELECT categoria_id, origem FROM extrato_movimentos WHERE descricao = 'Farmacia Y'").fetchone()
    assert tuple(linha) == (cat, "manual")
    assert conn.execute("SELECT COUNT(*) FROM extrato_movimentos WHERE categoria_id IS NULL").fetchone()[0] == 5


def test_gravar_e_tudo_ou_nada(conn):
    extrato.gravar(conn, _extrato(OUTUBRO))
    mau = _extrato(NOVEMBRO, saldo_inicial=SALDO_FIM_OUTUBRO, geracao="2026-02-30")  # a base recusa a data
    with pytest.raises(Exception):
        extrato.gravar(conn, mau)
    assert _contar(conn) == 4 and _contar(conn, "extrato_importacoes") == 1


# --- ida e volta pela página (JSON) ----------------------------------------------------------------------------

def test_json_ida_e_volta():
    e = _extrato(OUTUBRO + [("2026-10-31", "Transferência para Exemplo \"aspas\"", -100)])
    assert extrato.de_json(extrato.para_json(e)) == e
    assert extrato.de_json(extrato.para_json(_extrato(OUTUBRO, geracao=None))).data_geracao is None


def _json(e):
    return json.loads(extrato.para_json(e))


@pytest.mark.parametrize("estragar", [
    lambda d: d["movimentos"][1].__setitem__(4, d["movimentos"][1][4] + 1),  # saldo corrido mexido
    lambda d: d["movimentos"][0].__setitem__(3, 12.5),  # montante em float
    lambda d: d["movimentos"][0].__setitem__(3, True),
    lambda d: d["movimentos"][0].__setitem__(0, "2026-02-30"),
    lambda d: d["movimentos"][0].__setitem__(1, "01-10-2026"),
    lambda d: d["movimentos"][0].__setitem__(2, None),
    lambda d: d["movimentos"][0].pop(),
    lambda d: d.__setitem__("movimentos", []),
    lambda d: d.__setitem__("movimentos", "x"),
    lambda d: d.__setitem__("data_geracao", "8 de Dezembro"),
])
def test_json_estragado_e_recusado(estragar):
    dados = _json(_extrato(OUTUBRO))
    estragar(dados)
    with pytest.raises(ErroExtrato, match="Carregue o ficheiro outra vez|saldo corrido não bate"):
        extrato.de_json(json.dumps(dados))


@pytest.mark.parametrize("texto", ["", "nao e json", "[]", "null", '{"data_geracao": null}'])
def test_texto_que_nao_e_um_extrato_e_recusado(texto):
    with pytest.raises(ErroExtrato):
        extrato.de_json(texto)


REPETIDOS = [
    ("2026-10-01", "Supermercado X", -5000),
    ("2026-10-01", "Supermercado X", 5000),
    ("2026-10-01", "Supermercado X", -5000),
]


def test_saida_devolucao_e_a_mesma_saida_no_mesmo_dia_gravam_se_todas(conn):
    e = _extrato(REPETIDOS)
    p = extrato.pre_visualizar(conn, e)
    assert (p.novas, p.existentes) == (3, 0) and "Gravam-se todos" in p.avisos[0]
    extrato.gravar(conn, e)
    assert _contar(conn) == 3
    assert conn.execute("SELECT SUM(montante_cent) FROM extrato_movimentos").fetchone()[0] == -5000

    p = extrato.pre_visualizar(conn, e)  # o mesmo ficheiro outra vez não duplica
    assert (p.novas, p.existentes) == (0, 3)
    extrato.gravar(conn, e)
    assert _contar(conn) == 3


def test_repetido_que_faltava_numa_base_antiga_entra_ao_carregar_outra_vez(conn):
    e = _extrato(REPETIDOS)
    extrato.gravar(conn, e)
    with conn:
        conn.execute("DELETE FROM extrato_movimentos WHERE repeticao = 2")  # como a v10 gravava
    assert extrato.pre_visualizar(conn, e).novas == 1
