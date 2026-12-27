from typing import Any

from fastapi import APIRouter

api = APIRouter()


@api.get("/")
async def hello():
    return {"hello": "world"}


@api.get("/items/{id}")
async def item(id: int, name: str):
    return {"id": id, "name": name}


@api.post("/echo")
async def echo(body: dict[str, Any]):
    return body
