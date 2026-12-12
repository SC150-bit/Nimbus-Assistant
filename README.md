# Agentic RAG Platform

A small chat service that answers company-policy questions from a folder of markdown docs. The model (Gemini) decides when to search the docs, do a calculation or look up an order, and every answer is cited and checked before it goes back to the user.

No API key? It still runs. It falls back to a rule-based mock so you can click around, run the tests and the eval without any setup.

```bash
docker compose up --build              # http://localhost:8000, offline mock
GEMINI_API_KEY=... docker compose up   # same, but with Gemini
```

Get a key at https://aistudio.google.com/apikey.

## How a question is handled

```mermaid
flowchart LR
  U[Browser] --> API[FastAPI /chat]
  API --> IG{Input checks<br/>injection, PII}
  IG -->|blocked| U
  IG --> AG[Agent loop]
  AG <--> LLM[Gemini<br/>or offline mock]
  AG --> T1[search_knowledge_base]
  AG --> T2[calculate]
  AG --> T3[get_order_status]
  T1 --> R[(TF-IDF index)]
  AG --> OG{Output checks<br/>PII, groundedness}
  OG --> U
```

1. The question is checked for prompt-injection patterns and any PII is masked.
2. The model gets the question plus three tool definitions and can call them for up to 5 rounds.
3. The final answer is scrubbed for PII and scored for groundedness (how many of its words appear in the tool output). If the score is under the threshold the answer is replaced with a refusal.

The UI shows all of that in the right-hand panel for whichever answer you select.

## Configuration

| Variable | Default | |
|---|---|---|
| `GEMINI_API_KEY` | empty | `GOOGLE_API_KEY` also works. Empty means offline mock |
| `LLM_MODEL` | `gemini-3.8-flash` | any Gemini model that supports function calling |
| `MAX_AGENT_STEPS` | 5 | model calls per question |
| `RETRIEVAL_TOP_K` / `RETRIEVAL_MIN_SCORE` | 3 / 0.08 | |
| `GROUNDING_THRESHOLD` | 0.4 | below this the answer is blocked |
| `MAX_INPUT_CHARS` | 2000 | |
| `DOCS_DIR` | `data/docs` | folder of `.md` files, split on `##` headings |

Google retires Gemini models fairly often, so if the API returns a 404 for the model, check the current names in the Gemini docs and set `LLM_MODEL`.

## Running it

```bash
# local
pip install -r requirements-dev.txt
export GEMINI_API_KEY=...    # skip this to use the mock
make run                     # uvicorn with reload on :8000
make test
make eval

# kubernetes (kind)
make k8s-up
kubectl -n agentic-rag create secret generic gemini --from-literal=api-key=<your-gemini-key>
kubectl -n agentic-rag rollout restart deploy/agentic-rag
kubectl -n agentic-rag port-forward svc/agentic-rag 8000:80
```

```bash
curl -s localhost:8000/chat -H 'content-type: application/json' \
  -d '{"message":"How many days of annual leave do I get?"}' | jq
```

If Gemini rejects a request (bad key, quota) `/chat` returns a 502 with the reason and the UI shows it in the conversation.

## Layout

```
app/
  main.py         FastAPI routes, metrics
  agent.py        the loop described above
  llm.py          GeminiLLM and MockLLM
  tools.py        tool schemas and implementations
  rag.py          chunking and TF-IDF search
  guardrails.py   injection, PII, groundedness
  mcp_server.py   the same tools over MCP
  static/         index.html, style.css, app.js
data/docs/        the knowledge base
eval/             golden questions and the scoring script
k8s/              deployment, service, hpa, pdb, ingress, ...
tests/
```

`llm.py` is the only file that knows about Gemini. The agent keeps its history in a small format of its own and `GeminiLLM` converts it, so supporting another provider means writing one more class like it.

One Gemini-specific detail: Gemini 3 models attach "thought signatures" to function calls and expect them back on the next request. The agent keeps the model's turn exactly as it came back and sends that same object again instead of rebuilding it.

## Evaluation

`python -m eval.run_eval` runs the 16 questions in `eval/golden.json` (policy lookups, orders, maths, an out-of-scope question, an injection attempt, a PII case) and writes `eval/REPORT.md`. It exits non-zero if any metric falls below 0.9 (groundedness: 0.6), and CI runs it on every push.

The numbers in the committed report come from the offline mock, so they only show the pipeline works. Run it with a key to see how Gemini does.

## MCP

```json
{"mcpServers": {"nimbus-knowledge": {"command": "python", "args": ["-m", "app.mcp_server"], "cwd": "/path/to/agentic-rag-platform"}}}
```

## Known limits

- Retrieval is TF-IDF, which is fine for four short documents and weak on paraphrased questions. Embeddings plus a vector store would be the next step.
- Groundedness is word overlap. It catches invented answers but can't tell whether a grounded-looking one is actually right.
- Each question is handled on its own; earlier turns aren't sent back to the model.
- The order data is a hard-coded dict in `tools.py`.
