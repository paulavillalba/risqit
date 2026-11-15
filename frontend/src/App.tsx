import { useEffect, useState } from "react";

type ApiState = "verificando" | "disponible" | "no disponible";

// Increment 0 placeholder: proves the SPA is served and the /api proxy works.
export function App() {
  const [api, setApi] = useState<ApiState>("verificando");

  useEffect(() => {
    fetch("/api/health")
      .then((r) => setApi(r.ok ? "disponible" : "no disponible"))
      .catch(() => setApi("no disponible"));
  }, []);

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 640, margin: "4rem auto", padding: "0 1rem" }}>
      <h1>RisQit</h1>
      <p>Detección de intrusiones híbrida clásico-cuántica sobre CIC-IDS2017.</p>
      <p>Aplicación en construcción.</p>
      <p role="status">Estado de la API: {api}</p>
    </main>
  );
}
