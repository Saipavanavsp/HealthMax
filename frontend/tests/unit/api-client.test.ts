import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, fieldErrors, getAccessToken, refreshSession, setAccessToken } from "@/lib/api-client";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const tokenBody = (token: string) => ({
  access_token: token,
  token_type: "bearer",
  expires_in: 900,
  user: { id: "u1", email: "a@b.c", full_name: "A", role: "patient" },
});

describe("api client", () => {
  beforeEach(() => setAccessToken(null));

  it("sends the bearer token and parses JSON", async () => {
    setAccessToken("tok-1");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json(200, { ok: true }));
    await expect(api.get("/users/me")).resolves.toEqual({ ok: true });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/users/me");
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer tok-1");
  });

  it("refreshes once on 401 and retries the request with the new token", async () => {
    setAccessToken("expired");
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(401, { error: { code: "unauthenticated", message: "expired" } }))
      .mockResolvedValueOnce(json(200, tokenBody("fresh")))
      .mockResolvedValueOnce(json(200, { ok: true }));
    await expect(api.get("/users/me")).resolves.toEqual({ ok: true });
    expect(fetchMock.mock.calls[1][0]).toBe("/api/v1/auth/refresh");
    expect(new Headers(fetchMock.mock.calls[2][1]?.headers).get("Authorization")).toBe("Bearer fresh");
    expect(getAccessToken()).toBe("fresh");
  });

  it("de-duplicates concurrent refreshes (a replayed refresh token would revoke the session)", async () => {
    let resolve!: (r: Response) => void;
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(
      () => new Promise<Response>((r) => (resolve = r)),
    );
    const a = refreshSession();
    const b = refreshSession();
    resolve(json(200, tokenBody("t")));
    await Promise.all([a, b]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("throws ApiError with the backend's code and message", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      json(409, { error: { code: "conflict", message: "An account with this email already exists.", request_id: "r1" } }),
    );
    const err = await api.post("/auth/register", {}, { auth: false }).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 409, code: "conflict", requestId: "r1" });
  });

  it("does not loop when refresh fails", async () => {
    setAccessToken("expired");
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json(401, { error: { code: "unauthenticated", message: "x" } }))
      .mockResolvedValueOnce(json(401, { error: { code: "unauthenticated", message: "x" } }));
    await expect(api.get("/users/me")).rejects.toMatchObject({ status: 401 });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(getAccessToken()).toBeNull();
  });

  it("keeps the session when refresh is rate limited, retrying after Retry-After", async () => {
    vi.useFakeTimers();
    try {
      const limited = () => new Response("{}", { status: 429, headers: { "Retry-After": "2" } });
      const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(limited()).mockResolvedValueOnce(json(200, tokenBody("after-wait")));
      const p = refreshSession();
      await vi.advanceTimersByTimeAsync(1_999);
      expect(fetchMock).toHaveBeenCalledTimes(1); // still waiting for Retry-After
      await vi.advanceTimersByTimeAsync(1);
      await expect(p).resolves.toMatchObject({ access_token: "after-wait" });
      expect(fetchMock).toHaveBeenCalledTimes(2);
      expect(getAccessToken()).toBe("after-wait");
    } finally {
      vi.useRealTimers();
    }
  });

  it("gives up after a few rate-limited refreshes instead of waiting forever", async () => {
    vi.useFakeTimers();
    try {
      setAccessToken("old");
      const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response("{}", { status: 429, headers: { "Retry-After": "1" } }));
      const p = refreshSession();
      await vi.advanceTimersByTimeAsync(10_000);
      await expect(p).resolves.toBeNull();
      expect(fetchMock).toHaveBeenCalledTimes(4); // first try + 3 retries
      expect(getAccessToken()).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("maps FastAPI validation details to field names", () => {
    const err = new ApiError(422, "validation_error", "bad", [
      { loc: ["body", "patient_profile", "height_cm"], msg: "Input should be greater than or equal to 30" },
      { loc: ["body", "password"], msg: "Value error, Password must contain a number" },
    ]);
    expect(fieldErrors(err)).toEqual({
      "patient_profile.height_cm": "Input should be greater than or equal to 30",
      password: "Password must contain a number",
    });
  });
});
