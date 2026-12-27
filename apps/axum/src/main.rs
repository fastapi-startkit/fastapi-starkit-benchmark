// The benchmark API on Axum (Tokio and Hyper). Usage: bench-axum PORT THREADS
use axum::{
    extract::{Path, Query},
    routing::{get, post},
    serve::ListenerExt,
    Json, Router,
};
use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Serialize)]
struct Hello { hello: &'static str }

#[derive(Serialize)]
struct Item { id: i64, name: String }

#[derive(Deserialize)]
struct ItemQuery { name: String }

async fn hello() -> Json<Hello> { Json(Hello { hello: "world" }) }

async fn item(Path(id): Path<i64>, Query(query): Query<ItemQuery>) -> Json<Item> {
    Json(Item { id, name: query.name })
}

async fn echo(Json(body): Json<Value>) -> Json<Value> { Json(body) }

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let port: u16 = args[1].parse().unwrap();
    let threads: usize = args[2].parse().unwrap();
    let mut builder = if threads == 1 {
        tokio::runtime::Builder::new_current_thread()
    } else {
        let mut b = tokio::runtime::Builder::new_multi_thread();
        b.worker_threads(threads);
        b
    };
    builder.enable_all().build().unwrap().block_on(async move {
        let app = Router::new()
            .route("/", get(hello))
            .route("/items/{id}", get(item))
            .route("/echo", post(echo));
        let listener = tokio::net::TcpListener::bind(("0.0.0.0", port)).await.unwrap();
        axum::serve(listener.tap_io(|s| { let _ = s.set_nodelay(true); }), app).await.unwrap();
    });
}
