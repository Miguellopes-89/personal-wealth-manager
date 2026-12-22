"""Extrato, fase 5: saldo da Conta Principal vs check-in e despesa de referência automática. Dados fictícios."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import configuracao, dashboard, db, extrato
from app import extrato_conferencia as ec
from app import extrato_resumo as er
from app.extrato import Extrato, Movimento
from app.main import app

# Outubro: saldo inicial 1.000,00; saldo no fim de cada dia: 01 -> 3.000,00; 02 -> 2.700,00; 05 -> 2.650,00;
# 20 -> 2.670,00 (fim do mês).
MOVS = [
    ("2026-10-01", "Ordenado Empresa A", 200000, "Salário 1"),
    ("2026-10-02", "Transferencia para conta A", -30000, "Para conta intermédia A"),
    ("2026-10-05", "Supermercado X", -5000, "Mercearia"),
    ("2026-10-20", "Transferencia de Plataforma Y", 2000, "Corretora B"),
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


def _plataforma(conn, nome, categoria="conta_corrente"):
    with conn:
        return conn.execute("INSERT INTO plataformas (nome, categoria, titular) VALUES (?, ?, 'A')",
                            (nome, categoria)).lastrowid


def _registo(conn, pid, mes, saldo_cent, aporte_cent=0, data_leitura=None):
    with conn:
        conn.execute(
            "INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent, data_leitura) "
            "VALUES (?, ?, ?, ?, ?)", (pid, mes, saldo_cent, aporte_cent, data_leitura))


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    yield c
    c.close()


@pytest.fixture
def conta(conn):
    _gravar(conn)
    pid = _plataforma(conn, "Conta à ordem fictícia")
    configuracao.definir_conta_extrato(conn, pid)
    return pid


# --- configuração ---------------------------------------------------------------------------------------------------

def test_conta_principal_escolhe_se_e_apaga_se(conn):
    pid = _plataforma(conn, "Conta à ordem fictícia")
    assert configuracao.obter_conta_extrato(conn) is None
    configuracao.definir_conta_extrato(conn, pid)
    assert configuracao.obter_conta_extrato(conn) == pid
    configuracao.definir_conta_extrato(conn, None)
    assert configuracao.obter_conta_extrato(conn) is None


def test_conta_principal_recusa_credito_e_inexistente(conn):
    credito = _plataforma(conn, "Crédito fictício", "credito")
    with pytest.raises(ValueError, match="crédito"):
        configuracao.definir_conta_extrato(conn, credito)
    with pytest.raises(ValueError, match="inexistente"):
        configuracao.definir_conta_extrato(conn, 999)
    assert configuracao.obter_conta_extrato(conn) is None


def test_plataforma_apagada_deixa_de_ser_a_conta(conn):
    pid = _plataforma(conn, "Conta à ordem fictícia")
    configuracao.definir_conta_extrato(conn, pid)
    with conn:
        conn.execute("DELETE FROM plataformas WHERE id = ?", (pid,))
    assert configuracao.obter_conta_extrato(conn) is None
    assert ec.saldo_conta(conn, "2026-10").plataforma is None


# --- saldo da Conta Principal -------------------------------------------------------------------------------------

def test_sem_conta_escolhida_nao_compara(conn):
    _gravar(conn)
    s = ec.saldo_conta(conn, "2026-10")
    assert s.plataforma is None and s.diferenca_cent is None


def test_saldo_que_bate_no_fim_do_dia_anterior_a_leitura(conn, conta):
    _registo(conn, conta, "2026-11", 267000, data_leitura="2026-11-01")
    s = ec.saldo_conta(conn, "2026-10")
    assert (s.dia, s.extrato_cent, s.checkin_cent, s.diferenca_cent) == ("2026-10-31", 267000, 267000, 0)
    assert s.motivo is None and s.dia_texto == "31-10-2026" and s.leitura_texto == "01-11-2026"


def test_saldo_e_o_do_dia_anterior_e_nao_o_do_dia_da_leitura(conn, conta):
    # leitura a 06/10 (fictícia): conta o fim de 05/10 (2.650,00), não o movimento de 20/10
    _registo(conn, conta, "2026-11", 260000, data_leitura="2026-10-06")
    s = ec.saldo_conta(conn, "2026-10")
    assert s.extrato_cent == 265000 and s.diferenca_cent == 5000  # extrato − check-in
    # dia sem movimentos (04/10): vale o fim do último dia com movimentos (02/10)
    assert ec.saldo_no_fim_do_dia(conn, "2026-10-04") == 270000
    assert ec.saldo_no_fim_do_dia(conn, "2026-09-30") is None


def test_dois_movimentos_no_mesmo_dia_pela_cadeia_do_saldo(conn):
    # gravados pela ordem inversa: o fim do dia é o saldo de que nenhum outro desse dia parte
    _gravar(conn, [("2026-10-01", "Ordenado Empresa A", 200000, "Salário 1")])
    imp = conn.execute("SELECT id FROM extrato_importacoes").fetchone()[0]
    with conn:
        for desc, montante, saldo in (("Supermercado Y", -3000, 294000), ("Supermercado X", -3000, 297000)):
            conn.execute(
                "INSERT INTO extrato_movimentos (importacao_id, data_operacao, data_valor, descricao, montante_cent, "
                "saldo_cent) VALUES (?, '2026-10-03', '2026-10-03', ?, ?, ?)", (imp, desc, montante, saldo))
    assert ec.saldo_no_fim_do_dia(conn, "2026-10-03") == 294000


def test_saldo_sem_registo_sem_data_ou_extrato_curto(conn):
    _gravar(conn, geracao="2026-10-25")
    pid = _plataforma(conn, "Conta à ordem fictícia")
    configuracao.definir_conta_extrato(conn, pid)
    assert "sem o check-in de 11-2026" in ec.saldo_conta(conn, "2026-10").motivo

    _registo(conn, pid, "2026-11", 267000)
    s = ec.saldo_conta(conn, "2026-10")
    assert "data da leitura" in s.motivo and s.diferenca_cent is None

    with conn:
        conn.execute("UPDATE registos_mensais SET data_leitura = '2026-11-01'")
    s = ec.saldo_conta(conn, "2026-10")
    assert "não chega ao fim de 31-10-2026" in s.motivo and s.extrato_cent is None


def test_diferenca_explicada_por_movimento_lancado_depois_da_leitura(conn, conta):
    # leitura a 04/10 (fictícia): fim de 03/10 = 2.700,00; o check-in leu 2.650,00 porque o banco já descontava
    # o movimento que só foi lançado a 05/10
    _registo(conn, conta, "2026-11", 265000, data_leitura="2026-10-04")
    s = ec.saldo_conta(conn, "2026-10")
    assert s.extrato_cent == 270000 and s.diferenca_cent == 5000
    assert s.explicada and (s.tardios, s.tardios_cent, s.tardios_ate) == (1, -5000, "2026-10-05")
    assert s.tardios_ate_texto == "05-10-2026"


def test_diferenca_sem_explicacao_quando_a_cadeia_nao_chega_ao_check_in(conn, conta):
    _registo(conn, conta, "2026-11", 260000, data_leitura="2026-10-04")
    s = ec.saldo_conta(conn, "2026-10")
    assert s.diferenca_cent == 10000 and not s.explicada and s.tardios == 0


def test_movimentos_demasiado_depois_da_leitura_nao_explicam(conn, conta):
    # leitura a 14/10: o movimento de 20/10 fica fora da janela de DIAS_LANCAMENTO_TARDIO
    _registo(conn, conta, "2026-11", 267000, data_leitura="2026-10-14")
    s = ec.saldo_conta(conn, "2026-10")
    assert s.diferenca_cent == -2000 and not s.explicada


def test_varios_movimentos_tardios_no_mesmo_dia_pela_cadeia(conn):
    _gravar(conn, [("2026-10-01", "Ordenado Empresa A", 200000, "Salário 1")])  # fim de 01/10: 3.000,00
    imp = conn.execute("SELECT id FROM extrato_importacoes").fetchone()[0]
    with conn:  # gravados pela ordem inversa da cadeia: 3.000,00 -> 2.970,00 -> 2.950,00 -> 2.900,00
        for desc, montante, saldo in (("Loja Z", -5000, 290000), ("Loja Y", -2000, 295000),
                                      ("Loja X", -3000, 297000)):
            conn.execute(
                "INSERT INTO extrato_movimentos (importacao_id, data_operacao, data_valor, descricao, montante_cent, "
                "saldo_cent) VALUES (?, '2026-10-03', '2026-10-03', ?, ?, ?)", (imp, desc, montante, saldo))
    pid = _plataforma(conn, "Conta à ordem fictícia")
    configuracao.definir_conta_extrato(conn, pid)
    _registo(conn, pid, "2026-11", 295000, data_leitura="2026-10-02")
    s = ec.saldo_conta(conn, "2026-10")
    assert (s.tardios, s.tardios_cent, s.tardios_ate) == (2, -5000, "2026-10-03")


def test_conta_principal_nao_aparece_nos_aportes_sem_ligacao(conn, conta):
    _registo(conn, conta, "2026-11", 267000, aporte_cent=5000, data_leitura="2026-11-01")
    outra = _plataforma(conn, "Plataforma P", "investimento")
    _registo(conn, outra, "2026-11", 10000, aporte_cent=10000)
    cf = ec.conferencia(conn, "2026-10")
    assert [n for n, _ in cf.sem_ligacao] == ["Plataforma P"]
    assert cf.saldo.diferenca_cent == 0


def test_saldo_nunca_altera_o_check_in(conn, conta):
    _registo(conn, conta, "2026-11", 260000, data_leitura="2026-11-01")
    antes = conn.execute("SELECT * FROM registos_mensais").fetchall()
    ec.conferencia(conn, "2026-10")
    assert conn.execute("SELECT * FROM registos_mensais").fetchall() == antes


# --- despesa de referência ----------------------------------------------------------------------------------------

def _meses_de_despesa(conn, primeiro_mes: int, geracao="2026-11-20"):
    """Mercearia de 100,00 × n no mês n (5 = maio ... 10 = outubro), prestação de 600,00 em outubro e uma compra em
    novembro (mês parcial: o extrato foi gerado a 20/11)."""
    movs = [(f"2026-{m:02d}-03", f"Supermercado {m}", -10000 * (m - 4), "Mercearia")
            for m in range(primeiro_mes, 11)]
    movs += [("2026-10-08", "Credito Habitacao Geral (5/480)", -60000, "Prestação crédito habitação"),
             ("2026-11-05", "Supermercado 11", -99900, "Mercearia")]
    _gravar(conn, movs, geracao=geracao, saldo=10000000)


def _credito_confirmado(conn):
    """Juros de 150,00 na prestação de outubro (capital 450,00): a referência conta a prestação inteira."""
    pid = _plataforma(conn, "Crédito fictício", "credito")
    with conn:
        conn.execute("UPDATE extrato_categorias SET plataforma_id = ? WHERE nome = 'Prestação crédito habitação'",
                     (pid,))
    _registo(conn, pid, "2026-10", -1000000)
    _registo(conn, pid, "2026-11", -955000, aporte_cent=60000)


def test_sem_meses_completos_nao_ha_referencia(conn):
    _gravar(conn, geracao="2026-10-25")
    assert er.despesa_referencia(conn) is None


def test_referencia_com_seis_meses_usa_a_prestacao_inteira(conn):
    _meses_de_despesa(conn, 5)
    _credito_confirmado(conn)
    assert er.resumo_mes(conn, "2026-10").capital_cent == 45000  # o resumo separa...
    ref = er.despesa_referencia(conn)
    assert ref.meses == ("2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10")  # novembro é parcial
    assert ref.valores_cent == (10000, 20000, 30000, 40000, 50000, 120000)  # ...a referência conta a prestação
    assert ref.media_cent == 45000 and ref.automatica


def test_referencia_com_cinco_meses_nao_e_automatica(conn):
    _meses_de_despesa(conn, 6)
    ref = er.despesa_referencia(conn)
    assert ref.n_meses == 5 and not ref.automatica
    assert ref.media_cent == (20000 + 30000 + 40000 + 50000 + 120000) // 5


def test_referencia_usa_so_os_ultimos_seis_e_arredonda(conn):
    _meses_de_despesa(conn, 5, geracao="2026-12-02")  # novembro já completo: maio sai da média
    ref = er.despesa_referencia(conn)
    assert ref.meses[0] == "2026-06" and ref.meses[-1] == "2026-11"
    # (200 + 300 + 400 + 500 + 1.200 + 999) € ÷ 6 = 599,8333... € -> 599,83 €
    assert ref.media_cent == 59983


HOJE = date(2026, 12, 8)


def _fundo(conn):
    f = _plataforma(conn, "Fundo fictício", "emergencia")
    _registo(conn, f, "2026-12", 900000)
    configuracao.definir_despesa_mensal(conn, 150000)


def test_painel_usa_a_media_real_com_seis_meses(conn):
    _meses_de_despesa(conn, 5)
    _credito_confirmado(conn)
    _fundo(conn)
    cob = dashboard.construir_painel(conn, HOJE).cobertura
    assert cob.automatica and cob.despesa_mensal_cent == 45000 and cob.manual_cent == 150000
    assert cob.meses == 20.0


def test_painel_usa_o_manual_com_menos_de_seis_meses(conn):
    _meses_de_despesa(conn, 6)
    _fundo(conn)
    cob = dashboard.construir_painel(conn, HOJE).cobertura
    assert not cob.automatica and cob.despesa_mensal_cent == 150000 and cob.real.n_meses == 5
    assert cob.meses == 6.0


def test_painel_sem_extrato_fica_como_estava(conn):
    _fundo(conn)
    cob = dashboard.construir_painel(conn, HOJE).cobertura
    assert cob.real is None and not cob.automatica and cob.despesa_mensal_cent == 150000


# --- ecrãs --------------------------------------------------------------------------------------------------------

@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "teste.db"))
    monkeypatch.setenv("PWM_BACKUP", str(tmp_path / "backup"))
    with TestClient(app) as c:
        yield c


def _base(funcao):
    conn = db.connect()
    try:
        return funcao(conn)
    finally:
        conn.close()


def test_ecra_escolhe_a_conta_e_mostra_o_saldo(cliente):
    def preparar(conn):
        _gravar(conn)
        pid = _plataforma(conn, "Conta à ordem fictícia")
        _registo(conn, pid, "2026-11", 265000, data_leitura="2026-11-01")
        return pid
    pid = _base(preparar)
    r = cliente.get("/extrato?mes=2026-10")
    assert "Saldo da Conta Principal" in r.text and "/extrato/rotas#conta" in r.text

    r = cliente.get("/extrato/rotas")
    assert "Conta Principal no check-in" in r.text
    r = cliente.post("/extrato/conta", data={"conta": str(pid)})
    assert r.status_code == 200 and "Conta Principal escolhida" in r.text
    assert f'value="{pid}" selected' in r.text
    assert cliente.post("/extrato/conta", data={"conta": "abc"}).status_code == 422
    assert cliente.post("/extrato/conta", data={"conta": "999"}).status_code == 422

    r = cliente.get("/extrato?mes=2026-10")
    assert "extrato no fim de 31-10-2026" in r.text and "+20,00 €" in r.text

    r = cliente.post("/extrato/conta", data={"conta": ""})
    assert r.status_code == 200 and _base(configuracao.obter_conta_extrato) is None


def test_ecra_mostra_a_diferenca_explicada_como_bate(cliente):
    def preparar(conn):
        _gravar(conn)
        pid = _plataforma(conn, "Conta à ordem fictícia")
        configuracao.definir_conta_extrato(conn, pid)
        _registo(conn, pid, "2026-11", 265000, data_leitura="2026-10-04")
    _base(preparar)
    secao = cliente.get("/extrato?mes=2026-10").text.split('id="saldo-conta"')[1]
    assert "já descontava 1 movimento(s)" in secao and "-50,00 €" in secao
    assert "depois de 05-10-2026" in secao and "+50,00 €" not in secao
    assert "Diferença = extrato − check-in" not in secao


def test_painel_diz_de_onde_vem_a_referencia(cliente):
    def preparar(conn):
        _meses_de_despesa(conn, 6)
        _fundo(conn)
    _base(preparar)
    r = cliente.get("/")
    assert "ainda com 5 meses completos" in r.text and 'value="1500,00"' in r.text
    _base(lambda c: _gravar(c, [("2026-05-03", "Supermercado 5", -10000, "Mercearia")], saldo=10000000 + 10000))
    r = cliente.get("/")
    assert "Despesa de referência real" in r.text and "manual (€)" in r.text


# --- cartão "Último mês completo" no painel -------------------------------------------------------------------------

def test_ultimo_mes_completo(conn):
    assert er.ultimo_mes_completo(conn) is None
    _gravar(conn, geracao="2026-10-25")  # outubro ainda parcial
    assert er.ultimo_mes_completo(conn) is None
    with conn:  # os dois extratos fictícios não ligam entre si: recomeça-se
        conn.execute("DELETE FROM extrato_movimentos")
    _meses_de_despesa(conn, 5)  # extrato gerado a 20/11: outubro completo, novembro parcial
    u = er.ultimo_mes_completo(conn)
    assert u.mes == "2026-10" and u.completo


def test_painel_mostra_o_ultimo_mes_completo(cliente):
    def preparar(conn):
        _meses_de_despesa(conn, 5)
        _credito_confirmado(conn)
        with conn:
            conn.execute("UPDATE extrato_movimentos SET categoria_id = NULL, origem = NULL "
                         "WHERE descricao = 'Supermercado 6'")  # um pendente noutro mês: não conta
        _fundo(conn)
    _base(preparar)
    r = cliente.get("/")
    assert "Taxa de poupança · 10-2026" in r.text and "/extrato?mes=2026-10" in r.text
    # outubro: sem receitas; despesas = mercearia 600,00 + juros 150,00 (o capital de 450,00 vai à poupança)
    assert "despesas 750,00 €" in r.text
    assert "por confirmar no check-in" not in r.text  # juros confirmados
    # o pendente de outro mês não muda o indicador, mas aparece em "Precisa de atenção"
    assert "1 movimento por classificar no extrato" in r.text


def test_painel_sem_mes_completo_nao_mostra_o_cartao(cliente):
    _base(lambda c: (_gravar(c, geracao="2026-10-25"), _fundo(c)))
    assert "Ainda sem um mês completo no extrato" in cliente.get("/").text
