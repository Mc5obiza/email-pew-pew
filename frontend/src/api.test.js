import { expect, test, vi } from "vitest";

import { composeBody, plural, readJson, sendWithGmail } from "./api";

test("composeBody joins the parts and skips empty ones", () => {
  expect(composeBody({ greeting: "Hello, ", body: "Text", signature: "" })).toBe("Hello,\n\nText");
});

test("plural adds an s except for one", () => {
  expect([0, 1, 2].map((count) => plural(count, "email"))).toEqual([
    "0 emails",
    "1 email",
    "2 emails"
  ]);
});

test("readJson reports the server's message and status", async () => {
  const refused = new Response(JSON.stringify({ detail: "Too many" }), { status: 429 });
  await expect(readJson(refused, "Failed")).rejects.toMatchObject({
    message: "Too many",
    status: 429
  });

  const page = new Response("<h1>Bad gateway</h1>", { status: 502 });
  await expect(readJson(page, "Failed")).rejects.toMatchObject({ message: "Failed", status: 502 });
});

test("an oversized resume is refused before anything is sent", async () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);

  await expect(sendWithGmail({ attachment: { size: 2_500_001 } })).rejects.toThrow("2.5 MB");
  expect(fetch).not.toHaveBeenCalled();
});
