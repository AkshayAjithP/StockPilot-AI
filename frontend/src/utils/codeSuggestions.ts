/**
 * Generates next-available unique sequential code suggestions (e.g. COMP-001, WH-001)
 * from the records currently visible to the signed-in user.
 *
 * Backend uniqueness validation remains authoritative on submit.
 */
export function suggestNextCodes(
  prefix: string,
  existingCodes: string[],
  options?: { padLength?: number; count?: number }
): string[] {
  const cleanPrefix = prefix.trim().toUpperCase().replace(/-+$/, "");
  const pad = options?.padLength ?? 3;
  const count = options?.count ?? 3;
  const used = new Set(existingCodes.map((c) => c.trim().toUpperCase()));

  const regex = new RegExp(`^${cleanPrefix.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}-(\\d+)$`);
  let maxNum = 0;
  for (const code of used) {
    const m = regex.exec(code);
    if (m) {
      const n = Number.parseInt(m[1], 10);
      if (Number.isFinite(n) && n > maxNum) {
        maxNum = n;
      }
    }
  }

  const results: string[] = [];
  let candidate = maxNum + 1;
  while (results.length < count) {
    const formatted = `${cleanPrefix}-${String(candidate).padStart(pad, "0")}`;
    if (!used.has(formatted)) {
      results.push(formatted);
    }
    candidate += 1;
  }
  return results;
}
