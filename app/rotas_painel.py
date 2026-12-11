"""Ecrã do painel (/) e a despesa mensal de referência (gravada a partir do painel, em "Mais detalhe").

A lógica dos blocos está em `painel_blocos.py`; os números em `dashboard.py`. Saiu de main.py a 11/12/2026.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import backup, calc, checkin, configuracao, copia_externa, dashboard, db, extrato_resumo, fiscal, painel_blocos
from app.web import AVISOS, backup_depois_de_mudar as _backup_depois_de_mudar, templates

router = APIRouter()


def _ecra_painel(request: Request, conn, *, despesa_texto=None, erro_despesa=None, msg=None,
                 aviso_backup=None, status_code=200):
    """Painel. `despesa_texto`: o que foi escrito no campo da despesa (para não o perder num erro)."""
    hoje = date.today()
    painel = dashboard.construir_painel(conn, hoje)
    ultimo_mes = extrato_resumo.ultimo_mes_completo(conn)
    if despesa_texto is None:
        atual = configuracao.obter_despesa_mensal(conn)
        despesa_texto = checkin.cent_para_texto(atual) if atual is not None else ""
    contexto = {
        "painel": painel,
        "dados": dashboard.dados_graficos(painel) if painel else None,
        "destaque": painel_blocos.destaque(painel) if painel else None,
        "indicador_indice": painel_blocos.indicador_indice(painel) if painel else None,
        "atencao": painel_blocos.atencao(conn, painel, ultimo_mes, hoje) if painel else [],
        "avisos": AVISOS,
        "despesa_texto": despesa_texto,
        "erro_despesa": erro_despesa,
        "msg": msg,
        "aviso_backup": aviso_backup,
        "fiscal": fiscal.resumo(conn),
        "ultimo_mes": ultimo_mes,
        "aviso_copia_externa": copia_externa.aviso(backup.pasta_backup_por_defeito()),
    }
    return templates.TemplateResponse(request, "dashboard.html", contexto, status_code=status_code)


@router.get("/", response_class=HTMLResponse)
def inicio(request: Request):
    conn = db.connect()
    try:
        return _ecra_painel(request, conn)
    finally:
        conn.close()


@router.post("/configuracao/despesa-mensal", response_class=HTMLResponse)
async def despesa_mensal_gravar(request: Request):
    """Grava a despesa mensal de referência (em branco = apagar). Responde com o painel."""
    texto = str((await request.form()).get("despesa_mensal", ""))
    conn = db.connect()
    try:
        try:
            cent = configuracao.validar_despesa_mensal(texto)
        except ValueError as exc:
            return _ecra_painel(request, conn, despesa_texto=texto, erro_despesa=str(exc), status_code=422)
        configuracao.definir_despesa_mensal(conn, cent)
        aviso = _backup_depois_de_mudar(conn)
        msg = (f"Despesa mensal de referência: {calc.formatar_euros(cent)}." if cent is not None
               else "Despesa mensal de referência apagada.")
        return _ecra_painel(request, conn, msg=msg, aviso_backup=aviso)
    finally:
        conn.close()
