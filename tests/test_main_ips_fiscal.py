"""Ecrãs /ips e /fiscal e as secções novas do painel (v9). Valores fictícios."""
import pytest
from fastapi.testclient import TestClient

from app import db, fiscal, ips
from app.main import app


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "teste.db"))
    monkeypatch.setenv("PWM_BACKUP", str(tmp_path / "backup"))
    with TestClient(app) as c:
        conn = db.connect()
        conn.executescript(
            """
            INSERT INTO plataformas (id, nome, categoria, titular, ordem) VALUES
                (1, 'Conta Exemplo', 'conta_corrente', 'Ana', 1),
                (2, 'Corretora Exemplo', 'investimento', 'Rui', 2),
                (3, 'Crédito Exemplo', 'credito', 'Ana', 3);
            INSERT INTO registos_mensais VALUES
                (1, '2026-11', 100000, 0, '2026-11-01'),
                (2, '2026-11', 300000, 0, '2026-11-01'),
                (3, '2026-11', -900000, 0, '2026-11-01');
            """
        )
        conn.commit()
        conn.close()
        yield c


def _ler(funcao, *args):
    conn = db.connect()
    try:
        return funcao(conn, *args)
    finally:
        conn.close()


def test_ecra_ips_mostra_alocacao_e_plataformas(cliente):
    r = cliente.get("/ips")
    assert r.status_code == 200 and 'href="/ips" aria-current' in r.text
    assert "Por classificar" in r.text and "Corretora Exemplo" in r.text
    assert "Crédito Exemplo" not in r.text  # créditos e casa ficam fora do património financeiro
    assert "por defeito da categoria" in r.text


def test_gravar_composicao_e_voltar_ao_defeito(cliente):
    assert "Composição de Corretora Exemplo" in cliente.get("/ips/classes/2").text
    r = cliente.post("/ips/classes/2", data={"acoes": "80", "ouro": "20"})
    assert r.status_code == 200 and "Composição de Corretora Exemplo gravada" in r.text
    assert _ler(ips.composicao_escrita) == {2: {"acoes": 8000, "ouro": 2000}}
    r = cliente.post("/ips/classes/2", data={})
    assert "volta à classe por defeito" in r.text and _ler(ips.composicao_escrita) == {}


def test_composicao_que_nao_soma_100_nao_grava_e_guarda_o_escrito(cliente):
    r = cliente.post("/ips/classes/2", data={"acoes": "80", "ouro": "10"})
    assert r.status_code == 422 and "somam 90 %" in r.text and 'value="80"' in r.text
    assert "data-por-gravar" in r.text and _ler(ips.composicao_escrita) == {}


def test_composicao_de_credito_ou_inexistente_e_recusada(cliente):
    assert cliente.get("/ips/classes/3").status_code == 404
    assert cliente.post("/ips/classes/99", data={"acoes": "100"}).status_code == 404


def test_alvos_e_textos(cliente):
    r = cliente.post("/ips/alvos", data={"alvo_acoes": "70", "margem_acoes": "5", "alvo_liquidez": "30"})
    assert r.status_code == 200 and "Alvos gravados" in r.text
    assert _ler(ips.alvos)["acoes"] == ips.Alvo(7000, 500)
    r = cliente.post("/ips/alvos", data={"alvo_acoes": "70"})
    assert r.status_code == 422 and "somam 70 %" in r.text
    r = cliente.post("/ips/textos", data={"objetivos": "Objetivo de exemplo", "horizonte": "", "risco": "", "regras": ""})
    assert r.status_code == 200 and "Objetivo de exemplo" in r.text and "revista a" in r.text


def test_painel_mostra_classes_e_aviso_fora_da_margem(cliente):
    painel = cliente.get("/").text
    assert 'id="titulo-alocacao"' in painel and "sem classe de ativo" in painel
    cliente.post("/ips/classes/2", data={"acoes": "100"})
    cliente.post("/ips/alvos", data={"alvo_acoes": "50", "margem_acoes": "5", "alvo_liquidez": "50", "margem_liquidez": "5"})
    painel = cliente.get("/").text
    assert "Alocação fora da margem do IPS" in painel  # ações a 75 % com alvo 50 ± 5
    assert "Sem custos de aquisição escritos em Fiscal" in painel  # o indicador diz porquê, nunca mostra 0


def test_ecra_fiscal_gravar_e_apagar(cliente):
    r = cliente.get("/fiscal")
    assert r.status_code == 200 and "sem custo escrito" in r.text and "Crédito Exemplo" not in r.text
    r = cliente.get("/fiscal/2")
    assert 'value="28"' in r.text  # taxa geral por defeito
    r = cliente.post("/fiscal/2", data={"custo": "2500", "data_custo": "2026-11-01", "taxa": "28"})
    assert r.status_code == 200 and "Custo de Corretora Exemplo gravado: 2.500,00 €" in r.text
    assert "140,00 €" in r.text  # (3.000 − 2.500) × 28 %
    painel = cliente.get("/").text
    assert "Imposto latente" in painel and "140,00 €" in painel
    r = cliente.post("/fiscal/2", data={"custo": "x", "data_custo": "2026-11-01", "taxa": "28"})
    assert r.status_code == 422 and 'value="x"' in r.text
    r = cliente.post("/fiscal/2/apagar")
    assert "apagados" in r.text and _ler(fiscal.obter, 2) is None


def test_fiscal_de_credito_e_recusado(cliente):
    assert cliente.get("/fiscal/3").status_code == 404
    assert cliente.post("/fiscal/3", data={"custo": "1", "data_custo": "2026-11-01", "taxa": "28"}).status_code == 404


def test_gravar_faz_copia_de_seguranca_com_as_tabelas_novas(cliente, tmp_path):
    cliente.post("/ips/classes/2", data={"acoes": "100"})
    copias = sorted((tmp_path / "backup").iterdir())
    assert copias and (copias[-1] / "classes_plataforma.csv").is_file() and (copias[-1] / "fiscal_plataforma.csv").is_file()
