"""Estrutura comum dos ecrãs: barra lateral, estilo e tipo de letra locais (a aplicação é offline)."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

PASTA_TEMPLATES = Path(__file__).parent.parent / "app" / "templates"
PAGINAS = ["/", "/checkin", "/plataformas", "/ips", "/fiscal", "/extrato"]


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("PWM_DB", str(tmp_path / "pwm.db"))
    with TestClient(app, base_url="http://127.0.0.1:8000") as c:
        yield c


@pytest.mark.parametrize("caminho", PAGINAS)
def test_todas_as_paginas_usam_a_barra_lateral_e_nada_externo(cliente, caminho):
    r = cliente.get(caminho)
    assert r.status_code == 200
    # Com a versão (data do ficheiro) no endereço, para o browser não usar um CSS antigo depois de um `git pull`.
    assert re.search(r'<link rel="stylesheet" href="/static/css/pwm\.css\?v=\d+">', r.text)
    assert r.text.count('id="form-sair"') == 1  # um só "Guardar e sair", na barra lateral
    assert "https://" not in r.text and "http://" not in r.text


@pytest.mark.parametrize("caminho,ativo", [("/", 'href="/" aria-current'), ("/checkin", 'href="/checkin" aria-current'),
                                           ("/plataformas", 'href="/plataformas" aria-current')])
def test_navegacao_marca_a_pagina_atual(cliente, caminho, ativo):
    r = cliente.get(caminho)
    assert ativo in r.text and r.text.count("aria-current") == 1


def test_estilo_e_fontes_sao_servidos_localmente(cliente):
    css = cliente.get("/static/css/pwm.css")
    assert css.status_code == 200 and "http" not in css.text
    for peso in (400, 500, 600):
        f = cliente.get(f"/static/vendor/fonts/ibm-plex-sans-latin-{peso}-normal.woff2")
        assert f.status_code == 200 and f.content[:4] == b"wOF2"
    assert cliente.get("/static/vendor/fonts/OFL-IBM-Plex-Sans.txt").status_code == 200


# --- tema claro e escuro ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("caminho", PAGINAS + ["/creditos"])
def test_tema_antes_do_estilo_e_escolha_na_barra(cliente, caminho):
    t = cliente.get(caminho).text
    assert t.index("dataset.tema") < t.index('rel="stylesheet"')  # senão a página abria clara e piscava
    assert '<meta name="darkreader-lock">' in t and t.count('id="tema"') == 1


def test_cores_so_nas_variaveis(cliente):
    """Uma cor fixa fora das variáveis não muda com o tema. O branco dos botões é a exceção."""
    css = cliente.get("/static/css/pwm.css").text
    claro, escuro = css.split(":root {")[1].split("}")[0], css.split(':root[data-tema="escuro"] {')[1].split("}")[0]
    nomes = lambda bloco: set(re.findall(r"(--[\w-]+):", bloco))
    assert nomes(escuro) <= nomes(claro)
    assert nomes(claro) - nomes(escuro) == {"--raio", "--raio-peq", "--lateral", "--graf-positivo"}
    resto = css.replace(claro, "").replace(escuro, "")
    assert set(re.findall(r"#[0-9a-f]{3,8}\b(?=[;,) ])", resto)) <= {"#fff", "#f6f7f9"}
    for pagina in ("dashboard.html", "extrato.html"):
        texto = (PASTA_TEMPLATES / pagina).read_text(encoding="utf-8")
        assert not re.findall(r"['\" ]#[0-9a-f]{6}\b", texto)


def _contraste(a, b):
    def luz(cor):
        canais = [int(cor[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, azul = (c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in canais)
        return .2126 * r + .7152 * g + .0722 * azul
    x, y = sorted((luz(a), luz(b)), reverse=True)
    return (x + .05) / (y + .05)


def test_contraste_do_tema_escuro(cliente):
    css = cliente.get("/static/css/pwm.css").text
    c = dict(re.findall(r"(--[\w-]+): (#[0-9a-f]{6})", css.split(':root[data-tema="escuro"] {')[1].split("}")[0]))
    pares = [(t, f) for t in ("--tinta", "--secundario", "--acento", "--positivo", "--negativo", "--tinta-suave")
             for f in ("--fundo", "--superficie")]
    pares += [("--aviso-tinta", "--aviso-fundo"), ("--negativo", "--erro-fundo"), ("--positivo", "--ok-fundo"),
              ("--acento", "--acento-suave")]
    assert not [(t, f) for t, f in pares if _contraste(c[t], c[f]) < 4.5]
    assert _contraste("#ffffff", c["--botao"]) >= 4.5
