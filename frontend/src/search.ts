const normalizedTextCache = new Map<string, string>();
const ngramCache = new Map<string, Set<string>>();
const ignoredSearchTerms = new Set(["в", "во", "на", "и", "по", "для", "из", "к", "у", "о", "об", "со", "от", "до", "с"]);

export function normalizeSearchText(value: unknown): string {
  const source = String(value || "");
  const cached = normalizedTextCache.get(source);
  if (cached !== undefined) return cached;

  const normalized = source
    .toLocaleLowerCase("ru")
    .replace(/ё/g, "е")
    .replace(/[^0-9a-zа-я]+/gi, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (normalizedTextCache.size > 3000) normalizedTextCache.clear();
  normalizedTextCache.set(source, normalized);
  return normalized;
}

function buildSearchNgrams(value: string): Set<string> {
  const compact = normalizeSearchText(value).replace(/\s+/g, "");
  const cached = ngramCache.get(compact);
  if (cached) return cached;
  if (!compact) return new Set();

  const size = compact.length <= 5 ? 2 : 3;
  if (compact.length <= size) {
    const grams = new Set([compact]);
    ngramCache.set(compact, grams);
    return grams;
  }
  const grams = new Set<string>();
  for (let index = 0; index <= compact.length - size; index += 1) {
    grams.add(compact.slice(index, index + size));
  }
  if (ngramCache.size > 3000) ngramCache.clear();
  ngramCache.set(compact, grams);
  return grams;
}

function diceSimilarity(left: string, right: string): number {
  const leftGrams = buildSearchNgrams(left);
  const rightGrams = buildSearchNgrams(right);
  if (!leftGrams.size || !rightGrams.size) return 0;
  let shared = 0;
  leftGrams.forEach((gram) => {
    if (rightGrams.has(gram)) shared += 1;
  });
  return (2 * shared) / (leftGrams.size + rightGrams.size);
}

function scoreSearchTerm(term: string, candidate: string): number {
  const normalizedTerm = normalizeSearchText(term);
  const normalizedCandidate = normalizeSearchText(candidate);
  if (!normalizedTerm || !normalizedCandidate) return 0;
  const candidateWords = normalizedCandidate.split(" ");
  if (candidateWords.includes(normalizedTerm)) return 1.5;

  let score = 0;
  candidateWords.forEach((word) => {
    if (word.startsWith(normalizedTerm)) {
      score = Math.max(score, 1.1 + (0.25 * normalizedTerm.length / word.length));
    } else if (word.includes(normalizedTerm)) {
      score = Math.max(score, 0.96 + (0.14 * normalizedTerm.length / word.length));
    } else {
      score = Math.max(score, diceSimilarity(normalizedTerm, word));
    }
  });
  return score;
}

function searchThreshold(term: string): number {
  const compact = normalizeSearchText(term).replace(/\s+/g, "");
  if (compact.length <= 2) return 1.4;
  if (compact.length <= 4) return 0.52;
  if (compact.length <= 7) return 0.42;
  return 0.36;
}

export function getSearchMatchInfo(query: string, values: readonly unknown[]): { matched: boolean; score: number } {
  const normalizedQuery = normalizeSearchText(query);
  if (!normalizedQuery) return { matched: true, score: 1 };
  const candidates = values.map((value) => normalizeSearchText(value)).filter(Boolean);
  if (!candidates.length) return { matched: false, score: 0 };
  if (candidates.some((candidate) => candidate.includes(normalizedQuery))) {
    return { matched: true, score: 2 };
  }

  const terms = normalizedQuery.split(" ").filter((term) => !ignoredSearchTerms.has(term));
  if (!terms.length) return { matched: false, score: 0 };

  const scores = terms.map((term) => Math.max(...candidates.map((candidate) => scoreSearchTerm(term, candidate))));
  const score = scores.reduce((sum, value) => sum + value, 0) / scores.length;
  const allTermsMatch = terms.every((term, index) => scores[index] >= searchThreshold(term));
  return { matched: allTermsMatch && score >= 0.38, score };
}
