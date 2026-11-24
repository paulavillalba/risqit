import { expect, test as setup } from "@playwright/test";
import { ADMIN, ANALYST, AUDITOR } from "./users";

// Creates the synthetic analyst and auditor through the API, as the bootstrap admin.
setup("crear usuarios sintéticos", async ({ playwright, baseURL }) => {
  const api = await playwright.request.newContext({
    baseURL,
    ignoreHTTPSErrors: true,
    extraHTTPHeaders: { Origin: baseURL! },
  });
  expect((await api.post("/api/auth/login", { data: ADMIN })).status()).toBe(200);
  const profiles = (await (await api.get("/api/profiles")).json()) as { id: number; name: string }[];
  const id = (name: string) => profiles.find((p) => p.name === name)!.id;
  for (const [user, profile] of [
    [ANALYST, "Analista"],
    [AUDITOR, "Auditor"],
  ] as const) {
    const r = await api.post("/api/users", { data: { ...user, profile_id: id(profile) } });
    expect([201, 409]).toContain(r.status()); // 409: already created by a previous browser run
  }
  await api.dispose();
});
