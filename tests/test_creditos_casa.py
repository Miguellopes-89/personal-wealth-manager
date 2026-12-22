"""Créditos e casa (esquema v8): património líquido = ativos - dívidas.

- Crédito: saldo guardado negativo; no check-in escreve-se o capital em dívida em positivo; aporte = prestação paga;
  ganho = -juros (sem aviso de "ganho negativo").
- Casa: valor estimado; fora do ganho, da alocação e do perímetro "Património todo" dos índices; a reavaliação
  aparece à parte na origem do crescimento.
Valores fictícios.
"""
from datetime import date, datetime
from fractions import Fraction

import pytest

from app import backup, calc, categorias, checkin, dashboard, db, plataformas, restauro

HOJE = date(2027, 2, 15)


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    yield c
    c.close()


def _plat(conn, nome, categoria, ganho=1, alocacao=1, plano=0):
    cur = conn.execute(
        """INSERT INTO plataformas
           (nome, categoria, titular, plano_mensal_cent, calcula_ganho, entra_alocacao, ativa, ordem)
           VALUES (?, ?, 'Ana', ?, ?, ?, 1, 0)""",
        (nome, categoria, plano, ganho, alocacao),
    )
    return cur.lastrowid


def _reg(conn, pid, mes, saldo, aporte=0):
    conn.execute(
        "INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent) VALUES (?, ?, ?, ?)",
        (pid, mes, saldo, aporte),
    )


# --- esquema e migração ---------------------------------------------------------------------------------------

def test_base_nova_tem_creditos_e_casa(conn):
    rotulos = categorias.rotulos(conn)
    assert rotulos["credito"] == "Créditos" and rotulos["imovel"] == "Casa"
    assert list(rotulos)[-2:] == ["credito", "imovel"]  # no fim da lista
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION >= 8


def _base_v7(caminho):
    """Uma base v7: o esquema atual sem as categorias da v8, com dados e uma categoria "Casa" criada na app."""
    c = db.connect(caminho)
    db.init_db(c)
    c.execute("DELETE FROM categorias WHERE codigo IN ('credito', 'imovel')")
    c.execute("INSERT INTO categorias (codigo, nome, cor, ordem) VALUES ('casa', 'casa', '#123456', 50)")
    pid = _plat(c, "Banco X", "investimento")
    _reg(c, pid, "2026-11", 100000)
    c.execute("PRAGMA user_version = 7")
    c.commit()
    return c


def test_base_v7_migra_para_v8_sem_perder_dados(tmp_path):
    c = _base_v7(tmp_path / "v7.db")
    antes = [tuple(r) for r in c.execute("SELECT * FROM registos_mensais")]

    db.init_db(c)

    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert [tuple(r) for r in c.execute("SELECT * FROM registos_mensais")] == antes
    rotulos = categorias.rotulos(c)
    assert rotulos["casa"] == "casa"  # a do dono fica como estava
    assert rotulos["credito"] == "Créditos"
    assert rotulos["imovel"] == "Casa (v8)"  # nome repetido: sufixo, o código é que conta
    db.init_db(c)  # idempotente
    assert len(categorias.rotulos(c)) == len(rotulos)
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []


def test_categoria_v8_apagada_a_mao_nao_volta_numa_base_ja_v8(conn):
    # só se criam na passagem para a v8 (como as de origem na v5); na app não se apagam
    conn.execute("DELETE FROM categorias WHERE codigo = 'imovel'")
    conn.commit()
    db.init_db(conn)
    assert "imovel" not in categorias.rotulos(conn)


def test_restaurar_copia_v7_acrescenta_creditos_e_casa(tmp_path):
    c = _base_v7(tmp_path / "v7.db")
    copia = backup.exportar_csv(c, tmp_path / "backup", agora=datetime(2026, 12, 1, 12, 0, 0))
    c.close()
    destino = tmp_path / "restaurada.db"

    restauro.restaurar(copia, destino)

    nova = db.connect(destino)
    try:
        rotulos = categorias.rotulos(nova)
        assert rotulos["credito"] == "Créditos" and rotulos["imovel"] == "Casa (v8)" and rotulos["casa"] == "casa"
        assert nova.execute("SELECT COUNT(*) FROM registos_mensais").fetchone()[0] == 1
    finally:
        nova.close()


def test_copia_v8_restaura_creditos_iguais(conn, tmp_path):
    pid = _plat(conn, "Crédito casa", "credito")
    _reg(conn, pid, "2027-01", -15000000)
    conn.commit()
    copia = backup.exportar_csv(conn, tmp_path / "backup", agora=datetime(2027, 1, 2, 12, 0, 0))
    destino = tmp_path / "restaurada.db"
    restauro.restaurar(copia, destino)
    nova = db.connect(destino)
    try:
        assert nova.execute("SELECT saldo_cent FROM registos_mensais").fetchone()[0] == -15000000
        assert len(categorias.listar(nova)) == len(categorias.listar(conn))
    finally:
        nova.close()


