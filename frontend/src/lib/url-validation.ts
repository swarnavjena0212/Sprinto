/**
 * Validation for company website input on the Company Discovery page.
 * Pure functions so they can be unit-tested and reused by the backend contract later.
 */

export type EntryStatus = "valid" | "invalid" | "duplicate" | "already_known";

export interface ParsedEntry {
  raw: string;
  status: EntryStatus;
  /** Normalised domain, e.g. "ledgerline.example" (no protocol, no www, lowercase). */
  domain: string | null;
  message: string;
}

const HOSTNAME_RE =
  /^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*\.[a-z]{2,63}$/;

/** Returns the normalised domain for a website string, or an error message. */
export function normaliseWebsite(
  input: string,
): { ok: true; domain: string } | { ok: false; error: string } {
  const trimmed = input.trim();
  if (!trimmed) return { ok: false, error: "Empty entry" };
  if (/\s/.test(trimmed)) return { ok: false, error: "Contains spaces" };

  const withProtocol = /^[a-z][a-z0-9+.-]*:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}`;

  let url: URL;
  try {
    url = new URL(withProtocol);
  } catch {
    return { ok: false, error: "Not a valid URL" };
  }

  if (url.protocol !== "http:" && url.protocol !== "https:") {
    return { ok: false, error: "Only http(s) websites are supported" };
  }

  const host = url.hostname.toLowerCase().replace(/^www\./, "");
  if (!HOSTNAME_RE.test(host)) {
    return { ok: false, error: "Not a public domain name" };
  }
  return { ok: true, domain: host };
}

/** Split pasted text on new lines, commas or semicolons. */
export function splitInput(text: string): string[] {
  return text
    .split(/[\n,;]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

/**
 * Extract website values from CSV text. Uses a column named
 * website / url / domain if a header row exists, otherwise the first column.
 */
export function extractFromCsv(csv: string): string[] {
  const rows = csv
    .split(/\r?\n/)
    .map((r) => r.split(",").map((c) => c.trim().replace(/^"|"$/g, "")))
    .filter((r) => r.some(Boolean));
  if (rows.length === 0) return [];

  const header = rows[0].map((h) => h.toLowerCase());
  const idx = header.findIndex((h) => ["website", "url", "domain", "company website"].includes(h));
  const hasHeader = idx !== -1 || normaliseWebsite(rows[0][0] ?? "").ok === false;
  const col = idx === -1 ? 0 : idx;
  return (hasHeader ? rows.slice(1) : rows).map((r) => r[col] ?? "").filter(Boolean);
}

/** Validate a batch: invalid URLs, duplicates within the batch, and domains already in the workspace. */
export function validateEntries(raws: string[], knownDomains: ReadonlySet<string>): ParsedEntry[] {
  const seen = new Set<string>();
  return raws.map((raw) => {
    const result = normaliseWebsite(raw);
    if (!result.ok) {
      return { raw, status: "invalid", domain: null, message: result.error };
    }
    const { domain } = result;
    if (seen.has(domain)) {
      return {
        raw,
        status: "duplicate",
        domain,
        message: "Duplicate in this submission",
      };
    }
    seen.add(domain);
    if (knownDomains.has(domain)) {
      return {
        raw,
        status: "already_known",
        domain,
        message: "Already in the workspace",
      };
    }
    return { raw, status: "valid", domain, message: "Ready" };
  });
}
