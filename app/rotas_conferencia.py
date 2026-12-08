"""Ecrã das rotas do extrato (`/extrato/rotas`, fase 5). A lógica e a conferência estão em
`app/extrato_conferencia.py`; a conferência mostra-se em /extrato, por baixo do resumo do mês.

Como nos outros ecrãs: um POST devolve a página atualizada (com a mensagem) ou com o erro junto do campo e o que foi
escrito; cada gravação faz a cópia de segurança.
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import configuracao, db
from app import extrato_conferencia as ec
from app.classificacao import ErroValidacao
from app.web import backup_depois_de_mudar, templates

router = APIRouter()


def _inteiro(texto) -> int | None:
    try:
        return int(texto)
    except (TypeError, ValueError):
        return None


def _ecra(request: Request, conn, *, msg=None, erros=None, escrito=None, aviso_backup=None, saltar_para=None,
          status_code=200):
    """`erros`: por chave ("nova" ou "r<id>"), {campo: mensagem}; `escrito`: o que se escreveu nessa linha
    ({"nome", "conta", "destinos": [ids em texto]})."""
    contexto = {
        "rotas": ec.rotas(conn),
        "plataformas": conn.execute(
            "SELECT id, nome, ativa FROM plataformas WHERE categoria <> 'credito' ORDER BY ativa DESC, ordem, nome"
        ).fetchall(),
        "msg": msg, "erros": erros or {}, "escrito": escrito or {}, "aviso_backup": aviso_backup,
        "saltar_para": saltar_para,
        "conta_extrato": configuracao.obter_conta_extrato(conn),
    }
    return templates.TemplateResponse(request, "extrato_rotas.html", contexto, status_code=status_code)


async def _ler(request: Request) -> tuple[dict, str, int | None, list[int]]:
    form = await request.form()
    destinos_texto = [str(v) for v in form.getlist("destino")]
    escrito = {"nome": str(form.get("nome", "")), "conta": str(form.get("conta", "")), "destinos": destinos_texto}
    conta = _inteiro(escrito["conta"]) if escrito["conta"] else None
    destinos = [d for d in (_inteiro(t) for t in destinos_texto) if d is not None]
    if escrito["conta"] and conta is None or len(destinos) != len(destinos_texto):
        raise ErroValidacao({"destinos": "Plataforma inexistente"})
    return escrito, escrito["nome"], conta, destinos


@router.get("/extrato/rotas", response_class=HTMLResponse)
def rotas_ver(request: Request):
    conn = db.connect()
    try:
        return _ecra(request, conn)
    finally:
        conn.close()


@router.post("/extrato/rotas", response_class=HTMLResponse)
async def rota_criar(request: Request):
    conn = db.connect()
    escrito = {}
    try:
        try:
            escrito, nome, conta, destinos = await _ler(request)
            rota_id = ec.criar_rota(conn, nome, conta, destinos)
        except ErroValidacao as exc:
            return _ecra(request, conn, erros={"nova": exc.erros}, escrito={"nova": escrito}, saltar_para="nova",
                         status_code=422)
        aviso = backup_depois_de_mudar(conn)
        return _ecra(request, conn, msg="Rota criada: ligue-lhe as categorias em Categorias.", aviso_backup=aviso,
                     saltar_para=f"r{rota_id}")
    finally:
        conn.close()


@router.post("/extrato/rotas/{rota_id}", response_class=HTMLResponse)
async def rota_editar(request: Request, rota_id: int):
    chave = f"r{rota_id}"
    conn = db.connect()
    escrito = {}
    try:
        try:
            escrito, nome, conta, destinos = await _ler(request)
            ec.editar_rota(conn, rota_id, nome, conta, destinos)
        except LookupError as exc:
            return _ecra(request, conn, erros={chave: {"nome": str(exc)}}, status_code=404)
        except ErroValidacao as exc:
            return _ecra(request, conn, erros={chave: exc.erros}, escrito={chave: escrito}, saltar_para=chave,
                         status_code=422)
        aviso = backup_depois_de_mudar(conn)
        return _ecra(request, conn, msg="Rota gravada.", aviso_backup=aviso, saltar_para=chave)
    finally:
        conn.close()


@router.post("/extrato/rotas/{rota_id}/apagar", response_class=HTMLResponse)
def rota_apagar(request: Request, rota_id: int):
    chave = f"r{rota_id}"
    conn = db.connect()
    try:
        try:
            ec.apagar_rota(conn, rota_id)
        except LookupError as exc:
            return _ecra(request, conn, erros={chave: {"nome": str(exc)}}, status_code=404)
        except ValueError as exc:
            return _ecra(request, conn, erros={chave: {"nome": str(exc)}}, saltar_para=chave, status_code=422)
        aviso = backup_depois_de_mudar(conn)
        return _ecra(request, conn, msg="Rota apagada.", aviso_backup=aviso)
    finally:
        conn.close()


@router.post("/extrato/conta", response_class=HTMLResponse)
async def conta_gravar(request: Request):
    """Escolhe a plataforma do check-in que é a Conta Principal (em branco = nenhuma)."""
    texto = str((await request.form()).get("conta", ""))
    conn = db.connect()
    try:
        try:
            pid = _inteiro(texto) if texto else None
            if texto and pid is None:
                raise ValueError("Plataforma inexistente")
            configuracao.definir_conta_extrato(conn, pid)
        except ValueError as exc:
            return _ecra(request, conn, erros={"conta": {"conta": str(exc)}}, saltar_para="conta", status_code=422)
        aviso = backup_depois_de_mudar(conn)
        msg = ("Conta Principal escolhida: o saldo aparece na conferência em Extrato." if pid is not None
               else "Conta Principal sem plataforma: o saldo deixa de se comparar.")
        return _ecra(request, conn, msg=msg, aviso_backup=aviso, saltar_para="conta")
    finally:
        conn.close()
