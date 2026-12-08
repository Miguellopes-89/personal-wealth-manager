"""Ecrã /extrato (esquema v10, fase 2): carregar o extrato da Conta Principal, pré-visualizar e gravar.

O ficheiro lê-se em memória e não fica guardado (decisão D3). Entre a pré-visualização e o "Gravar" os movimentos
já lidos viajam na página num campo escondido e voltam a ser validados (`extrato.de_json`): o servidor não guarda
estado e o nome do titular (linha 2 do ficheiro) nunca chega à página.
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from starlette.datastructures import UploadFile

from app import classificacao, db, extrato
from app.web import backup_depois_de_mudar, templates

router = APIRouter()


def _ecra(request: Request, conn, *, previa=None, dados_json=None, msg=None, erro=None, aviso_backup=None,
          status_code=200):
    contexto = {
        "importacoes": extrato.importacoes(conn), "meses": classificacao.meses(conn), "previa": previa,
        "dados_json": dados_json, "msg": msg,
        "erro": erro, "aviso_backup": aviso_backup, "tamanho_maximo_mb": extrato.TAMANHO_MAXIMO // (1024 * 1024),
    }
    return templates.TemplateResponse(request, "extrato.html", contexto, status_code=status_code)


@router.get("/extrato", response_class=HTMLResponse)
def extrato_ver(request: Request):
    conn = db.connect()
    try:
        return _ecra(request, conn)
    finally:
        conn.close()


async def _ler_upload(request: Request) -> bytes:
    """Os bytes do ficheiro escolhido, ou `ErroExtrato`. O nome do ficheiro só serve para ver a extensão."""
    form = await request.form(max_files=1, max_fields=5)
    ficheiro = form.get("ficheiro")
    if not isinstance(ficheiro, UploadFile) or not ficheiro.filename:
        raise extrato.ErroExtrato("Escolha o ficheiro do extrato antes de carregar.")
    if not ficheiro.filename.lower().endswith(".xls"):
        raise extrato.ErroExtrato("O ficheiro tem de ser o Excel .xls descarregado do homebanking.")
    conteudo = await ficheiro.read(extrato.TAMANHO_MAXIMO + 1)
    await ficheiro.close()
    if len(conteudo) > extrato.TAMANHO_MAXIMO:
        raise extrato.ErroExtrato(
            f"O ficheiro tem mais de {extrato.TAMANHO_MAXIMO // (1024 * 1024)} MB: não parece um extrato mensal."
        )
    return conteudo


@router.post("/extrato/carregar", response_class=HTMLResponse)
async def extrato_carregar(request: Request):
    conn = db.connect()
    try:
        try:
            lido = extrato.interpretar(extrato.ler_xls(await _ler_upload(request)))
        except extrato.ErroExtrato as exc:
            return _ecra(request, conn, erro=str(exc), status_code=422)
        return _ecra(request, conn, previa=extrato.pre_visualizar(conn, lido), dados_json=extrato.para_json(lido))
    finally:
        conn.close()


@router.post("/extrato/gravar", response_class=HTMLResponse)
async def extrato_gravar(request: Request):
    form = await request.form()
    conn = db.connect()
    try:
        try:
            lido = extrato.de_json(str(form.get("dados", "")))
        except extrato.ErroExtrato as exc:
            return _ecra(request, conn, erro=str(exc), status_code=422)
        _, novas = extrato.gravar(conn, lido)
        por_regra = classificacao.aplicar_regras(conn)  # fase 3: as regras classificam o que reconhecem
        aviso = backup_depois_de_mudar(conn)
        existentes = len(lido.movimentos) - novas
        msg = f"Extrato gravado: {novas} movimento(s) novo(s)"
        msg += f", {existentes} já estava(m) gravado(s)." if existentes else "."
        if por_regra:
            msg += f" As regras classificaram {por_regra}."
        return _ecra(request, conn, msg=msg, aviso_backup=aviso)
    finally:
        conn.close()
