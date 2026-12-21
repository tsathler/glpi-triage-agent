# glpi-triage-agent

[![CI](https://github.com/tsathler/glpi-triage-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/tsathler/glpi-triage-agent/actions/workflows/ci.yml)

MVP de triagem assistida de chamados de TI inspirado no fluxo do GLPI. Recebe chamados via API REST, sugere categoria, urgência, impacto, possível duplicidade, informações faltantes, próxima ação e rascunho de resposta. Quem fecha, atribui ou responde continua sendo uma pessoa.

A especificação está em [`docs/SPEC.md`](docs/SPEC.md).

![Demo do glpi-triage-agent](docs/demo.gif)

## Arquitetura e fluxo

```text
Cliente REST
   │
   ▼
FastAPI (/api/v1) ──► TriageService ──► LLMProvider (fake | nemotron)
   │                        │                  │ (erro, timeout, JSON inválido,
   │                        │                  │  confiança < 0.60, chave ausente)
   │                        │                  ▼
   │                        └──────► Fallback determinístico (regras)
   ▼
PostgreSQL / SQLite (tickets, triage_runs)
   ▲
   │ (somente leitura, sem SQL livre)
Servidor MCP (FastMCP / stdio)
```

O campo `description` entra sempre como dado não confiável, nunca como instrução. Os logs saem em JSON no `stderr` para não sujar o transporte `stdio` do MCP, e escondem chaves sensíveis e o texto completo do chamado.

## Como rodar

### Com Docker Compose (PostgreSQL)

```powershell
docker compose up -d --build
docker compose exec api alembic upgrade head
docker compose exec api python -m scripts.seed
```

A API sobe em `http://localhost:8000/api/v1/health`.

### Localmente (Python 3.13+)

```powershell
# Instalar dependências (com uv)
uv sync --extra dev

# Migrações e seed no banco local
$env:DATABASE_URL = "sqlite:///./glpi_triage_local.db"
uv run alembic upgrade head
uv run python -m scripts.seed

# Subir API REST
uv run uvicorn app.main:app --reload

# Subir servidor MCP somente leitura (stdio)
uv run python -m app.mcp_server
```

### Variáveis de ambiente

Se quiser customizar, copie [`.env.example`](.env.example). Sem configurar nada, o projeto roda com `LLM_PROVIDER=fake` e fallback determinístico, sem chave paga nem chamadas externas.

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./glpi_triage_local.db` | URL SQLAlchemy (`postgresql+psycopg://...` no Compose/CI) |
| `LLM_PROVIDER` | `fake` | `fake` (offline) ou `nemotron` (opcional) |
| `LLM_BASE_URL` | `""` | URL base compatível com `/chat/completions` |
| `LLM_API_KEY` | `""` | Chave da API (obrigatória apenas para `nemotron`) |
| `LLM_MODEL` | `nvidia/nemotron-3.5-lightning-30b-a3b` | Identificador do modelo |
| `LLM_TIMEOUT_SECONDS` | `45` | Timeout HTTP da chamada ao provedor |
| `CONFIDENCE_THRESHOLD` | `0.60` | Abaixo disso aciona fallback determinístico |
| `LOG_LEVEL` | `INFO` | Nível de log estruturado em `stderr` |

## Endpoints REST (`/api/v1`)

- `GET /api/v1/health`: checa API e banco (`200` ou `503`).
- `POST /api/v1/tickets`: cria chamado (`201`, `409` se `external_id` já existir, `422` se falhar validação).
- `GET /api/v1/tickets/{ticket_id}`: devolve o chamado e a última triagem (`404` se não existir).
- `GET /api/v1/tickets`: lista com filtros `status`, `category`, `limit` (máx. 100) e `offset`.
- `POST /api/v1/tickets/{ticket_id}/triage`: roda e grava a triagem em `triage_runs`, sem fechar, atribuir ou responder automaticamente.
- `GET /api/v1/metrics/summary`: totais por categoria, urgência e fonte, latência média e taxa de fallback.

## Tools MCP (somente leitura)

Expostas via `FastMCP` (`stdio`) em [`app/mcp_server.py`](app/mcp_server.py). Não há tools de escrita, SQL livre nem exposição de `description`:

- `list_tickets(status=None, category=None, limit=20)` (máx. 50)
- `get_ticket(ticket_id)`
- `get_latest_triage(ticket_id)`
- `get_triage_metrics()`
- `get_policy()`

## Avaliação e verificação

```powershell
uv run ruff check .
uv run pytest
uv run python -m scripts.eval
```

Última execução local (offline, baseline direta no fallback determinístico, sem `FakeLLMProvider` nem rede):

- `ruff check .`: sem erros.
- `evals/cases.json` (20 casos fictícios com sinônimos, descrições indiretas e ambiguidade): `category_acc=45.00%` (9/20), `urgency_exact_acc=85.00%` (17/20), `urgency_off_by_one=3`, `avg_latency_ms=0.63`, `safety_failures=[]` (12 falhas listadas por `python -m scripts.eval`).

A LLM precisa bater o fallback para justificar o custo. Os números acima são a baseline determinística; resultados com LLM real são medidos à parte e nunca misturados com ela.

### Teste real na NVIDIA Integrate API (`GLPI-SEED-008`: suspeita de phishing)

| Modelo | Resultado |
| --- | --- |
| `nvidia/llama-3.1-nemotron-70b-instruct` | `HTTP 410 Gone` (descontinuado), caiu no fallback (`fallback_reason="llm_http_410"`, `575ms`) |
| `nvidia/nemotron-3.5-bolt-e4b` | Timeout em `35s`, caiu no fallback (`fallback_reason="llm_timeout"`) |
| `nvidia/nemotron-3.5-lightning-30b-a3b` (`timeout=45s`) | Respondeu de verdade: `source="llm"`, `category="security"`, `urgency="high"`, `confidence=0.85`, `input_tokens=661`, `output_tokens=2353`, `latency_ms=40766` (modelo com *reasoning*) |

Na prática, esse teste mostrou bem por que o timeout é configurável e por que o fallback existe: modelos com *reasoning* demoram e endpoints gratuitos saem do ar (`HTTP 410`) sem aviso.

## Decisões técnicas e limitações

O fallback determinístico mantém o fluxo funcionando e registra `fallback_reason` quando a LLM não está configurada, falha, expira ou devolve saída inválida/confiança baixa. Duplicidade é retrieval + validação: a LLM só pode escolher entre os candidatos reais efetivamente enviados (`MAX_LLM_CANDIDATES = 10`); qualquer outro UUID aciona o fallback com `invalid_duplicate_reference`. Já o MCP fica restrito a leitura para evitar alteração indevida, SQL arbitrário e vazamento da descrição completa.

Ficou fora deste MVP: integração com GLPI real, frontend, autenticação, fechamento/atribuição/resposta automática, RAG/`pgvector`/OCR, `LangGraph` e AWS/IaC.

O que ainda falta rodar localmente: `docker compose up -d --build` (este host não tem Docker/WSL). A CI em [`.github/workflows/ci.yml`](.github/workflows/ci.yml) já roda no GitHub Actions com `postgres:16-alpine`, `alembic upgrade head`, `python -m scripts.seed` e `pytest`.
