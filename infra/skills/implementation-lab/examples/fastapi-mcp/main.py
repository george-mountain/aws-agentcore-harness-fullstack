from fastapi import FastAPI
from fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict


class Operands(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    a: float
    b: float


mcp = FastMCP("Learning calculator")


@mcp.tool
def add(a: float, b: float) -> float:
    """Add two numbers."""
    operands = Operands(a=a, b=b)
    return operands.a + operands.b


@mcp.tool
def echo(text: str) -> str:
    """Return the supplied text."""
    return text


mcp_app = mcp.http_app(path="/", json_response=True, stateless_http=True)
app = FastAPI(title="FastAPI + FastMCP learning server", lifespan=mcp_app.lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/add")
def add_numbers(operands: Operands) -> dict[str, float]:
    return {"result": operands.a + operands.b}


app.mount("/mcp", mcp_app)
