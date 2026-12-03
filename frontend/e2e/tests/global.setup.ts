import { expect, test as setup } from "@playwright/test";
import { ADMIN, NAMES, RESEARCHER, READER, INITIAL_PASSWORD } from "./users";

// Creates the synthetic Investigador and Lector through the API, as the bootstrap admin. Since
// contract 2.5.0 an account created by an administrator must choose its own password on the
// first login: each user logs in once with the initial password and changes it to PASSWORD.
setup("crear usuarios sintéticos", async ({ playwright, baseURL }) => {
  const api = await playwright.request.newContext({
    baseURL,
    ignoreHTTPSErrors: true,
    extraHTTPHeaders: { Origin: baseURL! },
  });
  expect((await api.post("/api/auth/login", { data: ADMIN })).status()).toBe(200);
  const profiles = (await (await api.get("/api/profiles")).json()) as { id: number; name: string }[];
  const id = (name: string) => profiles.find((p) => p.name === name)!.id;
  // The bootstrap admin has done the guided tour (contract 3.2.0): the tests that are not about
  // the tour never see the welcome (tour.spec.ts uses its own fresh users).
  expect((await api.put("/api/auth/me/tour", { data: { completed: true } })).status()).toBe(200);
  for (const [user, profile] of [
    [RESEARCHER, "Investigador"],
    [READER, "Lector"],
  ] as const) {
    const r = await api.post("/api/users", {
      data: { ...user, ...NAMES, password: INITIAL_PASSWORD, profile_id: id(profile), email: `${user.username}@ejemplo.test` },
    });
    expect([201, 409]).toContain(r.status()); // 409: already created by a previous browser run
    if (r.status() !== 201) continue;
    const own = await playwright.request.newContext({ baseURL, ignoreHTTPSErrors: true, extraHTTPHeaders: { Origin: baseURL! } });
    const first = await own.post("/api/auth/login", { data: { username: user.username, password: INITIAL_PASSWORD } });
    expect((await first.json()).must_change_password).toBe(true);
    const changed = await own.post("/api/auth/password", {
      data: { current_password: INITIAL_PASSWORD, new_password: user.password },
    });
    expect(changed.status()).toBe(204);
    expect((await own.put("/api/auth/me/tour", { data: { completed: true } })).status()).toBe(200);
    await own.dispose();
  }
  await api.dispose();
});
