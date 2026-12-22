"""Ecrã /ips (esquema v9): IPS mínimo, alvos por classe de ativo e composição de cada plataforma."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import categorias, db, ips, liquidez
from app.web import backup_depois_de_mudar, form_texto, templates

router = APIRouter()


def _plataformas(conn) -> list[dict]:
    """Plataformas ativas do património financeiro, com o último saldo e a composição que conta."""
    escrita = ips.composicao_escrita(conn)
    rotulos = categorias.rotulos(conn)
    saldos = {pid: saldo for pid, _, saldo in ips.saldos_atuais(conn)}
    lista = []
    for p in conn.execute("SELECT id, nome, categoria FROM plataformas WHERE ativa = 1 ORDER BY ordem, id"):
        if p["categoria"] in categorias.FORA_DO_FINANCEIRO:
            continue
        pesos, por_defeito = ips.composicao_efetiva(p["categoria"], escrita.get(p["id"]))
        lista.append({
            "id": p["id"], "nome": p["nome"], "categoria": rotulos.get(p["categoria"], p["categoria"]),
            "saldo_cent": saldos.get(p["id"]), "por_defeito": por_defeito,
            "pesos": [(ips.ROTULOS.get(c, ips.ROTULO_POR_CLASSIFICAR), pesos[c])
                      for c in sorted(pesos, key=ips._posicao)],
        })
    return lista


def _ecra(request: Request, conn, *, editar=None, form_classes=None, erros_classes=None,
          form_alvos=None, erros_alvos=None, texto_liquidez=None, erro_liquidez=None, form_textos=None, erros_textos=None,
          msg=None, erro_geral=None, aviso_backup=None, saltar_para=None, status_code=200):
    """`editar`: plataforma cuja composição está aberta. Os form_* guardam o que foi escrito num erro."""
    textos = ips.textos(conn)
    if form_textos is None:
        form_textos = {chave: textos.get(chave, "") for chave, _, _ in ips.TEXTOS}
    if form_alvos is None:
        form_alvos = {}
        for c, a in ips.alvos(conn).items():
            form_alvos[f"alvo_{c}"] = ips.peso_para_texto(a.alvo)
            form_alvos[f"margem_{c}"] = ips.peso_para_texto(a.margem)
    if editar is not None and form_classes is None:
        escrita = ips.composicao_escrita(conn).get(editar["id"], {})
        form_classes = {c: ips.peso_para_texto(p) for c, p in escrita.items()}
    if saltar_para is None and editar is not None:
        saltar_para = "composicao"
    alocacao = ips.alocacao(conn, ips.saldos_atuais(conn))
    if texto_liquidez is None:
        texto_liquidez = ips.peso_para_texto(liquidez.obter_alvo(conn))
    contexto = {
        "alocacao": alocacao, "liquidez": liquidez.resumo(conn, alocacao),
        "texto_liquidez": texto_liquidez, "erro_liquidez": erro_liquidez,
        "plataformas": _plataformas(conn), "lista_classes": ips.CLASSES, "textos_ips": ips.TEXTOS,
        "revisto_em": ips.revisto_em(conn), "form_textos": form_textos, "erros_textos": erros_textos or {},
        "form_alvos": form_alvos, "erros_alvos": erros_alvos or {},
        "editar": editar, "form_classes": form_classes or {}, "erros_classes": erros_classes or {},
        "defeito_editar": (ips.ROTULOS.get(ips.CLASSE_POR_CATEGORIA.get(editar["categoria"], ""), ips.ROTULO_POR_CLASSIFICAR)
                           if editar is not None else None),
        "msg": msg, "erro_geral": erro_geral, "aviso_backup": aviso_backup, "saltar_para": saltar_para,
    }
    return templates.TemplateResponse(request, "ips.html", contexto, status_code=status_code)


def _plataforma(conn, plataforma_id: int):
    p = conn.execute("SELECT id, nome, categoria FROM plataformas WHERE id = ? AND ativa = 1",
                     (plataforma_id,)).fetchone()
    if p is None or p["categoria"] in categorias.FORA_DO_FINANCEIRO:
        return None
    return p


@router.get("/ips", response_class=HTMLResponse)
def ips_ver(request: Request):
    conn = db.connect()
    try:
        return _ecra(request, conn)
    finally:
        conn.close()


@router.post("/ips/textos", response_class=HTMLResponse)
async def ips_textos(request: Request):
    form = form_texto(await request.form())
    conn = db.connect()
    try:
        valores, erros = ips.validar_textos(form)
        if erros:
            return _ecra(request, conn, form_textos=valores, erros_textos=erros, saltar_para="politica", status_code=422)
        ips.definir_textos(conn, valores, date.today())
        aviso = backup_depois_de_mudar(conn)
        return _ecra(request, conn, msg="IPS gravado (data de revisão: hoje).", aviso_backup=aviso)
    finally:
        conn.close()


@router.post("/ips/alvos", response_class=HTMLResponse)
async def ips_alvos(request: Request):
    form = form_texto(await request.form())
    conn = db.connect()
    try:
        alvos, erros = ips.validar_alvos(form)
        if erros:
            return _ecra(request, conn, form_alvos=form, erros_alvos=erros, saltar_para="alvos", status_code=422)
        ips.definir_alvos(conn, alvos)
        aviso = backup_depois_de_mudar(conn)
        msg = "Alvos gravados." if alvos else "Alvos apagados."
        return _ecra(request, conn, msg=msg, aviso_backup=aviso)
    finally:
        conn.close()


@router.post("/ips/liquidez", response_class=HTMLResponse)
async def ips_liquidez(request: Request):
    texto = form_texto(await request.form()).get("meses", "")
    conn = db.connect()
    try:
        try:
            alvo = liquidez.validar_alvo(texto)
        except ValueError as exc:
            return _ecra(request, conn, texto_liquidez=texto, erro_liquidez=str(exc), saltar_para="liquidez",
                         status_code=422)
        liquidez.definir_alvo(conn, alvo)
        aviso = backup_depois_de_mudar(conn)
        msg = "Alvo da liquidez gravado." if alvo else "Alvo da liquidez apagado."
        return _ecra(request, conn, msg=msg, aviso_backup=aviso, saltar_para="liquidez")
    finally:
        conn.close()


@router.get("/ips/classes/{plataforma_id}", response_class=HTMLResponse)
def ips_classes_ver(request: Request, plataforma_id: int):
    conn = db.connect()
    try:
        p = _plataforma(conn, plataforma_id)
        if p is None:
            return _ecra(request, conn, erro_geral="Plataforma inexistente, inativa ou fora do património financeiro.",
                         status_code=404)
        return _ecra(request, conn, editar=p)
    finally:
        conn.close()


@router.post("/ips/classes/{plataforma_id}", response_class=HTMLResponse)
async def ips_classes_gravar(request: Request, plataforma_id: int):
    form = form_texto(await request.form())
    conn = db.connect()
    try:
        p = _plataforma(conn, plataforma_id)
        if p is None:
            return _ecra(request, conn, erro_geral="Plataforma inexistente, inativa ou fora do património financeiro.",
                         status_code=404)
        pesos, erros = ips.validar_composicao(form)
        if erros:
            return _ecra(request, conn, editar=p, form_classes=form, erros_classes=erros, status_code=422)
        ips.definir_composicao(conn, p["id"], pesos)
        aviso = backup_depois_de_mudar(conn)
        msg = (f"Composição de {p['nome']} gravada." if pesos
               else f"{p['nome']} volta à classe por defeito da categoria.")
        return _ecra(request, conn, msg=msg, aviso_backup=aviso)
    finally:
        conn.close()
