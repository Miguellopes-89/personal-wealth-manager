"""Alvo da liquidez em meses de despesa (app/liquidez.py). Valores fictícios."""
from datetime import date

import pytest

from app import configuracao, dashboard, db, ips, liquidez, painel_blocos


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    c.executescript(
        """
        INSERT INTO plataformas (id, nome, categoria, titular, ordem) VALUES
            (1, 'Conta Exemplo', 'conta_corrente', 'Ana', 1), (2, 'Fundo Exemplo', 'emergencia', 'Ana', 2),
            (3, 'Corretora Exemplo', 'investimento', 'Rui', 3);
        INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent) VALUES
            (1, '2026-12', 200000, 0), (2, '2026-12', 800000, 0), (3, '2026-12', 1000000, 0);
        """)
    c.commit()
    yield c
    c.close()


def _resumo(conn):
    return liquidez.resumo(conn, ips.alocacao(conn, ips.saldos_atuais(conn)))


@pytest.mark.parametrize("texto,valor", [("12", 1200), ("12,5", 1250), ("", None), ("  ", None), ("120", 12000)])
def test_validar(texto, valor):
    assert liquidez.validar_alvo(texto) == valor


@pytest.mark.parametrize("mau", ["0", "-3", "120,01", "abc"])
def test_validar_erro(mau):
    with pytest.raises(ValueError):
        liquidez.validar_alvo(mau)


def test_alvo_em_euros_e_percentagem(conn):
    configuracao.definir_despesa_mensal(conn, 100000)
    liquidez.definir_alvo(conn, 1250)
    q = _resumo(conn)
    assert (q.total_cent, q.fundo_cent, q.meses, q.fundo_meses) == (1000000, 800000, 10, 8)
    assert (q.alvo_cent, q.diferenca_cent, q.alvo_pct) == (1250000, -250000, 62.5) and not q.despesa_real
    liquidez.definir_alvo(conn, None)
    assert liquidez.obter_alvo(conn) is None and _resumo(conn).alvo_cent is None


def test_sem_despesa_nao_ha_meses(conn):
    liquidez.definir_alvo(conn, 600)
    q = _resumo(conn)
    assert q.meses is None and q.alvo_cent is None and q.diferenca_cent is None and q.alvo_pct is None


@pytest.mark.parametrize("alvo,avisa", [(None, False), (1000, False), (1100, True)])
def test_painel_so_avisa_abaixo_do_alvo(conn, alvo, avisa):
    configuracao.definir_despesa_mensal(conn, 100000)
    liquidez.definir_alvo(conn, alvo)
    itens = [i for i in painel_blocos.atencao(conn, dashboard.construir_painel(conn), None, date(2026, 12, 1))
             if "Liquidez" in i.texto]
    assert bool(itens) == avisa
    if avisa:
        assert itens[0].href == "/ips#liquidez" and "11 meses" in itens[0].texto
