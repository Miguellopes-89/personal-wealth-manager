"""Ecrã /fiscal (esquema v9): custo de aquisição e taxa de cada plataforma, imposto latente."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import calc, categorias, checkin, db, fiscal, ips
from app.web import backup_depois_de_mudar, form_texto, templates

router = APIRouter()


def _form(dados: fiscal.DadosFiscais | None) -> dict[str, str]:
    if dados is None:
        return {"custo": "", "data_custo": date.today().isoformat(), "taxa": ips.peso_para_texto(fiscal.TAXA_GERAL),
                "detido_desde": ""}
    return {"custo": checkin.cent_para_texto(dados.custo_cent), "data_custo": dados.data_custo.isoformat(),
            "taxa": ips.peso_para_texto(dados.taxa),
            "detido_desde": dados.detido_desde.isoformat() if dados.detido_desde else ""}


def _ecra(request: Request, conn, *, editar=None, form=None, erros=None, msg=None, erro_geral=None,
          aviso_backup=None, status_code=200):
    if editar is not None and form is None:
        form = _form(fiscal.obter(conn, editar["id"]))
    contexto = {
        "resumo": fiscal.resumo(conn), "editar": editar, "form": form or {}, "erros": erros or {},
        "tem_dados": editar is not None and fiscal.obter(conn, editar["id"]) is not None,
        "taxa_geral": fiscal.TAXA_GERAL, "msg": msg, "erro_geral": erro_geral, "aviso_backup": aviso_backup,
    }
    return templates.TemplateResponse(request, "fiscal.html", contexto, status_code=status_code)


def _plataforma(conn, plataforma_id: int):
    p = conn.execute("SELECT id, nome, categoria FROM plataformas WHERE id = ? AND ativa = 1",
                     (plataforma_id,)).fetchone()
    if p is None or p["categoria"] in categorias.FORA_DO_FINANCEIRO:
        return None
    return p


_INEXISTENTE = "Plataforma inexistente, inativa ou fora do património financeiro."


@router.get("/fiscal", response_class=HTMLResponse)
def fiscal_ver(request: Request):
    conn = db.connect()
    try:
        return _ecra(request, conn)
    finally:
        conn.close()


@router.get("/fiscal/{plataforma_id}", response_class=HTMLResponse)
def fiscal_editar_ver(request: Request, plataforma_id: int):
    conn = db.connect()
    try:
        p = _plataforma(conn, plataforma_id)
        if p is None:
            return _ecra(request, conn, erro_geral=_INEXISTENTE, status_code=404)
        return _ecra(request, conn, editar=p)
    finally:
        conn.close()


@router.post("/fiscal/{plataforma_id}", response_class=HTMLResponse)
async def fiscal_gravar(request: Request, plataforma_id: int):
    form = form_texto(await request.form())
    conn = db.connect()
    try:
        p = _plataforma(conn, plataforma_id)
        if p is None:
            return _ecra(request, conn, erro_geral=_INEXISTENTE, status_code=404)
        dados, erros = fiscal.validar(form, date.today())
        if erros:
            return _ecra(request, conn, editar=p, form=form, erros=erros, status_code=422)
        fiscal.definir(conn, p["id"], **dados)
        aviso = backup_depois_de_mudar(conn)
        return _ecra(request, conn, msg=f"Custo de {p['nome']} gravado: {calc.formatar_euros(dados['custo_cent'])}.",
                     aviso_backup=aviso)
    finally:
        conn.close()


@router.post("/fiscal/{plataforma_id}/apagar", response_class=HTMLResponse)
def fiscal_apagar(request: Request, plataforma_id: int):
    conn = db.connect()
    try:
        p = _plataforma(conn, plataforma_id)
        if p is None:
            return _ecra(request, conn, erro_geral=_INEXISTENTE, status_code=404)
        fiscal.apagar(conn, p["id"])
        aviso = backup_depois_de_mudar(conn)
        return _ecra(request, conn, msg=f"Dados fiscais de {p['nome']} apagados.", aviso_backup=aviso)
    finally:
        conn.close()
