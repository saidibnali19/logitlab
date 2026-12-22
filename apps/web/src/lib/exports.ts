import type { Model } from "@/lib/report/types";

/** One CSV field, quoted when it holds anything that would break the row. */
function field(value: string | number | boolean) {
  const text = String(value);
  return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

/** Every coefficient at full precision, for a spreadsheet or another tool. */
export function coefficientsCsv(model: Model): string {
  const header = [
    "term",
    "label",
    "beta",
    "se",
    "z",
    "p_value",
    "or_per_unit",
    "or_per_unit_low",
    "or_per_unit_high",
    "or_per_sd",
    "or_per_sd_low",
    "or_per_sd_high",
    "clear_evidence",
  ];
  const curved = new Set(
    model.terms.filter((t) => t.kind === "spline").map((t) => t.name),
  );
  const rows = model.coefficients.map((c) => {
    // A part of a curve has no odds ratio of its own, so those cells stay empty.
    const part = curved.has(c.term);
    const or = (value: number) => (part ? "" : value);
    return [
      c.term,
      c.label,
      c.beta,
      c.se,
      c.z,
      c.pValue,
      or(c.orRaw),
      or(c.orRawLo),
      or(c.orRawHi),
      or(c.orStd),
      or(c.orStdLo),
      or(c.orStdHi),
      part ? "" : c.significant ? "yes" : "no",
    ]
      .map(field)
      .join(",");
  });
  return [header.join(","), ...rows].join("\n") + "\n";
}
