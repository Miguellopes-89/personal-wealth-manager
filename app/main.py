"""Aplicação web do PWM: arranque, proteção de pedidos locais, ficheiros estáticos e "Guardar e sair".

Cada ecrã está no seu `rotas_<ecrã>.py` (APIRouter); as peças comuns (templates, filtros, cópia depois de gravar) em
`web.py`. Ecrãs novos vão para um ficheiro novo, não para aqui.
"""
from __future__ import annotations

import signal
import time
from urllib.parse import urlsplit
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app import (backup, copia_externa, db, rotas_aforro, rotas_checkin, rotas_classificacao, rotas_conferencia,
                 rotas_creditos, rotas_extrato, rotas_fiscal, rotas_indices, rotas_ips, rotas_painel, rotas_planos, rotas_plataformas)
from app.web import templates


@asynccontextmanager
async def lifespan(_: FastAPI):
    conn = db.connect()
    db.init_db(conn)  # idempotente: cria as tabelas só se faltarem
    conn.close()
    yield


app = FastAPI(title="Personal Wealth Manager", lifespan=lifespan)
app.include_router(rotas_ips.router)  # /ips (v9)
app.include_router(rotas_fiscal.router)  # /fiscal (v9)
app.include_router(rotas_creditos.router)  # /creditos (v12)
app.include_router(rotas_extrato.router)  # /extrato (v10)
app.include_router(rotas_classificacao.router)  # /extrato/categorias, /extrato/regras, /extrato/revisao (v10, fase 3)
app.include_router(rotas_conferencia.router)  # /extrato/rotas (v10, fase 5)
app.include_router(rotas_planos.router)  # /planos (Desafio e aportes em falta, fora do painel desde 11/12/2026)
# Os ecrãs que estavam em main.py (desde 11/12/2026 em rotas_*.py), pela ordem em que eram registados.
app.include_router(rotas_painel.router)  # / e /configuracao/despesa-mensal
app.include_router(rotas_checkin.router)  # /checkin
app.include_router(rotas_plataformas.router)  # /plataformas e /categorias
app.include_router(rotas_indices.router)  # /indices (v6)
app.include_router(rotas_aforro.router)  # /aforro (v7)

# Só se responde a pedidos para a própria máquina: um domínio externo que passe a apontar para 127.0.0.1
# (DNS rebinding) chega com outro Host e é recusado.
HOSTS_PERMITIDOS = {"127.0.0.1", "localhost"}


@app.middleware("http")
async def so_pedidos_locais(request: Request, call_next):
    """Recusa Hosts alheios e POSTs vindos de outra origem (CSRF: outro site a submeter formulários aqui).

    Um POST sem Origin nem Referer (curl, testes) passa: os browsers mandam sempre Origin num POST.
    """
    host = request.headers.get("host", "")
    if (urlsplit(f"//{host}").hostname or "") not in HOSTS_PERMITIDOS:
        return PlainTextResponse("Host não permitido", status_code=400)
    if request.method == "POST":
        origem = request.headers.get("origin") or request.headers.get("referer")
        if origem is not None and urlsplit(origem).netloc != host:
            return PlainTextResponse("Pedido de outra origem recusado", status_code=403)
    return await call_next(request)

# Bibliotecas JS guardadas localmente (a aplicação funciona offline). check_dir=False: sem a pasta, o /static dá 404 em vez de a app não arrancar.
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static"), check_dir=False), name="static")


def desligar() -> None:
    """Pede ao uvicorn que termine, como um Ctrl+C. Fica isolada para os testes a substituírem."""
    time.sleep(0.5)  # deixa a resposta chegar ao browser antes de o servidor fechar
    signal.raise_signal(signal.SIGINT)  # os.kill com SIGINT no Windows mataria o processo à bruta


@app.post("/sair", response_class=HTMLResponse)
def sair(request: Request, tarefas: BackgroundTasks):
    """Guarda a cópia de segurança final e só depois fecha. Se a cópia falhar, a app fica aberta."""
    try:
        conn = db.connect()
        try:
            try:
                copia = backup.exportar_csv(conn, backup.pasta_backup_por_defeito())
            except backup.LimpezaIncompleta as aviso:  # a cópia foi feita: fecha na mesma
                copia = aviso.copia
        finally:
            conn.close()
    except Exception as exc:
        contexto = {"erro": f"{type(exc).__name__}: {exc}"}
        return templates.TemplateResponse(request, "sair.html", contexto, status_code=500)
    externa = copia_externa.copiar_se_ligado()  # nunca falha: se a pen não estiver ligada, só informa
    tarefas.add_task(desligar)
    return templates.TemplateResponse(request, "sair.html", {"copia": copia.name, "externa": externa})
