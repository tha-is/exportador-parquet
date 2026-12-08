# Exportador de processos para Power BI

Rotina em Python que lê uma tabela de processos (notas fiscais e pagamentos) de um banco **MySQL/MariaDB** e grava **um arquivo Parquet por ano**, em uma pasta que alimenta um relatório do **Power BI**.

O projeto resolve três problemas de uma carga simples: filtros de ano escritos à mão que deixam de valer quando o ano vira, reexportação diária de dados históricos que não mudam e arquivos gravados pela metade quando uma execução falha.

## Como funciona

```text
MySQL / MariaDB
      │  exportar_processos.py (consulta filtrada por competência)
      ▼
output/anual/processos_AAAA.parquet     (um arquivo por ano)
      │  robocopy (só o que mudou)
      ▼
Pasta do servidor  ──►  Power BI (Power Query lê a pasta)
```

1. **Escolhe os anos a exportar.** O ano corrente sempre; anos sem arquivo são criados; o ano anterior é refeito só nos primeiros meses do ano (padrão: janeiro a março), para absorver lançamentos tardios. Anos fechados não são tocados.
2. **Monta o filtro de competência.** A coluna `competencia` é texto no formato `MM/AAAA`. O script gera as 12 competências do ano (`01/2026` a `12/2026`) e as passa como parâmetro (`competencia IN :comps`).
3. **Lê em blocos.** A consulta é executada com `chunksize`, e cada bloco é escrito no Parquet sem carregar a tabela inteira na memória.
4. **Grava com segurança.** O arquivo é escrito como `.tmp` e só substitui o definitivo no fim. Se a consulta falhar, o arquivo anterior permanece. Se o ano vier vazio, ele também não é sobrescrito.
5. **Confere o formato da competência.** Avisa quando existem linhas fora do padrão `MM/AAAA` ou fora da faixa de anos, que nenhum arquivo conteria.
6. **Registra tudo em log** (`logs/`) e termina com código de erro quando algum ano falha, para o agendador perceber.

## Decisões de projeto

| Decisão | Motivo |
| --- | --- |
| Um Parquet por ano | Anos fechados não são reexportados, e os arquivos não se sobrepõem no Power BI |
| Filtro `IN` com as competências geradas, e não `LIKE '%/2026%'`. A consulta utilizada por mim nesse código utiliza uma coluna em texto para filtrar a data que está no formato `MM/YYYY`.| Não há ano escrito à mão para vencer, e a igualdade permite ao banco usar índice |
| Consulta em arquivo `.sql` | A regra de negócio fica fora do código e pode ser revisada sem mexer no Python |
| Credenciais só no `.env` | Nada sensível no repositório |
| Gravação via `.tmp` | O Power BI nunca encontra um arquivo pela metade |
| Execução idempotente | Rodar duas vezes no mesmo dia produz o mesmo resultado |

## Estrutura

```text
exportador_contratos/
├── exportar_processos.py        # script principal
├── rotina_diaria.bat            # exportação + cópia para a pasta do servidor (Windows)
├── requirements.txt
├── queries/
│   ├── processos.example.sql    # modelo da consulta (versionado)
│   └── processos.sql            # consulta real (fora do Git)
├── output/anual/                # parquets gerados (fora do Git)
└── logs/                        # logs de execução (fora do Git)
```

## Instalação

Requer Python 3.10 ou superior.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Configuração

1. Copie `.env.example` para `.env` e preencha a conexão. O usuário deve ter apenas permissão de leitura.

   | Variável | Obrigatória | Descrição |
   | --- | --- | --- |
   | `DB_HOST`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Sim | Conexão com o banco |
   | `DB_PORT` | Não (altere o 3306) | Porta |
   | `DB_SSLMODE` | Não | Caminho do certificado, se o servidor exigir SSL |

2. Copie `queries/processos.example.sql` para `queries/processos.sql` e ajuste colunas e filtros. A consulta precisa manter `competencia IN :comps`.
3. Ajuste as constantes no topo de `exportar_processos.py`: `TABELA`, `PREFIXO`, `ANO_INICIAL` e `MESES_REPROCESSO_ANO_ANTERIOR`.

## Uso

```powershell
.\.venv\Scripts\python.exe exportar_processos.py                 # automático
.\.venv\Scripts\python.exe exportar_processos.py --anos 2025 2026
```

## Agendamento (Windows)

O `rotina_diaria.bat` roda a exportação e copia para a pasta do servidor apenas os arquivos modificados nos últimos 2 dias, ou seja, o ano corrente. Ajuste `cd /d` e `DESTINO` e crie a tarefa no Agendador de Tarefas. O resultado de cada execução fica em `logs/rotina_diaria.log`.

## Cuidados com o Power BI

- A pasta lida pelo Power Query deve conter **somente** os parquets anuais, sem subpastas nem arquivos `.tmp`.
- Cada ano existe uma única vez na pasta. Depois da primeira atualização, compare o total de linhas do modelo com a soma das linhas dos arquivos.

## Segurança

`.env`, a consulta real, os dados exportados e os logs estão no `.gitignore` e não devem ser versionados. O repositório contém apenas o código, um modelo de consulta e um modelo de configuração.

## Limitações e próximos passos

- Exportação completa do ano (e não incremental por mês). Para tabelas muito grandes, dá para filtrar por competência dentro do ano.
- A lista de empresas e de status da consulta é uma regra fixa. O ideal é mantê-la em uma tabela de cadastro no banco.
- Testes automatizados para a seleção de anos e para o filtro de competências.