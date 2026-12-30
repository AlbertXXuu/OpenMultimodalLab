const words = /[\p{L}\p{N}_]+/gu;
// Mirror metrics.py. Unconsumed digits invalidate a malformed number.
const numbers = /(?:(?<![\p{L}\p{N}_.,+-])[+-]?|(?<=\d[+-]))(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?![\p{L}\p{N}_]|[.,]\d)|(?<invalid>\d+)/gu;
const normalized = value => (value.toLowerCase().match(words) ?? []).join(" ");

export function scoreAnswer(task, answer) {
  const config = task.scoring;
  if (config.type === "normalized_exact_match") {
    return Number(task.expected_keywords.some(reference => normalized(reference) === normalized(answer)));
  }
  if (config.type === "numeric_tolerance") {
    const text = answer.replaceAll("−", "-");
    const matches = Array.from(text.matchAll(numbers));
    if (matches.length !== 1 || matches[0].groups.invalid) return 0;
    if (/[+-]\s+$/.test(text.slice(0, matches[0].index))) return 0;
    const literal = matches[0][0].replaceAll(",", "");
    const value = Number(literal);
    if (!Number.isFinite(value) || (value === 0 && /[1-9]/.test(literal.split(/[eE]/, 1)[0]))) return 0;
    return Number(Math.abs(value - config.target) <= config.absolute_tolerance);
  }
  throw new Error("Unsupported published task scorer");
}
