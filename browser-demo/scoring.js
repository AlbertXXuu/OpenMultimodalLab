const words = /[\p{L}\p{N}_]+/gu;
const numbers = /(?<![\p{L}\p{N}_])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\p{L}\p{N}_])/gu;
const normalized = value => (value.toLowerCase().match(words) ?? []).join(" ");

export function scoreAnswer(task, answer) {
  const config = task.scoring;
  if (config.type === "normalized_exact_match") {
    return Number(task.expected_keywords.some(reference => normalized(reference) === normalized(answer)));
  }
  if (config.type === "numeric_tolerance") {
    const candidates = Array.from(answer.matchAll(numbers), match => Number(match[0].replaceAll(",", "")));
    return Number(candidates.length === 1 && Math.abs(candidates[0] - config.target) <= config.absolute_tolerance);
  }
  throw new Error("Unsupported published task scorer");
}
