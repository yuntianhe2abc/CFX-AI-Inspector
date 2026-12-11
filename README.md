# CFX AI Inspector

A Python project that turns manufacturing event rules into executable checks. It helps engineers review Connected Factory Exchange (CFX) message flows and find sequence or consistency issues that are hard to spot in raw event logs.

## What it does

- **Research protocol rules.** Retrieve document excerpts, build context for individual CFX events, and follow related messages to investigate lifecycle and request–response relationships.
- **Draft Python validators.** Convert a rule and its event context into a candidate script. Check syntax, imports, and positive and negative test cases before saving the draft.
- **Validate event flows.** Run registered rules through FastAPI and return structured findings. A passing rule returns an empty list. A failed rule returns entries with a rule ID and an explanation.

```mermaid
flowchart LR
    A[Protocol documents and event samples] --> B[Document retrieval and event research]
    B --> C[Rule drafting]
    C --> D[Python validator and test cases]
    D --> E[Human review]
    E --> F[Deterministic event validation]
```

## Try the offline demo

The demo uses a synthetic lifecycle rule. It checks that each `WorkCompleted` event has a preceding `WorkStarted` with the same transaction ID. It needs only Python and runs without credentials.

```bash
python scripts/demo_validation.py
```

The script prints an empty list for the valid flow and a structured finding for the incomplete flow.

## Run the API

The project targets Python 3.12. Install the dependencies with uv, then start FastAPI from the repository root.

```bash
uv sync --locked --python 3.12
uv run python -m uvicorn main:app --app-dir src
```

Copy `.env.example` to `.env` first. Set `OPENAI_API_KEY` for LLM-backed endpoints. Configure `CFX_LLM_MODEL` and optionally `OPENAI_BASE_URL` for an OpenAI-compatible provider. For document research, copy the [retrieval configuration template](src/cfx_examiner/check_rag/document-api-config-cfx.example.yaml) to a private YAML file and set `CFX_DOCUMENT_CONFIG` to its path. The retrieval service needs a populated CFX document collection. Database and GitLab integrations are optional and configured separately. Keep the server local when drafting validators, since verification imports and executes generated Python.

Open the interactive API documentation at `http://127.0.0.1:8000/docs`. With the server running, try the registered demo rule against the sample flow.

```bash
uv run python scripts/t_validate_all_flow_api.py
```

| Endpoint | Purpose |
| --- | --- |
| `POST /validator/generate_script` | Draft a validator for a single rule |
| `POST /validator/validate_event_flow` | Validate a flow for a selected event |
| `POST /validator/validate_all_flow` | Run matching rules across a flow |

## Explore the code

| Area | Start here |
| --- | --- |
| Event research and retrieval | [Research stages](src/cfx_examiner/cfx_deep_research), [document retrieval](src/cfx_examiner/check_rag) |
| Drafting and verification | [Prompts](src/cfx_examiner/code_generator/validator_prompts.py), [orchestrator](src/cfx_examiner/code_generator/validator_orchestrator_agent.py) |
| Rule execution | [Validator service](src/cfx_examiner/code_generator/validator_service.py), [validator contract](src/cfx_examiner/code_generator/validator_contract.py) |
| API and examples | [FastAPI routes](api/routers/validator_api.py), [offline demo](scripts/demo_validation.py) |

**Stack** · Python · FastAPI · LangChain · LangGraph · Deep Agents · Pydantic
