export function safeString(value: unknown, fallback = ""): string {
  if (typeof value === "string") {
    return value;
  }
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return fallback;
}

export function safeLower(value: unknown, fallback = ""): string {
  return safeString(value, fallback).toLowerCase();
}

export function safeArray<T>(value: T[] | null | undefined): T[] {
  return Array.isArray(value) ? value : [];
}

export function formatLatency(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) {
    return "—";
  }
  if (ms < 1000) {
    return `${Math.round(ms)} ms`;
  }
  return `${(ms / 1000).toFixed(2)} s`;
}

export function formatDurationExact(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) {
    return "—";
  }
  return `${Math.round(ms).toLocaleString()} ms`;
}

export function formatCost(usd: number | null | undefined): string {
  if (usd === null || usd === undefined || Number.isNaN(usd) || usd === 0) {
    return "$0.00";
  }
  if (usd < 0.01) {
    return `$${usd.toFixed(4)}`;
  }
  if (usd >= 1) {
    return `$${usd.toFixed(2)}`;
  }
  return `$${usd.toFixed(3)}`;
}

export function formatRepoSlug(url: string | null | undefined): string {
  const raw = safeString(url).trim();
  if (!raw) {
    return "unknown/repo";
  }
  if (raw.startsWith("sample://")) {
    return raw;
  }
  const commitMatch = raw.match(/github\.com\/([^/]+\/[^/]+)\/commit\/([0-9a-fA-F]{7,40})/);
  if (commitMatch) {
    return `${commitMatch[1]}@${commitMatch[2].slice(0, 7)}`;
  }
  const pullMatch = raw.match(/github\.com\/([^/]+\/[^/]+)\/pull\/\d+/);
  if (pullMatch) {
    return pullMatch[1];
  }
  const repoMatch = raw.match(/github\.com\/([^/]+\/[^/]+?)(?:\.git|\/)?$/);
  if (repoMatch) {
    return repoMatch[1];
  }
  return raw;
}

export function formatModelLabel(
  canonicalId: string | null | undefined,
  provider?: string | null
): { display: string; full: string; tag: string | null } {
  const full = safeString(canonicalId).trim();
  if (!full) {
    return { display: "offline-fallback", full: "offline-fallback", tag: null };
  }
  let display = full;
  const prov = safeString(provider).trim().toLowerCase();
  if (prov && display.toLowerCase().startsWith(`${prov}/`)) {
    const rest = display.slice(prov.length + 1);
    if (rest.toLowerCase().startsWith(`${prov}-`)) {
      display = rest;
    }
  } else if (display.includes("/")) {
    const [prefix, rest] = display.split("/", 2);
    if (rest && rest.toLowerCase().startsWith(`${prefix.toLowerCase()}-`)) {
      display = rest;
    }
  }

  let tag: string | null = null;
  for (const suffix of ["-preview", "-latest"]) {
    if (display.toLowerCase().endsWith(suffix)) {
      tag = suffix.slice(1);
      display = display.slice(0, -suffix.length);
      break;
    }
  }
  return { display, full, tag };
}

export function padDailySeries<T extends { date: string }>(
  rows: T[],
  days = 10,
  makeEmpty: (isoDate: string) => T
): T[] {
  const byDate = new Map<string, T>();
  for (const row of rows) {
    if (row && row.date) {
      byDate.set(row.date, row);
    }
  }
  const result: T[] = [];
  const now = new Date();
  for (let offset = days - 1; offset >= 0; offset--) {
    const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() - offset));
    const iso = d.toISOString().slice(0, 10);
    result.push(byDate.get(iso) ?? makeEmpty(iso));
  }
  return result;
}

export function formatShortDate(iso: string): string {
  const parts = iso.split("-");
  if (parts.length !== 3) {
    return iso;
  }
  const monthNames = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
  ];
  const monthIdx = Number.parseInt(parts[1], 10) - 1;
  const day = Number.parseInt(parts[2], 10);
  if (monthIdx >= 0 && monthIdx < 12 && Number.isFinite(day)) {
    return `${monthNames[monthIdx]} ${day}`;
  }
  return iso;
}
