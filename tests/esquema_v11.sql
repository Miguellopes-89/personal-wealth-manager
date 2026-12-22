-- Esquema exato da versão 11 (commit a61f58a), gerado por app/db.py dessa versão. Inclui as categorias iniciais.
CREATE TABLE categorias (
    codigo TEXT    PRIMARY KEY CHECK (length(codigo) > 0 AND codigo NOT GLOB '*[^a-z0-9_]*'),
    nome   TEXT    NOT NULL COLLATE NOCASE UNIQUE CHECK (length(trim(nome)) > 0),
    cor    TEXT    NOT NULL CHECK (cor GLOB '#[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'),
    ordem  INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;
CREATE TABLE plataformas (
    id                INTEGER PRIMARY KEY,
    nome              TEXT    NOT NULL UNIQUE,
    categoria         TEXT    NOT NULL REFERENCES categorias(codigo) ON DELETE RESTRICT,
    titular           TEXT    NOT NULL,
    finalidade        TEXT,
    plano_mensal_cent INTEGER NOT NULL DEFAULT 0 CHECK (plano_mensal_cent >= 0),
    calcula_ganho     INTEGER NOT NULL DEFAULT 1 CHECK (calcula_ganho IN (0, 1)),
    entra_alocacao    INTEGER NOT NULL DEFAULT 1 CHECK (entra_alocacao IN (0, 1)),
    ativa             INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0, 1)),
    ordem             INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE registos_mensais (
    plataforma_id INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE RESTRICT,
    mes           TEXT    NOT NULL CHECK (
        mes GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'
        AND CAST(substr(mes, 6, 2) AS INTEGER) BETWEEN 1 AND 12
    ),
    saldo_cent    INTEGER NOT NULL,
    aporte_cent   INTEGER NOT NULL DEFAULT 0,
    data_leitura TEXT CHECK (data_leitura IS NULL OR COALESCE(date(data_leitura) = data_leitura, 0)),
    PRIMARY KEY (plataforma_id, mes)
) WITHOUT ROWID;
CREATE TABLE planos (
    id            INTEGER PRIMARY KEY,
    plataforma_id INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE CASCADE,
    tipo          TEXT    NOT NULL,
    data_inicio   TEXT    NOT NULL
);
CREATE TABLE configuracao (
    chave TEXT    PRIMARY KEY,
    valor INTEGER NOT NULL
) WITHOUT ROWID;
CREATE TABLE depositos_desafio (
    plataforma_id INTEGER NOT NULL,
    domingo       TEXT    NOT NULL CHECK (
        COALESCE(date(domingo) = domingo, 0) AND strftime('%w', domingo) = '0'
    ),
    valor_cent    INTEGER NOT NULL CHECK (valor_cent > 0),
    mes           TEXT    NOT NULL,
    PRIMARY KEY (plataforma_id, domingo),
    FOREIGN KEY (plataforma_id, mes) REFERENCES registos_mensais(plataforma_id, mes) ON DELETE CASCADE
) WITHOUT ROWID;
CREATE TABLE indices (
    id        INTEGER PRIMARY KEY,
    nome      TEXT    NOT NULL COLLATE NOCASE UNIQUE CHECK (length(trim(nome)) > 0),
    perimetro TEXT    REFERENCES categorias(codigo) ON DELETE RESTRICT,
    ativo     INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0, 1)),
    ordem     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE valores_indice (
    indice_id INTEGER NOT NULL REFERENCES indices(id) ON DELETE CASCADE,
    mes       TEXT    NOT NULL CHECK (
        mes GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'
        AND CAST(substr(mes, 6, 2) AS INTEGER) BETWEEN 1 AND 12
    ),
    valor     INTEGER NOT NULL CHECK (valor > 0),
    PRIMARY KEY (indice_id, mes)
) WITHOUT ROWID;
CREATE TABLE subscricoes_aforro (
    id              INTEGER PRIMARY KEY,
    plataforma_id   INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE RESTRICT,
    serie           TEXT    NOT NULL,
    data_subscricao TEXT    NOT NULL CHECK (COALESCE(date(data_subscricao) = data_subscricao, 0)),
    unidades        INTEGER NOT NULL CHECK (unidades > 0),
    valor_unitario  INTEGER NOT NULL CHECK (valor_unitario >= 100000),
    data_valor      TEXT    NOT NULL CHECK (COALESCE(date(data_valor) = data_valor, 0) AND data_valor >= data_subscricao)
);
CREATE TABLE classes_plataforma (
    plataforma_id INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE CASCADE,
    classe        TEXT    NOT NULL,
    peso          INTEGER NOT NULL CHECK (peso > 0 AND peso <= 10000),
    PRIMARY KEY (plataforma_id, classe)
) WITHOUT ROWID;
CREATE TABLE ips_alvos (
    classe TEXT    PRIMARY KEY,
    alvo   INTEGER NOT NULL CHECK (alvo BETWEEN 0 AND 10000),
    margem INTEGER CHECK (margem IS NULL OR margem BETWEEN 0 AND 10000)
) WITHOUT ROWID;
CREATE TABLE ips_textos (
    chave TEXT PRIMARY KEY,
    texto TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE fiscal_plataforma (
    plataforma_id INTEGER PRIMARY KEY REFERENCES plataformas(id) ON DELETE CASCADE,
    custo_cent    INTEGER NOT NULL CHECK (custo_cent >= 0),
    data_custo    TEXT    NOT NULL CHECK (COALESCE(date(data_custo) = data_custo, 0)),
    taxa          INTEGER NOT NULL CHECK (taxa BETWEEN 0 AND 10000)
);
CREATE TABLE extrato_importacoes (
    id           INTEGER PRIMARY KEY,
    data_geracao TEXT    CHECK (data_geracao IS NULL OR COALESCE(date(data_geracao) = data_geracao, 0)),
    data_min     TEXT    NOT NULL CHECK (COALESCE(date(data_min) = data_min, 0)),
    data_max     TEXT    NOT NULL CHECK (COALESCE(date(data_max) = data_max, 0) AND data_max >= data_min),
    linhas_lidas INTEGER NOT NULL CHECK (linhas_lidas > 0),
    linhas_novas INTEGER NOT NULL CHECK (linhas_novas BETWEEN 0 AND linhas_lidas),
    importado_em TEXT    NOT NULL CHECK (COALESCE(datetime(importado_em) = importado_em, 0))
);
CREATE TABLE extrato_grupos (
    id    INTEGER PRIMARY KEY,
    tipo  TEXT    NOT NULL CHECK (tipo IN ('receita', 'despesa', 'poupanca', 'interno')),
    nome  TEXT    NOT NULL COLLATE NOCASE CHECK (length(trim(nome)) > 0),
    ordem INTEGER NOT NULL DEFAULT 0,
    UNIQUE (tipo, nome)
);
CREATE TABLE extrato_rotas (
    id                  INTEGER PRIMARY KEY,
    nome                TEXT    NOT NULL COLLATE NOCASE UNIQUE CHECK (length(trim(nome)) > 0),
    conta_intermedia_id INTEGER REFERENCES plataformas(id) ON DELETE RESTRICT
);
CREATE TABLE extrato_rota_destinos (
    rota_id       INTEGER NOT NULL REFERENCES extrato_rotas(id) ON DELETE CASCADE,
    plataforma_id INTEGER NOT NULL REFERENCES plataformas(id) ON DELETE RESTRICT,
    PRIMARY KEY (rota_id, plataforma_id)
) WITHOUT ROWID;
CREATE TABLE extrato_categorias (
    id            INTEGER PRIMARY KEY,
    grupo_id      INTEGER NOT NULL REFERENCES extrato_grupos(id) ON DELETE RESTRICT,
    nome          TEXT    NOT NULL COLLATE NOCASE CHECK (length(trim(nome)) > 0),
    plataforma_id INTEGER REFERENCES plataformas(id) ON DELETE RESTRICT,
    rota_id       INTEGER REFERENCES extrato_rotas(id) ON DELETE RESTRICT,
    ativa         INTEGER NOT NULL DEFAULT 1 CHECK (ativa IN (0, 1)),
    ordem         INTEGER NOT NULL DEFAULT 0,
    UNIQUE (grupo_id, nome),
    CHECK (plataforma_id IS NULL OR rota_id IS NULL)
);
CREATE TABLE extrato_regras (
    id             INTEGER PRIMARY KEY,
    padrao         TEXT    NOT NULL CHECK (length(trim(padrao)) > 0),
    sinal          TEXT    CHECK (sinal IS NULL OR sinal IN ('entrada', 'saida')),
    montante_cent  INTEGER,
    categoria_id   INTEGER NOT NULL REFERENCES extrato_categorias(id) ON DELETE RESTRICT,
    criada_em      TEXT    NOT NULL CHECK (COALESCE(datetime(criada_em) = criada_em, 0)),
    vezes_aplicada INTEGER NOT NULL DEFAULT 0 CHECK (vezes_aplicada >= 0)
);
CREATE TABLE extrato_movimentos (
    id            INTEGER PRIMARY KEY,
    importacao_id INTEGER NOT NULL REFERENCES extrato_importacoes(id) ON DELETE RESTRICT,
    data_operacao TEXT    NOT NULL CHECK (COALESCE(date(data_operacao) = data_operacao, 0)),
    data_valor    TEXT    NOT NULL CHECK (COALESCE(date(data_valor) = data_valor, 0)),
    descricao     TEXT    NOT NULL,
    montante_cent INTEGER NOT NULL,
    saldo_cent    INTEGER NOT NULL,
    categoria_id  INTEGER REFERENCES extrato_categorias(id) ON DELETE RESTRICT,
    origem        TEXT    CHECK (origem IS NULL OR origem IN ('regra', 'manual')),
    regra_id      INTEGER REFERENCES extrato_regras(id) ON DELETE SET NULL,
    repeticao     INTEGER NOT NULL DEFAULT 1 CHECK (repeticao >= 1),
    UNIQUE (data_operacao, data_valor, descricao, montante_cent, saldo_cent, repeticao),
    CHECK ((categoria_id IS NULL) = (origem IS NULL))
);
CREATE INDEX extrato_movimentos_mes ON extrato_movimentos (data_operacao);
INSERT INTO "categorias" VALUES('conta_corrente','Conta corrente','#8a94a0',1);
INSERT INTO "categorias" VALUES('credito','Créditos','#9b3d3d',11);
INSERT INTO "categorias" VALUES('cripto','Cripto','#c0508a',10);
INSERT INTO "categorias" VALUES('emergencia','Fundo de liberdade','#e0a030',3);
INSERT INTO "categorias" VALUES('imovel','Casa','#6d6875',12);
INSERT INTO "categorias" VALUES('investimento','Investimento','#2e8b57',6);
INSERT INTO "categorias" VALUES('numerario','Numerário','#a98467',9);
INSERT INTO "categorias" VALUES('p2p','P2P','#7a5bd6',5);
INSERT INTO "categorias" VALUES('poupanca','Poupança','#d2692e',7);
INSERT INTO "categorias" VALUES('reforma','Reforma','#2f5fb3',8);
INSERT INTO "categorias" VALUES('transito','Trânsito','#b8c0c8',2);
INSERT INTO "categorias" VALUES('viagens','Viagens','#2fa4c9',4);
INSERT INTO "extrato_grupos" VALUES(1,'receita','Trabalho',1);
INSERT INTO "extrato_grupos" VALUES(2,'receita','Estado',2);
INSERT INTO "extrato_grupos" VALUES(3,'receita','Outras',3);
INSERT INTO "extrato_grupos" VALUES(4,'despesa','Habitação',4);
INSERT INTO "extrato_grupos" VALUES(5,'despesa','Utilidades',5);
INSERT INTO "extrato_grupos" VALUES(6,'despesa','Alimentação',6);
INSERT INTO "extrato_grupos" VALUES(7,'despesa','Transportes',7);
INSERT INTO "extrato_grupos" VALUES(8,'despesa','Saúde',8);
INSERT INTO "extrato_grupos" VALUES(9,'despesa','Filhos',9);
INSERT INTO "extrato_grupos" VALUES(10,'despesa','Pessoal',10);
INSERT INTO "extrato_grupos" VALUES(11,'despesa','Lazer',11);
INSERT INTO "extrato_grupos" VALUES(12,'despesa','Casa e equipamento',12);
INSERT INTO "extrato_grupos" VALUES(13,'despesa','Finanças',13);
INSERT INTO "extrato_grupos" VALUES(14,'despesa','Outros',14);
INSERT INTO "extrato_grupos" VALUES(15,'poupanca','Investimento',15);
INSERT INTO "extrato_grupos" VALUES(16,'poupanca','Reforma',16);
INSERT INTO "extrato_grupos" VALUES(17,'poupanca','Poupança',17);
INSERT INTO "extrato_grupos" VALUES(18,'poupanca','Dívida',18);
INSERT INTO "extrato_grupos" VALUES(19,'interno','Contas próprias',19);
INSERT INTO "extrato_grupos" VALUES(20,'interno','Numerário',20);
INSERT INTO "extrato_grupos" VALUES(21,'interno','Trabalho',21);
INSERT INTO "extrato_categorias" VALUES(1,1,'Salário 1',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(2,1,'Salário 2',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(3,1,'Subsídios/prémios',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(4,2,'Reembolso de IRS',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(5,2,'Abono de família',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(6,3,'Reembolsos',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(7,3,'Transferências recebidas',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(8,3,'Outras receitas',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(9,4,'Prestação crédito habitação',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(10,4,'Seguro multifunções',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(11,4,'Condomínio',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(12,4,'IMI',NULL,NULL,1,4);
INSERT INTO "extrato_categorias" VALUES(13,4,'Manutenção/obras',NULL,NULL,1,5);
INSERT INTO "extrato_categorias" VALUES(14,5,'Luz',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(15,5,'Gás',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(16,5,'Água',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(17,5,'Net+TV+telemóveis',NULL,NULL,1,4);
INSERT INTO "extrato_categorias" VALUES(18,6,'Mercearia',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(19,6,'Restaurantes e cafés',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(20,6,'Takeaway/entregas',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(21,7,'Prestação crédito automóvel',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(22,7,'Combustível',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(23,7,'Portagens/Via Verde',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(24,7,'Estacionamento',NULL,NULL,1,4);
INSERT INTO "extrato_categorias" VALUES(25,7,'Seguro/IUC/manutenção auto',NULL,NULL,1,5);
INSERT INTO "extrato_categorias" VALUES(26,7,'Transportes públicos',NULL,NULL,1,6);
INSERT INTO "extrato_categorias" VALUES(27,8,'Farmácia',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(28,8,'Consultas e exames',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(29,8,'Seguro de saúde',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(30,9,'Creche/escola',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(31,9,'Atividades',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(32,9,'Roupa e outros',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(33,10,'Vestuário',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(34,10,'Cuidados pessoais',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(35,10,'Desporto',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(36,11,'Viagens',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(37,11,'Subscrições',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(38,11,'Saídas e cultura',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(39,11,'Ofertas',NULL,NULL,1,4);
INSERT INTO "extrato_categorias" VALUES(40,12,'Mobiliário',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(41,12,'Eletrodomésticos',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(42,12,'Compras online',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(43,13,'Comissões bancárias',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(44,13,'Impostos',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(45,13,'Pagamento do cartão de crédito',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(46,14,'Outras despesas',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(47,15,'Corretora A',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(48,15,'Corretora B',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(49,16,'PPR A',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(50,16,'PPR B',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(51,17,'Plataforma P2P',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(52,17,'Conta poupança',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(53,17,'Certificados de Aforro',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(54,17,'Conta de viagens',NULL,NULL,1,4);
INSERT INTO "extrato_categorias" VALUES(55,18,'Amortização de capital',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(56,19,'Para conta intermédia A',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(57,19,'Para conta intermédia B',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(58,19,'De outras contas próprias',NULL,NULL,1,3);
INSERT INTO "extrato_categorias" VALUES(59,20,'Levantamento para casa',NULL,NULL,1,1);
INSERT INTO "extrato_categorias" VALUES(60,20,'Depósito de numerário',NULL,NULL,1,2);
INSERT INTO "extrato_categorias" VALUES(61,21,'Despesas a reembolsar',NULL,NULL,1,1);
PRAGMA user_version = 11;
