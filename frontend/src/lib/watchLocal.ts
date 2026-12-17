export type LocalWatch = {
  address: string;
  label: string | null;
  webhook_url: string | null;
};

const WATCH_KEY = "azimuth:watchlist";

function normalise(item: unknown): LocalWatch | null {
  if (!item || typeof item !== "object") return null;
  const raw = item as Record<string, unknown>;
  if (typeof raw.address !== "string" || !raw.address.trim()) return null;
  return {
    address: raw.address.trim(),
    label: typeof raw.label === "string" && raw.label.trim() ? raw.label.trim() : null,
    webhook_url:
      typeof raw.webhook_url === "string" && raw.webhook_url.trim()
        ? raw.webhook_url.trim()
        : null,
  };
}

export function loadLocalWatches(): LocalWatch[] {
  try {
    const raw = window.localStorage.getItem(WATCH_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const seen = new Set<string>();
    const out: LocalWatch[] = [];
    for (const item of parsed) {
      const watch = normalise(item);
      if (!watch) continue;
      const key = watch.address.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      out.push(watch);
    }
    return out.slice(0, 50);
  } catch {
    return [];
  }
}

export function saveLocalWatches(items: LocalWatch[]): void {
  const seen = new Set<string>();
  const clean: LocalWatch[] = [];
  for (const item of items) {
    const watch = normalise(item);
    if (!watch) continue;
    const key = watch.address.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    clean.push(watch);
  }
  try {
    window.localStorage.setItem(WATCH_KEY, JSON.stringify(clean.slice(0, 50)));
  } catch {
    /* localStorage can be unavailable in private contexts */
  }
}

export function upsertLocalWatch(item: LocalWatch): void {
  const current = loadLocalWatches();
  const key = item.address.toLowerCase();
  const next = [item, ...current.filter((entry) => entry.address.toLowerCase() !== key)];
  saveLocalWatches(next);
}

export function removeLocalWatch(address: string): void {
  const key = address.toLowerCase();
  saveLocalWatches(loadLocalWatches().filter((entry) => entry.address.toLowerCase() !== key));
}

export function mergeLocalWatches(
  serverWatches: { address: string; label: string | null; webhook_url: string | null }[],
): void {
  const map = new Map<string, LocalWatch>();
  for (const item of loadLocalWatches()) map.set(item.address.toLowerCase(), item);
  for (const item of serverWatches) {
    map.set(item.address.toLowerCase(), {
      address: item.address,
      label: item.label ?? null,
      webhook_url: item.webhook_url ?? null,
    });
  }
  saveLocalWatches(Array.from(map.values()));
}
