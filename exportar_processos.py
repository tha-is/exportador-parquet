r"""
Exporta a consulta de processos do MySQL/MariaDB em um parquet por ano de competência (MM/AAAA).

Uso (na pasta do projeto):
    .\.venv\Scripts\python.exe exportar_processos.py                 # automático
    .\.venv\Scripts\python.exe exportar_processos.py --anos 2025 2026

Regras:
- A consulta fica em queries/processos.sql e precisa conter "competencia IN :comps".
- Credenciais só no .env (nunca no código).
- Cada ano vira output/anual/processos_AAAA.parquet. Anos fechados não são reexportados.
- Gravação por arquivo .tmp: se algo falhar, o arquivo existente fica como está.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from dotenv import load_dotenv
from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.sql.elements import TextClause

# ------------------------------------------------------------------ configuração (altere aqui)
SQL_FILE = Path("queries/processos.sql")
TABELA = "processos"                  # usada só na conferência do formato da competência
PREFIXO = "processos"                 # nome dos arquivos: processos_AAAA.parquet
ANO_INICIAL = 2025                    # primeiro ano a exportar
MESES_REPROCESSO_ANO_ANTERIOR = 3     # de janeiro a março, refaz também o ano anterior
DESTINO_DIR = Path("output/anual")
LOG_DIR = Path("logs")
CHUNKSIZE = 200_000
COMPRESSION = "snappy"
# ------------------------------------------------------------------

log = logging.getLogger("exportar_processos")


def configurar_log() -> None:
    LOG_DIR.mkdir(exist_ok=True)
    arquivo = LOG_DIR / f"exportar_processos_{datetime.now():%Y%m%d_%H%M%S}.log"
    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%Y-%m-%d %H:%M:%S")
    log.setLevel(logging.INFO)
    for h in (logging.FileHandler(arquivo, encoding="utf-8"), logging.StreamHandler(sys.stdout)):
        h.setFormatter(fmt)
        log.addHandler(h)


def make_engine():
    url = URL.create(
        "mysql+pymysql",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ["DB_HOST"],
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.environ["DB_NAME"],
        query={"charset": "utf8mb4"},
    )
    connect_args = {}
    if os.getenv("DB_SSL_MODE"):                     # só se o servidor exigir SSL com certificado
        connect_args["ssl"] = {"ca": os.environ["DB_SSL_MODE"]}
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True)


def carregar_sql() -> TextClause:
    if not SQL_FILE.exists():
        raise SystemExit(f"Consulta não encontrada: {SQL_FILE}. "
                         "Copie queries/processos.example.sql para queries/processos.sql e ajuste.")
    sql = SQL_FILE.read_text(encoding="utf-8").strip().rstrip(";")
    if ":comps" not in sql:
        raise SystemExit("A consulta precisa conter 'competencia IN :comps'.")
    return text(sql).bindparams(bindparam("comps", expanding=True))


def arquivo_do_ano(ano: int) -> Path:
    return DESTINO_DIR / f"{PREFIXO}_{ano}.parquet"


def definir_anos(args: argparse.Namespace) -> list[int]:
    if args.anos:
        return sorted(set(args.anos))
    hoje = date.today()
    anos = []
    for ano in range(ANO_INICIAL, hoje.year + 1):
        refazer = (
            ano == hoje.year
            or not arquivo_do_ano(ano).exists()
            or (ano == hoje.year - 1 and hoje.month <= MESES_REPROCESSO_ANO_ANTERIOR)
        )
        if refazer:
            anos.append(ano)
    return anos


def conferir_formato(engine) -> None:
    """Avisa sobre linhas (da tabela inteira, antes dos filtros) que nenhum arquivo anual conteria."""
    sql = text(
        f"select count(*) from {TABELA} where competencia is null "
        "or competencia not regexp '^[0-9]{2}/[0-9]{4}$' "
        "or cast(right(competencia, 4) as unsigned) not between :ini and :fim"
    )
    with engine.connect() as con:
        n = con.execute(sql, {"ini": ANO_INICIAL, "fim": date.today().year}).scalar()
    if n:
        log.warning("  %s linhas da tabela inteira têm competencia nula, fora do padrão MM/AAAA "
                    "ou fora de %s-%s (podem não ser relevantes, por causa dos filtros da consulta).",
                    f"{n:,}", ANO_INICIAL, date.today().year)


def exportar_ano(engine, sql: TextClause, ano: int) -> int:
    DESTINO_DIR.mkdir(parents=True, exist_ok=True)
    destino = arquivo_do_ano(ano)
    temp = destino.with_suffix(".parquet.tmp")
    comps = [f"{m:02d}/{ano}" for m in range(1, 13)]

    total, writer, schema = 0, None, None
    try:
        with engine.connect() as con:
            for df in pd.read_sql_query(sql, con, params={"comps": comps}, chunksize=CHUNKSIZE):
                bloco = pa.Table.from_pandas(df, preserve_index=False)
                if writer is None:
                    # coluna toda nula no primeiro bloco vira texto, para o tipo não ficar "null"
                    schema = pa.schema([pa.field(f.name, pa.string() if pa.types.is_null(f.type) else f.type)
                                        for f in bloco.schema])
                    writer = pq.ParquetWriter(temp, schema, compression=COMPRESSION)
                writer.write_table(bloco.cast(schema))
                total += bloco.num_rows
                log.info("  %s: %s linhas lidas", ano, f"{total:,}")
    except Exception:
        if writer is not None:
            writer.close()
        temp.unlink(missing_ok=True)
        raise
    if writer is not None:
        writer.close()

    if total == 0:
        temp.unlink(missing_ok=True)
        log.warning("  %s: nenhuma linha no banco; arquivo existente mantido.", ano)
        return 0
    temp.replace(destino)
    log.info("  %s gravado (%s linhas).", destino.name, f"{total:,}")
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--anos", nargs="*", type=int, help="anos a exportar (padrão: automático)")
    args = parser.parse_args()

    load_dotenv()
    configurar_log()
    sql = carregar_sql()
    engine = make_engine()

    anos = definir_anos(args)
    log.info("Anos a exportar: %s", ", ".join(map(str, anos)) or "nenhum")
    conferir_formato(engine)

    erros = 0
    for ano in anos:
        log.info("ETAPA: exportando %s", ano)
        try:
            exportar_ano(engine, sql, ano)
        except Exception as erro:
            erros += 1
            log.error("  Falha em %s: %s", ano, str(erro).splitlines()[0])
    if erros:
        raise SystemExit(1)


if __name__ == "__main__":
    main()