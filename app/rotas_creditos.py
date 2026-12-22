"""Ecrã /creditos (v12): condições de cada crédito, prestação com outra Euribor e simulação de amortizações."""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import calc, creditos, db, ips
from app.web import backup_depois_de_mudar, form_texto, templates

router = APIRouter()


def _simular(lista: list[creditos.Credito], consulta: dict[str, str]):
    """(simulação, textos do formulário, erros). Sem valor escrito não simula."""
    simulaveis = [c for c in lista if c.simulavel]
    textos = {k: (consulta.get(k) or "").strip() for k in ("credito", "valor", "comissao")}
    if not simulaveis or not textos["valor"]:
        return None, textos, {}
    c = next((c for c in simulaveis if str(c.plataforma_id) == textos["credito"]), None)
    if c is None:
        return None, textos, {"credito": "Escolhe um crédito com as condições escritas"}
    erros: dict[str, str] = {}
    valor, comissao = 0, c.comissao_maxima
    try:
        valor = calc.euros_para_cent(textos["valor"])
    except ValueError:
        erros["valor"] = "Valor inválido (ex.: 5000 ou 5.000,00)"
    if textos["comissao"]:
        try:
            comissao = ips.pct_para_peso(textos["comissao"])
        except ValueError:
            erros["comissao"] = "Percentagem inválida (0 a 100)"
    if erros:
        return None, textos, erros
    textos["comissao"] = ips.peso_para_texto(comissao)
    try:
        return creditos.amortizar(c, valor, comissao), textos, {}
    except ValueError as exc:
        return None, textos, {"valor": str(exc)}


def _ecra(request: Request, conn, *, form=None, erros=None, com_erro=None, msg=None, erro_geral=None,
          aviso_backup=None, consulta=None, status_code=200):
    """`com_erro`: crédito cujo formulário voltou com erros (`form` = o que foi escrito)."""
    lista = creditos.listar(conn)
    simulacao, textos, erros_sim = _simular(lista, consulta or {})
    linhas = []
    for c in lista:
        valores = form if com_erro == c.plataforma_id else {
            "tan": creditos.tan_para_texto(c.condicoes.tan) if c.condicoes else "",
            "fim": c.condicoes.fim if c.condicoes else "",
            "indexado": c.condicoes.indexado if c.condicoes else True,
        }
        linhas.append({"c": c, "form": valores, "erros": erros if com_erro == c.plataforma_id else {}})
    contexto = {
        "linhas": linhas, "simulaveis": [c for c in lista if c.simulavel], "choques": creditos.CHOQUES,
        "s": simulacao, "textos": textos, "erros_sim": erros_sim,
        "msg": msg, "erro_geral": erro_geral, "aviso_backup": aviso_backup,
    }
    return templates.TemplateResponse(request, "creditos.html", contexto, status_code=422 if erros_sim else status_code)


@router.get("/creditos", response_class=HTMLResponse)
def creditos_ver(request: Request):
    conn = db.connect()
    try:
        return _ecra(request, conn, consulta=dict(request.query_params))
    finally:
        conn.close()


@router.post("/creditos/{plataforma_id}", response_class=HTMLResponse)
async def creditos_gravar(request: Request, plataforma_id: int):
    form = form_texto(await request.form())
    conn = db.connect()
    try:
        c = next((c for c in creditos.listar(conn) if c.plataforma_id == plataforma_id), None)
        if c is None:
            return _ecra(request, conn, erro_geral="Crédito inexistente, inativo ou sem registo no check-in.",
                         status_code=404)
        novas, erros = creditos.validar(form, c.mes)
        if erros:
            return _ecra(request, conn, form=form, erros=erros, com_erro=plataforma_id, status_code=422)
        creditos.definir(conn, plataforma_id, novas)
        aviso = backup_depois_de_mudar(conn)
        return _ecra(request, conn, msg=f"Condições de {c.nome} gravadas.", aviso_backup=aviso)
    finally:
        conn.close()
