"""Ecrãs da v12: /creditos, alvo da liquidez, tempo de detenção e aportes do extrato. Valores fictícios."""
import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "t.db"))
    with TestClient(app) as c:
        conn = db.connect()
        conn.executescript("""
            INSERT INTO plataformas (id, nome, categoria, titular, ordem) VALUES (1, 'Casa Exemplo', 'credito', 'A', 1),
                (2, 'Corretora Exemplo', 'investimento', 'A', 2), (3, 'Fundo Exemplo', 'emergencia', 'A', 3),
                (4, 'Auto Exemplo', 'credito', 'A', 4);
            INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent, data_leitura) VALUES
                (1, '2026-12', -10000000, 50000, '2026-12-01'), (2, '2026-12', 120000, 0, '2026-12-01'),
                (3, '2026-12', 800000, 0, '2026-12-01'), (4, '2026-12', -500000, 0, '2026-12-01');
            """)
        conn.close()
        yield c


def test_creditos_condicoes_e_simulacao(cliente):
    r = cliente.get("/creditos")
    assert r.status_code == 200 and "Prestação com outra Euribor" not in r.text and "Casa Exemplo" in r.text
    r = cliente.post("/creditos/1", data={"tan": "9x", "fim": "2020-01"})
    assert r.status_code == 422 and "Taxa inválida" in r.text and 'value="9x"' in r.text
    r = cliente.post("/creditos/1", data={"tan": "12", "fim": "2027-11", "indexado": "1"})
    assert "Condições de Casa Exemplo gravadas" in r.text and "8.884,88" in r.text and "+1 p.p." in r.text
    assert "<tfoot>" not in r.text
    r = cliente.post("/creditos/4", data={"tan": "7", "fim": "2028-11"})
    assert "<tfoot>" in r.text and "taxa fixa" in r.text
    r = cliente.get("/creditos", params={"credito": "1", "valor": "10000", "comissao": ""})
    assert r.status_code == 200 and "Poupança líquida" in r.text and 'name="comissao" value="0,5"' in r.text
    r = cliente.get("/creditos", params={"credito": "1", "valor": "999999", "comissao": "0"})
    assert r.status_code == 422 and "no máximo a dívida" in r.text
    for consulta in ({"credito": "9", "valor": "1"}, {"credito": "1", "valor": "x"},
                     {"credito": "1", "valor": "1", "comissao": "101"}):
        r = cliente.get("/creditos", params=consulta)
        assert r.status_code == 422 and "msg-erro" in r.text
    assert cliente.post("/creditos/2", data={"tan": "1", "fim": "2030-01"}).status_code == 404


def test_alvo_da_liquidez(cliente):
    assert "Falta a despesa mensal" in cliente.get("/ips").text
    conn = db.connect()
    conn.execute("INSERT INTO configuracao VALUES ('despesa_mensal_cent', 100000)")
    conn.commit()
    conn.close()
    r = cliente.post("/ips/liquidez", data={"meses": "10"})
    assert "Alvo da liquidez gravado" in r.text and "10.000,00" in r.text and "2.000,00" in r.text
    assert "Liquidez abaixo do alvo de 10 meses" in cliente.get("/").text
    r = cliente.post("/ips/liquidez", data={"meses": "abc"})
    assert r.status_code == 422 and 'value="abc"' in r.text
    assert "Alvo da liquidez apagado" in cliente.post("/ips/liquidez", data={"meses": ""}).text


def test_fiscal_por_tempo_de_detencao(cliente):
    dados = {"custo": "1000", "data_custo": "2026-12-01", "taxa": "28", "detido_desde": "2010-01-01"}
    r = cliente.post("/fiscal/2", data=dados)
    assert r.status_code == 200 and "Por tempo de detenção" in r.text and "19,6 %" in r.text and "39,20" in r.text
    assert 'value="2010-01-01"' in cliente.get("/fiscal/2").text
    r = cliente.post("/fiscal/2", data={**dados, "detido_desde": ""})
    assert "Por tempo de detenção" not in r.text and "56,00" in r.text


def test_check_in_propoe_os_aportes_do_extrato(cliente):
    assert 'id="usar-extrato"' not in cliente.get("/checkin?mes=2026-12").text
    conn = db.connect()
    conn.executescript("""
        INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent) VALUES (2, '2026-11', 100000, 0);
        UPDATE extrato_categorias SET plataforma_id = 2 WHERE nome = 'Corretora A';
        INSERT INTO extrato_importacoes VALUES (1, '2026-11-20', '2026-11-05', '2026-11-05', 1, 1, '2026-11-20 10:00:00');
        INSERT INTO extrato_movimentos (importacao_id, data_operacao, data_valor, descricao, montante_cent, saldo_cent,
                                        categoria_id, origem)
        SELECT 1, '2026-11-05', '2026-11-05', 'Deposito exemplo', -12345, 100000, id, 'manual'
        FROM extrato_categorias WHERE nome = 'Corretora A';
        """)
    conn.close()
    t = cliente.get("/checkin?mes=2026-12").text
    assert 'id="usar-extrato"' in t and 'data-extrato="12345"' in t and "ainda está incompleto" in t
    assert t.count("data-extrato=") == 1
