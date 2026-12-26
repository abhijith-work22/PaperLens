const { test } = require("node:test");
const assert = require("node:assert/strict");

test("PaperLens handles unavailable services and preserves login responses", async (t) => {
  const { api } = await import("./src/api.js");
  const request = () => api("auth/login", {});
  const mock = t.mock.method(global, "fetch", async () => { throw new TypeError("offline"); });
  await assert.rejects(request, /PaperLens\.app/);
  for (const body of ["", "<html>Proxy error</html>"]) {
    mock.mock.mockImplementation(async () => new Response(body, { status: 500 }));
    await assert.rejects(request, { status: 500, message: /PaperLens\.app/ });
  }
  mock.mock.mockImplementation(async () => new Response(""));
  await assert.rejects(request, /unexpected response/);
  mock.mock.mockImplementation(async () => Response.json({ detail: "Invalid login" }, { status: 401 }));
  await assert.rejects(request, { status: 401, message: "Invalid login" });
  mock.mock.mockImplementation(async () => Response.json({ name: "Researcher" }));
  assert.deepEqual(await request(), { name: "Researcher" });
});
