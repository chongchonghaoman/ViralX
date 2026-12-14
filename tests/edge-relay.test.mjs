import {readFile} from "node:fs/promises";
import assert from "node:assert/strict";
import test from "node:test";
const code = (await readFile(new URL("../edge-functions/api/[[default]].js", import.meta.url), "utf8"))
  .replace("__VIRALX_WORKER_ORIGIN__", "https://worker.example");
const relay = (await import("data:text/javascript;base64," + Buffer.from(code).toString("base64"))).default;
const call = (path, options) => relay({request:new Request("https://viralx.metrolabs.mobi" + path, options)});

test("the edge relay forwards job cursors and session keys only to the fixed Worker", async t => {
  const upstream = t.mock.method(globalThis, "fetch", async () => new Response('{"ok":true}'));
  const res = await call("/api/jobs/abcdefghijklmnopqrstuvwx/events?after=3&other=no", {
    headers: {"X-ViralX-Model-Key":"session", "Cookie":"private", "Authorization":"secret"},
  });
  const [url, options] = upstream.mock.calls[0].arguments;
  assert.equal(url, "https://worker.example/api/jobs/abcdefghijklmnopqrstuvwx/events?after=3");
  assert.equal(options.headers.get("X-ViralX-Model-Key"), "session");
  assert.equal(options.headers.get("Cookie"), null);
  assert.equal(options.headers.get("Authorization"), null);
  assert.equal(res.headers.get("Cache-Control"), "no-store");
  assert.equal((await res.json()).ok, true);
});
test("no local admin endpoints and no cross-site posts", async () => {
  assert.equal((await call("/api/settings")).status, 404);
  assert.equal((await call("/api/jobs", {method:"POST",headers:{Origin:"https://other.example"}})).status, 403);
});
test("a missing worker returns an actionable error, not a ready status", async t => {
  t.mock.method(globalThis, "fetch", async () => { throw new Error("private connection detail"); });
  const res = await call("/api/health");
  assert.equal(res.status, 503);
  assert.match((await res.json()).message, /本地拉片工作台/);
});