# --- categorias e plataformas --------------------------------------------------------------------------------

@pytest.mark.parametrize("codigo", ["credito", "imovel"])
def test_creditos_e_casa_nao_se_apagam(conn, codigo):
    with pytest.raises(ValueError, match="não se apaga"):
        categorias.apagar(conn, codigo)
    assert codigo in categorias.rotulos(conn)


def _form(categoria, **extra):
    return {"nome": "X", "titular": "Ana", "categoria": categoria, "posicao": plataformas.POSICAO_FIM, **extra}


def test_credito_calcula_sempre_ganho_e_nao_entra_na_alocacao(conn):
    v = plataformas.validar(_form("credito", entra_alocacao="1", plano_mensal="450,00"), categorias.codigos(conn))
    assert v.ok
    assert v.dados.calcula_ganho is True and v.dados.entra_alocacao is False
    assert v.dados.plano_mensal_cent == 45000  # a prestação


def test_casa_nunca_calcula_ganho_nem_entra_na_alocacao(conn):
    v = plataformas.validar(_form("imovel", calcula_ganho="1", entra_alocacao="1"), categorias.codigos(conn))
    assert v.ok
    assert v.dados.calcula_ganho is False and v.dados.entra_alocacao is False


# --- check-in ------------------------------------------------------------------------------------------------

def test_checkin_de_credito_escreve_se_em_positivo_e_grava_negativo(conn):
    pid = _plat(conn, "Crédito casa", "credito", plano=46000)
    r = checkin.gravar_checkin(conn, "2027-01", [checkin.Entrada(pid, "150000,00", "0")], HOJE)
    assert r.ok
    assert conn.execute("SELECT saldo_cent FROM registos_mensais").fetchone()[0] == -15000000

    # mês seguinte: paga a prestação de 460 €, 250 € de juros e 210 € de capital
    r = checkin.gravar_checkin(conn, "2027-02", [checkin.Entrada(pid, "149790,00", "460,00")], HOJE)
    assert r.ok
    res = r.gravados[0].resultado
    assert res.saldo_cent == -14979000
    assert res.ganho_cent == -25000  # os juros
    assert res.avisos == ()  # num crédito o ganho negativo é normal


def test_checkin_de_credito_avisa_juros_negativos(conn):
    pid = _plat(conn, "Crédito casa", "credito", plano=46000)
    checkin.gravar_checkin(conn, "2027-01", [checkin.Entrada(pid, "150000,00", "460,00")], HOJE)
    r = checkin.gravar_checkin(conn, "2027-02", [checkin.Entrada(pid, "149000,00", "460,00")], HOJE)
    assert r.ok  # avisa, não impede
    assert r.gravados[0].resultado.avisos == (calc.AVISO_JUROS_NEGATIVOS,)


def test_linha_do_checkin_mostra_a_divida_em_positivo(conn):
    pid = _plat(conn, "Crédito casa", "credito", plano=46000)
    _reg(conn, pid, "2027-01", -15000000)
    _reg(conn, pid, "2027-02", -14979000, aporte=46000)
    linhas = {l.plataforma_id: l for l in checkin.linhas_checkin(conn, "2027-02")}
    l = linhas[pid]
    assert l.divida
    assert l.saldo_anterior_cent == 15000000 and l.saldo_cent == 14979000
    nova = {l.plataforma_id: l for l in checkin.linhas_checkin(conn, "2027-03")}[pid]
    assert nova.saldo_anterior_cent == 14979000 and nova.saldo_cent is None
    assert nova.aporte_cent == 46000  # prestação pré-preenchida pelo plano


def test_credito_recusa_valor_negativo_e_nao_grava_nada(conn):
    pid = _plat(conn, "Crédito casa", "credito")
    outra = _plat(conn, "Banco X", "investimento")
    r = checkin.gravar_checkin(
        conn, "2027-01", [checkin.Entrada(pid, "-150000,00"), checkin.Entrada(outra, "1000,00")], HOJE
    )
    assert not r.ok and "positivo" in r.erros[pid]
    assert conn.execute("SELECT COUNT(*) FROM registos_mensais").fetchone()[0] == 0  # tudo-ou-nada


def test_outras_plataformas_continuam_a_avisar_ganho_negativo(conn):
    pid = _plat(conn, "Banco X", "investimento")
    checkin.gravar_checkin(conn, "2027-01", [checkin.Entrada(pid, "1000,00")], HOJE)
    r = checkin.gravar_checkin(conn, "2027-02", [checkin.Entrada(pid, "900,00")], HOJE)
    assert calc.AVISO_GANHO_NEGATIVO in r.gravados[0].resultado.avisos


# --- painel --------------------------------------------------------------------------------------------------

