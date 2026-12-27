"""The benchmark API on FastAPI."""
from typing import Any

from fastapi import FastAPI

app = FastAPI()


@app.get("/")
async def hello():
    return {"hello": "world"}


@app.get("/items/{id}")
async def item(id: int, name: str):
    return {"id": id, "name": name}


@app.post("/echo")
async def echo(body: dict[str, Any]):
    return body
