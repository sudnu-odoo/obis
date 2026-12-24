import { afterEach, expect, it, vi } from "vitest";
import { invoke } from "./desktop";

const answers = (body: string, status = 200) =>
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(body, { status })),
  );
afterEach(() => vi.unstubAllGlobals());

it("gives the backend's own explanation when a command is refused", async () => {
  answers(JSON.stringify("The name is already used."), 400);
  await expect(invoke("rename")).rejects.toBe("The name is already used.");
});

it("says in plain words that the app does not answer", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))),
  );
  await expect(invoke("list")).rejects.toMatch(/^Obis stopped responding/);
  answers("<html>Bad gateway</html>", 502);
  await expect(invoke("list")).rejects.toMatch(/^Obis stopped responding/);
});

it("takes an empty answer as nothing", async () => {
  answers("");
  await expect(invoke("list")).resolves.toBeNull();
});