@pytest.fixture
def familia(conn):
    """Janeiro: entram a casa e o crédito. Fevereiro: prestação paga e casa reavaliada."""
    banco = _plat(conn, "Conta", "conta_corrente", ganho=0, alocacao=0)
    etf = _plat(conn, "ETF", "investimento")
    credito = _plat(conn, "Crédito casa", "credito", plano=46000)
    casa = _plat(conn, "Casa", "imovel", ganho=0, alocacao=1)  # mesmo com a caixa marcada, fica fora da alocação
    _reg(conn, banco, "2026-12", 500000)
    _reg(conn, etf, "2026-12", 1000000)
    _reg(conn, banco, "2027-01", 500000)
    _reg(conn, etf, "2027-01", 1010000)
    _reg(conn, credito, "2027-01", -15000000)
    _reg(conn, casa, "2027-01", 18000000)
    _reg(conn, banco, "2027-02", 454000)  # saiu a prestação
    _reg(conn, etf, "2027-02", 1020000)
    _reg(conn, credito, "2027-02", -14979000, aporte=46000)
    _reg(conn, casa, "2027-02", 18500000)
    conn.commit()
    return {"banco": banco, "etf": etf, "credito": credito, "casa": casa}


def test_totais_mostram_patrimonio_liquido(conn, familia):
    t = dashboard.construir_painel(conn, HOJE).totais
    assert t.dividas_cent == 14979000
    assert t.casa_cent == 18500000
    assert t.ativos_cent == 454000 + 1020000 + 18500000
    assert t.patrimonio_cent == t.ativos_cent - t.dividas_cent
    assert t.ganho_cent == 10000 - 25000  # ETF +100 €; juros -250 € (a casa não entra)


def test_sem_creditos_nem_casa_os_totais_nao_mudam(conn):
    pid = _plat(conn, "ETF", "investimento")
    _reg(conn, pid, "2027-01", 100000)
    t = dashboard.construir_painel(conn, HOJE).totais
    assert t.dividas_cent == 0 and t.casa_cent == 0 and t.ativos_cent == t.patrimonio_cent == 100000


def test_alocacao_deixa_de_fora_casa_e_creditos(conn, familia):
    painel = dashboard.construir_painel(conn, HOJE)
    assert {f.categoria for f in painel.alocacao} == {"investimento"}


def test_crescimento_separa_reavaliacao_da_casa_e_soma_a_variacao(conn, familia):
    painel = dashboard.construir_painel(conn, HOJE)
    jan, fev = painel.crescimento[1], painel.crescimento[2]
    assert jan.novas_cent == 18000000 - 15000000  # casa e crédito entram como plataformas novas
    assert fev.casa_cent == 500000
    assert fev.aportes_cent == 46000  # prestação: amortiza a dívida
    assert fev.rendimento_cent == 10000 - 25000  # ETF menos os juros
    assert fev.liquidez_cent == -46000  # a prestação saiu da conta à ordem
    totais = [sum(s.valores_cent[i] for s in painel.evolucao) for i in range(len(painel.meses))]
    for i in (1, 2):
        assert painel.crescimento[i].total_cent == totais[i] - totais[i - 1]
    assert dashboard.dados_graficos(painel)["crescimento"][2]["casa_cent"] == 500000


def test_cartoes_do_credito_sem_aviso_de_ganho_negativo(conn, familia):
    cartao = next(c for c in dashboard.construir_painel(conn, HOJE).cartoes if c.plataforma_id == familia["credito"])
    assert cartao.saldo_cent == -14979000 and cartao.ganho_cent == -25000
    assert calc.AVISO_GANHO_NEGATIVO not in cartao.avisos
    assert not cartao.em_falta  # prestação paga = plano


def test_patrimonio_todo_dos_indices_e_so_o_financeiro(conn, familia):
    todas = conn.execute("SELECT id, categoria, calcula_ganho FROM plataformas").fetchall()
    painel = dashboard.construir_painel(conn, HOJE)
    registos = {p["id"]: [] for p in todas}
    for r in conn.execute("SELECT plataforma_id, mes, saldo_cent, aporte_cent FROM registos_mensais ORDER BY mes"):
        registos[r["plataforma_id"]].append(r)
    meses = list(painel.meses)
    saldos = {p["id"]: dashboard._saldos_por_mes(registos[p["id"]], meses, True) for p in todas}
    resultados = {}
    for p in todas:
        lista = [calc.Registo(r["mes"], r["saldo_cent"], r["aporte_cent"]) for r in registos[p["id"]]]
        for res in calc.calcular_serie(lista, bool(p["calcula_ganho"])):
            resultados[(p["id"], res.mes)] = res
    rent = dashboard._rentabilidades(todas, saldos, resultados, meses, None)
    # fevereiro: ETF +100 € sobre 10.100 €; conta à ordem 5.000 € a render 0; sem juros nem casa
    assert rent[2] == Fraction(10000, 1010000 + 500000)
