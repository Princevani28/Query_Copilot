# agents/ - LangGraph multi-agent pipeline

Hub-and-spoke: every worker returns to the **supervisor**, which deterministically chooses the next step.

| File | Role |
|---|---|
| `state.py` | Typed `GraphState` |
| `supervisor.py` | Routing, retry limits, step cap, stop/reject |
| `graph.py` | Graph assembly + `initial_state()` (resets all flags per request) |
| `deps.py` | `AgentDeps` injected into agents (easy to fake in tests) |
| `tools.py` | Pydantic-validated tools: schema, validate, cache lookup, EXPLAIN dry run |
| `voice_agent.py` | Speech-to-text |
| `input_guard_agent.py` | Input guardrails |
| `intent_agent.py` | `SQL / PYTHON_CODE / INVALID` + confidence |
| `schema_agent.py` | Connected DB: role-filtered context, rejects forbidden tables. General mode: uses the user's own schema description, no DB call |
| `cache_agent.py` | Answer cache lookup |
| `generators.py` | SQL/Python generation, prompts, code extraction |
| `validator_agent.py` | Runs validators, replaces SQL with the sanitised version |
| `self_correction_agent.py` | Feeds validator errors back, bounded by `MAX_RETRIES` |
| `output_guard_agent.py` | Output scan |
| `response_agent.py` | Final response, explanation, cache write |

Add an agent: write `async def my_agent(state, d) -> dict`, register it in `WORKERS` (graph.py) and add a branch in `decide_next` (supervisor.py).
