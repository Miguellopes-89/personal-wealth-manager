"""Organização das rotas: cada ecrã no seu rotas_*.py, main.py só com o arranque e o "Guardar e sair" (11/12/2026)."""
from pathlib import Path

from fastapi.routing import APIRoute

from app import main
from app.main import app

PASTA_APP = Path(main.__file__).parent


def _achatar(rotas):
    """Rotas da app, incluindo as dos routers (o FastAPI 0.166 guarda cada router incluído num invólucro)."""
    for r in rotas:
        if hasattr(r, "original_router"):
            yield from _achatar(r.original_router.routes)
        elif hasattr(r, "routes") and not isinstance(r, APIRoute):
            yield from _achatar(r.routes)
        elif isinstance(r, APIRoute):
            yield r


def _pares():
    return [(m, r.path) for r in _achatar(app.routes) for m in sorted(r.methods)]


def test_main_so_define_a_rota_de_sair():
    diretas = [r.path for r in app.router.routes if isinstance(r, APIRoute)]
    assert diretas == ["/sair"]


def test_todos_os_routers_estao_incluidos():
    import importlib

    incluidos = {id(r.original_router) for r in app.routes if hasattr(r, "original_router")}
    for ficheiro in sorted(PASTA_APP.glob("rotas_*.py")):
        modulo = importlib.import_module(f"app.{ficheiro.stem}")
        assert id(modulo.router) in incluidos, f"{ficheiro.name} não está incluído em main.py"


def test_sem_rotas_repetidas():
    pares = _pares()
    assert len(pares) == len(set(pares))


def test_ecras_principais_continuam_a_existir():
    pares = set(_pares())
    for esperado in [
        ("GET", "/"), ("POST", "/configuracao/despesa-mensal"), ("GET", "/checkin"), ("POST", "/checkin"),
        ("GET", "/plataformas"), ("POST", "/plataformas/{plataforma_id}/{acao}"), ("POST", "/categorias"),
        ("GET", "/indices"), ("POST", "/indices/{indice_id}/valores/{mes}/apagar"), ("GET", "/aforro"),
        ("POST", "/aforro/taxa"), ("POST", "/sair"), ("GET", "/planos"), ("GET", "/extrato"),
    ]:
        assert esperado in pares, esperado


def test_taxa_do_aforro_vem_antes_da_subscricao():
    """POST /aforro/taxa tem de ser apanhado antes de POST /aforro/{subscricao_id}."""
    pares = _pares()
    assert pares.index(("POST", "/aforro/taxa")) < pares.index(("POST", "/aforro/{subscricao_id}"))
