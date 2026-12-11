"""Ecrã /planos: Desafio das 52 semanas e aportes do mês (saíram do painel a 11/12/2026)."""
import pytest
from fastapi.testclient import TestClient

from app import db, planos
from app.main import app


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "teste.db"))
    with TestClient(app) as c:
        yield c


def _plat(c, nome, plano=0, categoria="investimento"):
    return c.execute(
        "INSERT INTO plataformas (nome, categoria, titular, plano_mensal_cent, calcula_ganho) VALUES (?, ?, 'Ana', ?, 1)",
        (nome, categoria, plano),
    ).lastrowid


def _reg(c, pid, mes, saldo, aporte=0, data=None):
    c.execute(
        "INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent, data_leitura) VALUES (?, ?, ?, ?, ?)",
        (pid, mes, saldo, aporte, data),
    )


def _base(funcao):
    c = db.connect()
    try:
        funcao(c)
        c.commit()
    finally:
        c.close()


def test_sem_registos_pede_o_primeiro_check_in(cliente):
    r = cliente.get("/planos")
    assert r.status_code == 200
    assert "Ainda não há registos" in r.text


def test_aportes_do_mes_cumprido_em_falta_e_por_registar(cliente):
    def dados(c):
        ok, curto, sem = _plat(c, "Corretora A", 5000), _plat(c, "Corretora B", 5000), _plat(c, "PPR A", 5000)
        for pid in (ok, curto, sem):
            _reg(c, pid, "2026-01", 100000)
        _reg(c, ok, "2026-02", 105000, aporte=5000)
        _reg(c, curto, "2026-02", 102000, aporte=2000)
    _base(dados)
    r = cliente.get("/planos")
    assert "Aportes em 02-2026" in r.text
    assert "cumprido" in r.text
    assert "em falta: 30,00 €" in r.text
    assert "por registar neste mês" in r.text


def test_sem_desafio_explica_onde_se_liga(cliente):
    _base(lambda c: _reg(c, _plat(c, "A"), "2026-01", 1000))
    r = cliente.get("/planos")
    assert "Sem Desafio das 52 semanas ativo" in r.text
    assert "Nenhuma plataforma com plano neste mês" in r.text


def test_desafio_aparece_com_o_nome_da_plataforma(cliente):
    def dados(c):
        pid = _plat(c, "Plataforma P2P", categoria="p2p")
        c.execute("INSERT INTO planos (plataforma_id, tipo, data_inicio) VALUES (?, ?, '2024-01-01')",
                  (pid, planos.TIPO_DESAFIO_52))
        _reg(c, pid, "2026-01", 50000, data="2026-01-01")
    _base(dados)
    r = cliente.get("/planos")
    assert "Plataforma P2P" in r.text
    assert 'role="progressbar"' in r.text


def test_painel_ja_nao_tem_os_planos_e_a_barra_lateral_tem_o_ecra(cliente):
    _base(lambda c: _reg(c, _plat(c, "A", 5000), "2026-01", 1000))
    r = cliente.get("/")
    assert "<h2>Planos</h2>" not in r.text
    assert "Aportes em falta em" not in r.text
    assert 'href="/planos"' in r.text
    assert 'aria-current="page"' in cliente.get("/planos").text.split('href="/planos"')[1].split(">")[0]
