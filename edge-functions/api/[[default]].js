// Only the Worker owns credentials, media, and analysis state. This function
// forwards the public contract; it never runs a second inference pipeline.
const workerOrigin = "__VIRALX_WORKER_ORIGIN__";
const site = "https://viralx.metrolabs.mobi";
const headersToForward = [
  "Content-Type", "X-ViralX-Min-Likes", "X-ViralX-RapidAPI-Key", "X-ViralX-Model-Provider",
  "X-ViralX-Model-Protocol", "X-ViralX-Model-Key", "X-ViralX-Model-Base-URL",
  "X-ViralX-Model-Name", "X-ViralX-Shot-Threshold",
];
const routes = {
  GET: /^\/api\/(health|capabilities|keywords|jobs\/[\w-]{12,96}\/events|tasks\/[\w-]{24,96})$/,
  POST: /^\/api\/(analyze|jobs|(?:jobs\/)?tasks\/[\w-]{24,96}\/resume|generate_variants)$/,
};
const failure = (status, message) => new Response(JSON.stringify({status:"error", message}), {
  status, headers: {"Content-Type":"application/json; charset=utf-8", "Cache-Control":"no-store"},
});

export async function onRequest({request}) {
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/$/, "");
  const method = request.method;
  if (!routes[method]?.test(path)) return failure(404, "未找到此接口。");
  const origin = request.headers.get("Origin");
  if (origin && origin !== site && origin !== url.origin) return failure(403, "请求来源不匹配。");
  if (!workerOrigin.startsWith("https://")) return failure(503, "尚未接入分析服务。");
  const headers = new Headers({Origin:site});
  for (const name of headersToForward) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const after = url.searchParams.get("after");
  const query = path.endsWith("/events") && /^\d{1,10}$/.test(after) ? "?after=" + after : "";
  const route = path === "/api/capabilities" ? "/api/health" : path;
  try {
    const options = {method, headers, redirect:"manual"};
    if (method === "POST") {
      if (Number(request.headers.get("Content-Length")) > 98304)
        return failure(413, "请求体过大。");
      options.body = await request.arrayBuffer();
      if (options.body.byteLength > 98304) return failure(413, "请求体过大。");
    }
    const upstream = await fetch(workerOrigin + route + query, options);
    if (upstream.status >= 300 && upstream.status < 400 || upstream.status >= 500)
      return failure(503, "分析服务暂时离线，仍可使用本地拉片工作台。");
    return new Response(upstream.body, {status:upstream.status, headers:{
      "Content-Type": upstream.headers.get("Content-Type") || "application/json; charset=utf-8",
      "Cache-Control":"no-store", "X-Content-Type-Options":"nosniff", "X-ViralX-Relay":"edge-1",
    }});
  } catch {
    return failure(503, "暂时无法连接分析服务，仍可使用本地拉片工作台。");
  }
}
export default onRequest;
