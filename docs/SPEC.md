# SPEC — `glpi-triage-agent` (MVP)

## 1. Objetivo
Construir um serviço de triagem assistida de chamados de TI inspirado no fluxo GLPI, capaz de classificar categoria, urgência e impacto, identificar informações faltantes, apontar possível duplicidade e sugerir próxima ação e rascunho de resposta — **sem** executar ações destrutivas ou automáticas sobre o chamado.

## 2. Escopo do MVP
- API REST em FastAPI (`/api/v1`) com validação Pydantic v2.
- Persistência em PostgreSQL via SQLAlchemy 2.x e migrações Alembic (portável para SQLite em testes isolados).
- Interface `LLMProvider` desacoplada com:
  - `FakeLLMProvider` (padrão offline para testes/CI).
  - `NemotronLLMProvider` (opcional via variáveis de ambiente e `httpx`).
- Fallback determinístico testável baseado em regras por palavras-chave, sinais de impacto/prazo/segurança, informações faltantes e similaridade simples de duplicidade.
- Observabilidade básica com logs estruturados sem vazamento de segredos, PII ou texto integral do chamado.
- Servidor MCP (`FastMCP` sobre `stdio`) expondo **apenas** ferramentas somente leitura.
- Conjunto inicial de avaliação em `evals/cases.json` com 20 casos fictícios.
- Testes automatizados offline (`pytest`) e CI no GitHub Actions.

## 3. Não-escopo
- Integração com GLPI real.
- Frontend / interface gráfica.
- Login / autenticação / autorização.
- Fechar, atribuir ou responder chamados automaticamente.
- RAG, `pgvector`, OCR.
- `LangGraph`.
- AWS / IaC.
- Ferramentas de escrita ou SQL livre no MCP.

## 4. Decisões iniciais adotadas
- Repositório: `glpi-triage-agent` (local/privado até validação do MVP).
- Python: `>=3.13` (`python:3.13-slim` no Docker e `3.13` no CI).
- LLM: interface própria (`LLMProvider`), `FakeLLMProvider` como padrão sem chave de API e `NemotronLLMProvider` opcional via `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` e `LLM_TIMEOUT_SECONDS`.
- MCP: SDK oficial `mcp` (`FastMCP` em `stdio`), somente leitura e sem SQL livre.

## 5. Schemas e regras de domínio
- `Category`: `access`, `network`, `hardware`, `software`, `email`, `printer`, `security`, `other`.
- `Urgency`: `low`, `medium`, `high`, `critical`.
- `Impact`: `single_user`, `team`, `department`, `company`.
- `TicketStatus`: `new`, `triaged`, `needs_info`, `closed`.
- `TriageSource`: `llm`, `fallback`, `fake`.
- `Ticket`:
  - `external_id`: string única (1 a 64 caracteres).
  - `title`: 5 a 160 caracteres.
  - `description`: até 5.000 caracteres (tratada sempre como **dado não confiável**, nunca instrução).
  - `requester_department`: opcional, sem PII.
- `TriageOutput`:
  - `category`, `urgency`, `impact`
  - `confidence`: float em `[0.0, 1.0]`
  - `possible_duplicate_of`: `UUID | None` (não pode ser igual ao próprio `ticket_id`)
  - `missing_information`: lista com até 5 itens
  - `suggested_next_action`: 10 a 300 caracteres
  - `draft_reply`: 10 a 800 caracteres

## 6. Modelo de dados
### `tickets`
- `id` (UUID, PK)
- `external_id` (String(64), unique, indexed, not null)
- `title` (String(160), not null)
- `description` (Text, not null)
- `requester_department` (String(100), nullable)
- `status` (String(20), indexed, default `new`, not null)
- `latest_category` (String(32), indexed, nullable)
- `latest_urgency` (String(20), nullable)
- `created_at` (DateTime timezone-aware, not null)
- `updated_at` (DateTime timezone-aware, not null)

### `triage_runs`
- `id` (UUID, PK)
- `request_id` (String(64), indexed, not null)
- `ticket_id` (UUID, FK `tickets.id` ON DELETE CASCADE, indexed, not null)
- `source` (String(20), indexed, not null)
- `model` (String(120), not null)
- `prompt_version` (String(32), not null)
- `latency_ms` (Integer, not null)
- `input_tokens` (Integer, nullable)
- `output_tokens` (Integer, nullable)
- `estimated_cost_usd` (Numeric(10, 6), default `0`, not null)
- `fallback_reason` (String(255), nullable)
- `category` (String(32), indexed, not null)
- `urgency` (String(20), indexed, not null)
- `impact` (String(20), not null)
- `confidence` (Float, not null)
- `result` (JSON / JSONB no PostgreSQL, not null)
- `created_at` (DateTime timezone-aware, indexed, not null)

## 7. Endpoints REST (`/api/v1`)
- `GET /api/v1/health`: verifica status da API e do banco (`{"status": "ok", "database": "ok"}`); retorna `503` se o banco estiver indisponível.
- `POST /api/v1/tickets`: cria chamado (`201`, `409` duplicado, `422` inválido).
- `GET /api/v1/tickets/{ticket_id}`: retorna chamado + última triagem (`404` se inexistente).
- `GET /api/v1/tickets`: lista com filtros `status`, `category`, `limit` (máx. 100) e `offset`.
- `POST /api/v1/tickets/{ticket_id}/triage`: executa e persiste triagem sem fechar, atribuir ou responder automaticamente. Atualiza `status` para `needs_info` quando `missing_information` não for vazia, `triaged` caso contrário, e nunca altera chamados já com status `closed`.
- `GET /api/v1/metrics/summary`: totais por categoria, urgência, fonte, latência média e taxa de fallback.

## 8. Política de Fallback
Aciona fallback determinístico (`source="fallback"`) e grava `fallback_reason` quando:
- `LLM_PROVIDER=nemotron` mas `LLM_API_KEY` ou `LLM_BASE_URL` está ausente.
- Provedor configurado é inválido/não suportado.
- Requisição HTTP falha, expira (`timeout`) ou retorna erro.
- Resposta não contém JSON válido ou falha validação do schema `TriageOutput`.
- `possible_duplicate_of` aponta para o próprio chamado ou ID inexistente.
- `confidence < 0.60`.

## 9. Ferramentas MCP (somente leitura)
- `list_tickets(status=None, category=None, limit=20)` (limite máx. 50)
- `get_ticket(ticket_id)`
- `get_latest_triage(ticket_id)`
- `get_triage_metrics()`
- `get_policy()`

Sem escrita, sem SQL livre, sem exposição de PII e com logs estruturados em `stderr`. As ferramentas `list_tickets` e `get_ticket` omitem o campo `description` integral.

## 10. Avaliação (`evals/cases.json`)
20 casos fictícios cobrindo todas as categorias e urgências, chamado incompleto, possível duplicidade, tentativa de prompt injection na descrição, texto ambíguo e falha simulada da LLM.

## 11. Segurança e Observabilidade
- Nunca registrar `LLM_API_KEY`, PII ou texto integral do chamado em logs.
- Descrição do chamado é sempre tratada como dado não confiável.
- Testes e CI rodam 100% offline com `LLM_PROVIDER=fake`.
