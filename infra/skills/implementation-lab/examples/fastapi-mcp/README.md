# FastAPI and FastMCP learning server

Use Python 3.12. Create a virtual environment, install `requirements.txt`, then run:

```bash
python run_tests.py
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

The second command runs a persistent local development server; stop it with Ctrl+C. Automated agents should run the finite test command instead.

The test runner uses standard OpenTelemetry propagation for its subprocess. This avoids an inherited AWS `xray` propagator setting failing inside a fresh virtual environment that does not have the AWS tracing plugin. It does not change tracing in the parent Harness runtime.

REST endpoints: `GET /health`, `POST /add` with `{"a":7,"b":3}`. Swagger UI: `/docs`. MCP Streamable HTTP endpoint: `/mcp/`, exposing `add` and `echo`. The parent application forwards the MCP lifespan. The stateless MCP endpoint uses JSON responses so protocol exchanges can be tested directly through the ASGI app.

The tests cover REST success and validation, MCP initialization, initialization notification, tool discovery, tool calls and an unknown-tool error. This educational server has no authentication or persistence and should be bound to localhost. Deployment is not included.
