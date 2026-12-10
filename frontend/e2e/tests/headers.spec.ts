// Increment 9.2: security headers set by nginx on the SPA, the API (proxied) and errors.
import { expect, test } from "@playwright/test";
import { ANALYST, login } from "./users";

const STRICT_CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "object-src 'none'",
  "frame-ancestors 'none'",
];

for (const path of ["/", "/panel", "/api/health", "/api/auth/me", "/no-existe.js"]) {
  test(`encabezados de seguridad en ${path}`, async ({ request }) => {
    const r = await request.get(path);
    const h = r.headers();
    expect(h["strict-transport-security"]).toBe("max-age=31536000; includeSubDomains");
    expect(h["x-content-type-options"]).toBe("nosniff");
    expect(h["x-frame-options"]).toBe("DENY");
    expect(h["referrer-policy"]).toBe("no-referrer");
    for (const directive of STRICT_CSP) expect(h["content-security-policy"]).toContain(directive);
    expect(h["server"] ?? "").not.toMatch(/\d/); // server_tokens off: no version
  });
}

test("la aplicación funciona bajo la CSP estricta (sin violaciones)", async ({ page }) => {
  const violations: string[] = [];
  page.on("console", (m) => {
    if (/Content[- ]Security[- ]Policy/i.test(m.text())) violations.push(m.text());
  });
  await login(page, ANALYST); // login and the operations dashboard (charts: SVG with styles)
  await expect(page.getByText("Alertas abiertas")).toBeVisible();
  await page.goto("/evaluacion"); // the PR chart
  await expect(page.getByRole("img", { name: "Curva precisión-recall" })).toBeVisible();
  await page.goto("/clasificar");
  await expect(page.getByRole("tab", { name: "Lote CSV" })).toBeVisible();
  expect(violations).toEqual([]);
});

test("HTTP redirige a HTTPS", async ({ request }) => {
  const r = await request.get("http://web:8080/panel", { maxRedirects: 0 });
  expect(r.status()).toBe(301);
  expect(r.headers()["location"]).toMatch(/^https:\/\//);
});
