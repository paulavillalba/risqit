// "Más tarde" in the welcome (contract 3.2.0): not offered again in this browser session, and
// offered again after the next login (logout clears it).
const POSTPONED_KEY = "risqit.recorridoPospuesto";

export function postponedFor(userId: number): boolean {
  try {
    return sessionStorage.getItem(POSTPONED_KEY) === String(userId);
  } catch {
    return false;
  }
}

export function postpone(userId: number) {
  try {
    sessionStorage.setItem(POSTPONED_KEY, String(userId));
  } catch {
    /* storage disabled: the welcome may show again on the next page load */
  }
}

export function clearTourPostponed() {
  try {
    sessionStorage.removeItem(POSTPONED_KEY);
  } catch {
    /* nothing to clear */
  }
}
