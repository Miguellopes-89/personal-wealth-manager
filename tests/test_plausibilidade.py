"""Avisos de variação invulgar no check-in e no painel (app/plausibilidade.py). Valores fictícios."""
from datetime import date

import pytest

from app import calc, checkin, dashboard, db, painel_blocos, plausibilidade as pl
from app.calc import Registo


def _avisos(categoria, antes, agora, aporte=0, meses=1, ganho=True):
    mes = {1: "2026-11", 2: "2026-12"}[meses]
    serie = calc.calcular_serie([Registo("2026-10", antes, 0), Registo(mes, agora, aporte)], ganho,
                                credito=categoria == "credito")
    return [a for a in pl.acrescentar(serie, categoria, ganho)[1].avisos if a in pl.CODIGOS]


@pytest.mark.parametrize("categoria,antes,agora,aporte,esperado", [
    ("emergencia", 1000000, 1010000, 0, []),  # 1 % certo: não passa o limite
    ("emergencia", 1000000, 1010001, 0, [pl.RENDIMENTO_ALTO]),
    ("emergencia", 1000000, 1050000, 50000, []),  # o depósito está no aporte
    ("emergencia", 1000000, 1050000, 0, [pl.RENDIMENTO_ALTO]),  # o depósito ficou esquecido
    ("p2p", 10000, 10900, 0, []),  # 9 %, mas menos de 10 €
    ("investimento", 1000000, 1050000, 0, []),
    ("investimento", 1000000, 1060000, 0, [pl.RENDIMENTO_ALTO]),
    ("investimento", 1000000, 900000, 0, []),  # descidas têm o aviso de ganho negativo
    ("cripto", 100000, 124000, 0, []),
    ("cripto", 100000, 126000, 0, [pl.RENDIMENTO_ALTO]),
    ("investimento", 0, 0, 0, []),
    ("credito", -10000000, -9970000, 60000, []),  # 300 € de juros em 100.000 €
    ("credito", -10000000, -10060000, 60000, [pl.JUROS_ALTOS]),  # 1.200 €
    ("credito", -10000000, -1000000, 60000, []),  # juros negativos têm o seu aviso
    ("imovel", 20000000, 22000000, 0, []),
    ("imovel", 20000000, 2000000, 0, [pl.SALTO_CASA]),  # um zero a menos
])
def test_limites(categoria, antes, agora, aporte, esperado):
    assert _avisos(categoria, antes, agora, aporte) == esperado


@pytest.mark.parametrize("antes,agora,esperado", [
    (100000, 300000, []), (100000, 1000000, [pl.SALTO_SALDO]), (1000000, 100000, [pl.SALTO_SALDO]),
    (1000, 50000, []),  # menos de 1.000 € de diferença
    (0, 500000, []),
])
def test_conta_sem_ganho(antes, agora, esperado):
    assert _avisos("conta_corrente", antes, agora, ganho=False) == esperado


def test_dois_meses_sem_registo_dobram_o_limite():
    assert _avisos("emergencia", 1000000, 1019000, meses=2) == []
    assert _avisos("emergencia", 1000000, 1021000, meses=2) == [pl.RENDIMENTO_ALTO]


def test_primeiro_registo_nao_avisa():
    serie = calc.calcular_serie([Registo("2026-10", 1000000, 0)], True)
    assert pl.acrescentar(serie, "investimento", True) == serie and pl.acrescentar([], "investimento", True) == []


def test_check_in_grava_e_avisa_e_o_painel_tambem():
    conn = db.connect(":memory:")
    db.init_db(conn)
    pid = conn.execute("INSERT INTO plataformas (nome, categoria, titular) VALUES ('Fundo Exemplo', 'emergencia', 'A')").lastrowid
    conn.execute("INSERT INTO registos_mensais (plataforma_id, mes, saldo_cent, aporte_cent) VALUES (?, '2026-11', 1000000, 0)", (pid,))
    conn.commit()
    hoje = date(2026, 12, 1)
    r = checkin.gravar_checkin(conn, "2026-12", [checkin.Entrada(pid, "11000", "0")], hoje)
    assert r.ok and r.gravados[0].resultado.avisos == (pl.RENDIMENTO_ALTO,)
    assert conn.execute("SELECT saldo_cent FROM registos_mensais WHERE mes = '2026-12'").fetchone()[0] == 1100000
    painel = dashboard.construir_painel(conn)
    (item,) = [i for i in painel_blocos.atencao(conn, painel, None, hoje) if "Variação" in i.texto]
    assert "Fundo Exemplo" in item.texto and item.href == "/checkin?mes=2026-12" and item.aviso
    conn.close()
