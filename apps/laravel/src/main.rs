//! The benchmark API on Laravel Rust. Usage: bench-laravel serve
//! SERVER_PORT and TOKIO_WORKER_THREADS set the port and the number of threads.
use std::process::ExitCode;

use laravel::Application;
use laravel::prelude::*;
use serde::Serialize;
use serde_json::Value;

#[derive(Serialize)]
struct Hello {
    hello: &'static str,
}

#[laravel::query]
struct ItemQuery {
    name: String,
}

#[derive(Serialize)]
struct Item {
    id: i64,
    name: String,
}

async fn hello() -> Json<Hello> {
    Json(Hello { hello: "world" })
}

async fn item(Params(id): Params<i64>, Query(query): Query<ItemQuery>) -> Json<Item> {
    Json(Item { id, name: query.name })
}

async fn echo(request: Request) -> laravel::Result<Json<Value>> {
    Ok(Json(request.json()?))
}

fn routes(route: &mut Router) {
    route.get("/", hello);
    route.get("/items/{id}", item);
    route.post("/echo", echo);
}

fn main() -> ExitCode {
    Application::configure()
        .with_routing(|routing, _| {
            routing.api(routes).api_prefix("/");
        })
        // The load generator calls the server by its IP address, not by a domain name.
        .with_middleware(|middleware, _| {
            middleware.trust_hosts(["*"]);
        })
        .run()
}
