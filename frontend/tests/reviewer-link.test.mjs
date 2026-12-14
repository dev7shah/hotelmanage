import assert from "node:assert/strict";
import test from "node:test";

test("the reviewer link saves the fragment for the tab and clears it from the address", async () => {
  const storage = new Map();
  const location = { pathname: "/", search: "", hash: "#review=demo-key" };
  globalThis.window = {
    location,
    history: { replaceState: (_, __, url) => { assert.equal(url, "/"); location.hash = ""; } },
    sessionStorage: { getItem: (key) => storage.get(key), setItem: (key, value) => storage.set(key, value) },
  };
  try {
    assert.equal((await import("../src/lib/reviewer-link.ts?initial")).reviewerKey, "demo-key");
    assert.equal(location.hash, "");
    assert.equal((await import("../src/lib/reviewer-link.ts?refresh")).reviewerKey, "demo-key");
  } finally {
    delete globalThis.window;
  }
});
