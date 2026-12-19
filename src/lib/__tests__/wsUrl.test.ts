import assert from "node:assert/strict";
import test from "node:test";
import { buildCameraWsUrl } from "../wsUrl.ts";

test("same-origin relative /api converts to ws/wss based on window location", () => {
  assert.equal(
    buildCameraWsUrl("/api", 7, { protocol: "http:", host: "localhost:5173" }),
    "ws://localhost:5173/api/ws/cameras/7",
  );
  assert.equal(
    buildCameraWsUrl("/api", 7, { protocol: "https:", host: "app.example.com" }),
    "wss://app.example.com/api/ws/cameras/7",
  );
});

test("cross-origin VITE_API_BASE_URL overrides window host and converts protocol", () => {
  assert.equal(
    buildCameraWsUrl("http://127.0.0.1:8000/api", 3, { protocol: "http:", host: "localhost:5173" }),
    "ws://127.0.0.1:8000/api/ws/cameras/3",
  );
  assert.equal(
    buildCameraWsUrl("https://api.example.com/v1/api/", 5, { protocol: "https:", host: "app.example.com" }),
    "wss://api.example.com/v1/api/ws/cameras/5",
  );
});

test("short-lived WebSocket ticket is URL-encoded without leaking whitespace or reserved chars", () => {
  assert.equal(
    buildCameraWsUrl(
      "https://api.example.com/api",
      12,
      { protocol: "https:", host: "app.example.com" },
      "abc+def/123=",
    ),
    "wss://api.example.com/api/ws/cameras/12?ticket=abc%2Bdef%2F123%3D",
  );
});
