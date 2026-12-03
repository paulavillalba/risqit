// Contract 3.1.0: search by training name and, for whoever sees everyone's experiments, filter
// by owner. Used by the Panel's experiment selector and the Entrenamientos list. The reference
// experiment is not a training: those screens always list it first, whatever the filters say.
import { useState } from "react";
import type { Schemas } from "../api/client";
import { FilterSelect } from "./ui";

type Training = Schemas["TrainingOut"];

export interface TrainingFilterState {
  q: string;
  owner: string; // "" = everyone; otherwise the owner's user id
}

/** Case-insensitive substring of the name (spaces collapsed), like the API's `q`. */
export function filterTrainings<T extends Pick<Training, "name" | "user_id">>(rows: T[], f: TrainingFilterState): T[] {
  const needle = f.q.split(/\s+/).filter(Boolean).join(" ").toLowerCase();
  return rows.filter(
    (t) => (!needle || t.name.toLowerCase().includes(needle)) && (!f.owner || String(t.user_id) === f.owner),
  );
}

/** Distinct owners of the given trainings, sorted by username. */
export function ownersOf(rows: Pick<Training, "user" | "user_id">[]): { id: number; name: string }[] {
  const seen = new Map<number, string>();
  for (const t of rows) seen.set(t.user_id, t.user);
  return [...seen].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name));
}

export function useTrainingFilters() {
  const [q, setQ] = useState("");
  const [owner, setOwner] = useState("");
  return { state: { q, owner }, setQ, setOwner, active: !!q.trim() || !!owner };
}

export function TrainingFilters({
  rows,
  filters,
  showOwner,
}: {
  rows: Training[];
  filters: ReturnType<typeof useTrainingFilters>;
  showOwner: boolean;
}) {
  const owners = ownersOf(rows);
  return (
    <>
      <label className="filter-select filter-search">
        <span className="filter-label">Buscar</span>
        <input
          type="search"
          value={filters.state.q}
          onChange={(e) => filters.setQ(e.target.value)}
          placeholder="Nombre del entrenamiento"
          aria-label="Buscar entrenamientos por nombre"
          maxLength={200}
        />
      </label>
      {showOwner && (
        <FilterSelect label="Usuario" value={filters.state.owner} onChange={filters.setOwner}>
          <option value="">Todos</option>
          {owners.map((o) => (
            <option key={o.id} value={String(o.id)}>
              {o.name}
            </option>
          ))}
        </FilterSelect>
      )}
    </>
  );
}
