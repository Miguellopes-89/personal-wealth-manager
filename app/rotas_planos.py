"""Ecrã /planos: Desafio das 52 semanas e aportes em falta no mês do painel (saíram do painel, decisão de 11/12/2026).

Só lê: os números vêm de `dashboard.construir_painel` (os mesmos que o painel usava), para não haver duas contas.
Os planos mensais definem-se em /plataformas; os depósitos do Desafio confirmam-se no check-in.
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import dashboard, db
from app.web import templates

router = APIRouter()


@router.get("/planos", response_class=HTMLResponse)
def planos_ver(request: Request):
    conn = db.connect()
    try:
        painel = dashboard.construir_painel(conn)
    finally:
        conn.close()
    return templates.TemplateResponse(request, "planos.html", {"painel": painel})
