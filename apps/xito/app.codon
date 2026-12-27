# The benchmark API on Xito. Usage: bench-xito PORT WORKERS
# scripts/setup.sh builds it from inside a copy of the Xito repository.
import sys
from xito import JSON, JSONResponse, Route, Xito

async def hello(request):
    return JSONResponse({"hello": "world"})

async def item(request):
    body = JSON.object()
    body["id"] = int(request.path_params["id"])
    body["name"] = request.query_params["name"]
    return JSONResponse(body)

async def echo(request):
    return JSONResponse(await request.json())

app = Xito(routes=[
    Route("/", hello),
    Route("/items/{id:int}", item),
    Route("/echo", echo, methods=["POST"]),
])
app.run(host="0.0.0.0", port=int(sys.argv[1]), workers=int(sys.argv[2]))
