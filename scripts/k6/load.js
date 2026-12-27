// A gentle load test that anyone can run against one server:
//   k6 run -e URL=http://127.0.0.1:8000 -e RATE=500 -e DURATION=30s scripts/k6/load.js
// Each iteration calls all three endpoints and checks the answers.
import http from "k6/http";
import { check } from "k6";

const url = __ENV.URL || "http://127.0.0.1:8000";

export const options = {
  scenarios: {
    api: {
      executor: "constant-arrival-rate",
      rate: Number(__ENV.RATE || 500),
      timeUnit: "1s",
      duration: __ENV.DURATION || "30s",
      preAllocatedVUs: 50,
      maxVUs: 500,
    },
  },
  thresholds: { checks: ["rate==1"], http_req_failed: ["rate==0"] },
};

const body = JSON.stringify({ id: 7, name: "Ada Lovelace", tags: ["math", "engines"], notes: "x".repeat(900) });
const json = { headers: { "Content-Type": "application/json" } };

export default function () {
  check(http.get(`${url}/`), { "GET /": (r) => r.json("hello") === "world" });
  check(http.get(`${url}/items/7?name=Ada`, { tags: { name: "/items/{id}" } }), {
    "GET /items/7": (r) => r.json("id") === 7 && r.json("name") === "Ada",
  });
  check(http.post(`${url}/echo`, body, json), {
    "POST /echo": (r) => r.json("notes").length === 900,
  });
}
