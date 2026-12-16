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
  const upstream = t.mock.method(globalThis, "fetch", async () => { throw new Error("private connection detail"); });
  const res = await call("/api/health");
  assert.equal(res.status, 503);
  assert.equal(upstream.mock.callCount(), 3);
  assert.match((await res.json()).message, /本地拉片工作台/);
});

test("a transient upstream failure does not incorrectly mark a healthy worker offline", async t => {
  let attempt = 0;
  t.mock.method(globalThis, "fetch", async () => {
    if (++attempt === 1) return new Response("bad gateway", {status:502});
    return Response.json({runtime:"worker", analysis_ready:true});
  });
  const res = await call("/api/health");
  assert.equal(res.status, 200);
  assert.equal((await res.json()).analysis_ready, true);
  assert.equal(attempt, 2);
});

test("retrying an uncertain job submission reuses one relay-generated ID with the same body", async t => {
  const received = [];
  const opts = {method:"POST", body:'{"keyword":"light"}', headers:{"X-ViralX-Submission":"a".repeat(32)}};
  t.mock.method(globalThis, "fetch", async (url, {headers, body}) => {
    received.push([url,headers.get("X-ViralX-Submission"),new TextDecoder().decode(body)]);
    if (received.length === 1) throw new Error("reply lost");
    return Response.json({status:"accepted"}, {status:202});
  });
  assert.equal((await call("/api/jobs",opts)).status, 202);
  assert.equal(received.length, 2);
  assert.deepEqual(received[0], received[1]);
  assert.match(received[0][1], /^[a-f0-9]{32}$/);
  assert.notEqual(received[0][1], "a".repeat(32));
  assert.equal(received[0][2], opts.body);
  assert.equal((await call("/api/jobs",opts)).status, 202);
  assert.notEqual(received[0][1], received[2][1]);
});

test("preserve quota errors and never replay non-idempotent POSTs or follow redirects", async t => {
  for (const [path, method, code, expected] of [
    ["/api/jobs","POST",409,409], ["/api/jobs","POST",429,429],
    ["/api/keywords","GET",403,403], ["/api/health","GET",302,503],
    ["/api/analyze","POST",502,503], ["/api/generate_variants","POST",503,503],
  ]) {
    const fetch = t.mock.method(globalThis, "fetch", async () => new Response("{}",{status:code}));
    assert.equal((await call(path,{method})).status, expected);
    assert.equal(fetch.mock.callCount(), 1);
    fetch.mock.restore();
  }
});
