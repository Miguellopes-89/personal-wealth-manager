"""Gera tests/dados/extrato_ficticio.xls, com a mesma forma do extrato do banco e dados inventados,
e tests/dados/extrato_outra_folha.xls (folha com outro nome, para um teste de recusa).

Só é preciso correr isto para refazer o ficheiro; os testes usam o .xls já gerado.
Precisa de `xlwt` (escreve .xls antigos), que NÃO é dependência da app:

    pip install xlwt
    python tests/dados/gerar_extrato_ficticio.py

Tudo aqui é fictício: titular, descritivos e valores.
"""
from pathlib import Path

import xlwt

DESTINO = Path(__file__).with_name("extrato_ficticio.xls")
OUTRA_FOLHA = Path(__file__).with_name("extrato_outra_folha.xls")  # para testar a recusa

# Por ordem cronológica; o ficheiro escreve-os ao contrário, como o banco. Saldo antes do mais antigo: 1000,00.
MOVIMENTOS_CRONOLOGICOS = [
    ("01-11-2026", "01-11-2026", "Supermercado X Cidade", -45.37),
    ("02-11-2026", "31-10-2026", "Depósito Local Exemplo", 120.0),
    ("03-11-2026", "03-11-2026", "Compra *1234 Loja Z Cidade", -12.9),
    ("05-11-2026", "05-11-2026", "Credito Habitacao Geral (65/480)", -410.55),
    ("10-11-2026", "10-11-2026", "12345678 Gg0000000-E00000000", -25.0),
    ("28-11-2026", "28-11-2026", "Ordenado de  Empresa A  0001", 1500.1),
    ("30-11-2026", "30-11-2026", "Farmacia Y", -0.01),
]


def main() -> None:
    livro = xlwt.Workbook(encoding="utf-8")
    folha = livro.add_sheet("Saldos e movimentos")
    folha.write(0, 0, "Terça-feira, 8 de Dezembro de 2026")
    folha.write(1, 0, "Titular Ficticio Exemplo")
    folha.write(3, 0, "Saldos e movimentos")
    folha.write(4, 0, "Listagem de Movimentos")
    for c, titulo in enumerate(
        ["Data Operação", "Data valor", "Descrição", "Montante( EUR )", "Saldo Contabilístico( EUR )"]
    ):
        folha.write(6, c, titulo)

    saldo_cent = 100000
    linhas = []
    for data_op, data_val, desc, montante in MOVIMENTOS_CRONOLOGICOS:
        saldo_cent += round(montante * 100)
        linhas.append((data_op, data_val, desc, montante, saldo_cent / 100))
    for r, linha in enumerate(reversed(linhas), start=7):
        for c, valor in enumerate(linha):
            folha.write(r, c, valor)
    livro.save(str(DESTINO))
    outro = xlwt.Workbook(encoding="utf-8")
    outro.add_sheet("Outra folha").write(0, 0, "x")
    outro.save(str(OUTRA_FOLHA))
    print(f"Gerado {DESTINO.name}: {len(linhas)} movimentos, saldo final {saldo_cent / 100:.2f}")


if __name__ == "__main__":
    main()
