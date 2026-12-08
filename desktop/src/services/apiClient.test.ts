import { describe, expect, it, vi } from "vitest";
import { apiClient, createRequestId } from "./apiClient";

describe("apiClient", () => {
  it("generates non-empty request IDs", () => {
    const id = createRequestId();
    expect(id.length).toBeGreaterThan(0);
  });

  it("calls /api/health and returns ok payload", async () => {
    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ status: "ok", service: "devmate-mock-api", version: "0.1.0" }),
    });
    vi.stubGlobal("fetch", mockFetch);

    const res = await apiClient.health();
    expect(res.status).toBe("ok");
    expect(mockFetch).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/api/health",
      expect.objectContaining({ headers: { "Content-Type": "application/json" } })
    );

    vi.unstubAllGlobals();
  });
});
