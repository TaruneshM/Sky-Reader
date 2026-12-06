import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import viteConfig from "../vite.config.js";
import { resolveApiBase } from "../src/utils/apiBase.js";

test("the default browser URL is relative in every build, with a loopback Vite dev proxy", () => {
  assert.equal(resolveApiBase(), "");
  assert.equal(resolveApiBase("/api/"), "");
  const proxy = viteConfig.server.proxy;
  const rule = Object.keys(proxy).find((source) => new RegExp(source).test("/api/weather"));
  assert.equal(proxy[rule], "http://127.0.0.1:8000");
  assert.match("/api?check=1", new RegExp(rule));
  assert.equal(new RegExp(rule).test("/apiary"), false);
});

test("explicit public API URLs keep the proxy path and add the API prefix once", () => {
  for (const base of ["https://reader.example/proxy/", "https://reader.example/proxy/api/"]) {
    assert.equal(resolveApiBase(base) + "/api/auth/me", "https://reader.example/proxy/api/auth/me");
  }
  assert.equal(resolveApiBase("http://localhost:8000"), "http://localhost:8000");
  for (const invalid of ["//reader.example", "file:///tmp/api", "https://a:b@reader.example",
    "https://reader.example?token=fixture", "https://reader.example#fragment"]) {
    assert.throws(() => resolveApiBase(invalid), /public HTTP/);
  }
});

test("public routing reserves API errors for FastAPI and deep links for the SPA", () => {
  const config = JSON.parse(readFileSync(new URL("../../vercel.json", import.meta.url), "utf8"));
  const service = (path) => config.rewrites.find(({ source }) => new RegExp(`^${source}$`).test(path)).destination.service;
  for (const path of ["/api", "/api/", "/api/missing", "/api/auth/me", "/api/agent/chat"]) {
    assert.equal(service(path), "backend");
  }
  const [spa] = config.services.frontend.rewrites;
  assert.deepEqual(config.services.frontend.rewrites,
    JSON.parse(readFileSync(new URL("../vercel.json", import.meta.url), "utf8")).rewrites);
  for (const path of ["/", "/login", "/signup", "/chat", "/chat/example-id", "/preferences", "/apiary"]) {
    assert.equal(service(path), "frontend");
    assert.match(path, new RegExp(`^${spa.source}$`));
    assert.equal(spa.destination, "/index.html");
  }
  for (const path of ["/clouds/bank.webp", "/assets/index.js", "/src/main.jsx", "/@vite/client"]) {
    assert.doesNotMatch(path, new RegExp(`^${spa.source}$`));
  }
});
