"""Ecrã dos índices de referência (/indices, esquema v6) com a comparação contra o património.

A lógica está em `indices.py`; a comparação em `dashboard.py`. Saiu de main.py a 11/12/2026.
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import calc, categorias, dashboard, db, indices
from app.web import backup_depois_de_mudar as _backup_depois_de_mudar, form_texto as _form_texto, templates

router = APIRouter()


def _ecra_indices(request: Request, conn, *, editar=None, form=None, erro=None, msg=None, erro_geral=None,
                  aviso_backup=None, status_code=200):
    """Lista de índices, formulário (novo ou edição de `editar`) e valores gravados. `form`: textos já escritos."""
    if form is None:
        form = {"nome": editar.nome, "perimetro": editar.perimetro or ""} if editar else {"nome": "", "perimetro": ""}
    lista = indices.listar(conn)
    painel = dashboard.construir_painel(conn)  # a comparação com o património (saiu do painel a 11/12/2026)
    contexto = {
        "comparacoes": painel.comparacoes if painel else (), "mes_painel": painel.mes if painel else None,
        "lista": lista, "editar": editar, "form": form, "erro": erro, "msg": msg, "erro_geral": erro_geral,
        "aviso_backup": aviso_backup, "categorias": categorias.listar(conn), "rotulos": categorias.rotulos(conn),
        "valores": {
            i.id: [(m, indices.valor_para_texto(v)) for m, v in reversed(indices.valores(conn, i.id).items())]
            for i in lista
        },
    }
    return templates.TemplateResponse(request, "indices.html", contexto, status_code=status_code)


def _indice_ou_404(request: Request, conn, indice_id: int):
    i = indices.obter(conn, indice_id)
    if i is None:
        return None, _ecra_indices(request, conn, erro_geral="Índice inexistente.", status_code=404)
    return i, None


@router.get("/indices", response_class=HTMLResponse)
def indices_ver(request: Request):
    conn = db.connect()
    try:
        return _ecra_indices(request, conn)
    finally:
        conn.close()


@router.post("/indices", response_class=HTMLResponse)
async def indice_criar(request: Request):
    form = _form_texto(await request.form())
    conn = db.connect()
    try:
        try:
            indices.criar(conn, form.get("nome", ""), form.get("perimetro"))
        except ValueError as exc:
            return _ecra_indices(request, conn, form=form, erro=str(exc), status_code=422)
        aviso = _backup_depois_de_mudar(conn)
        nome = " ".join(form.get("nome", "").split())
        return _ecra_indices(request, conn, msg=f"Índice {nome!r} criado: o valor escreve-se no check-in.",
                             aviso_backup=aviso)
    finally:
        conn.close()


@router.get("/indices/{indice_id}", response_class=HTMLResponse)
def indice_ver(request: Request, indice_id: int):
    conn = db.connect()
    try:
        i, erro = _indice_ou_404(request, conn, indice_id)
        return erro or _ecra_indices(request, conn, editar=i)
    finally:
        conn.close()


@router.post("/indices/{indice_id}", response_class=HTMLResponse)
async def indice_editar(request: Request, indice_id: int):
    form = _form_texto(await request.form())
    conn = db.connect()
    try:
        i, erro = _indice_ou_404(request, conn, indice_id)
        if erro:
            return erro
        try:
            indices.editar(conn, indice_id, form.get("nome", ""), form.get("perimetro"))
        except ValueError as exc:
            return _ecra_indices(request, conn, editar=i, form=form, erro=str(exc), status_code=422)
        aviso = _backup_depois_de_mudar(conn)
        return _ecra_indices(request, conn, msg="Índice atualizado.", aviso_backup=aviso)
    finally:
        conn.close()


@router.post("/indices/{indice_id}/valores/{mes}/apagar", response_class=HTMLResponse)
def indice_apagar_valor(request: Request, indice_id: int, mes: str):
    conn = db.connect()
    try:
        i, erro = _indice_ou_404(request, conn, indice_id)
        if erro:
            return erro
        try:
            indices.apagar_valor(conn, indice_id, mes)
        except LookupError as exc:
            return _ecra_indices(request, conn, erro_geral=f"{exc}.", status_code=404)
        aviso = _backup_depois_de_mudar(conn)
        return _ecra_indices(request, conn, msg=f"Valor de {calc.formatar_mes(mes)} apagado em {i.nome}.",
                             aviso_backup=aviso)
    finally:
        conn.close()


@router.post("/indices/{indice_id}/{acao}", response_class=HTMLResponse)
def indice_acao(request: Request, indice_id: int, acao: str):
    conn = db.connect()
    try:
        i, erro = _indice_ou_404(request, conn, indice_id)
        if erro:
            return erro
        try:
            if acao == "desativar":
                indices.definir_ativo(conn, indice_id, False)
                msg = f"{i.nome} desativado: sai do check-in e do painel; os valores ficam guardados."
            elif acao == "reativar":
                indices.definir_ativo(conn, indice_id, True)
                msg = f"{i.nome} reativado."
            elif acao == "apagar":
                indices.apagar(conn, indice_id)
                msg = f"{i.nome} apagado."
            else:
                return _ecra_indices(request, conn, erro_geral="Ação desconhecida.", status_code=404)
        except (ValueError, LookupError) as exc:
            return _ecra_indices(request, conn, erro_geral=str(exc), status_code=422)
        aviso = _backup_depois_de_mudar(conn)
        return _ecra_indices(request, conn, msg=msg, aviso_backup=aviso)
    finally:
        conn.close()
