/** Display labels only; original values remain in API data and expanded details. */
export function displayTitle(value: string, testData = false) {
  if (!testData) return value;
  return value.replace(/Technical preview/gi, "Podgląd produktu")
    .replace(/DEV Product Engine smoke/gi, "Prototyp")
    .replace(/Browser E2E/gi, "Test")
    .replace(/\(?\bmock(?:-v1|\d+)?\b\)?/gi, "")
    .replace(/\s+[\u2014\u2013-]\s*$/g, "").replace(/\s+/g, " ").trim() || "Kampania testowa";
}
const stageNames: Record<string, string> = {
  niches: "Propozycje nisz", order: "Zlecenie dla twórcy produktu", questions: "Pytania twórcy do zlecenia", "order-final": "Ostateczne zlecenie", acceptance: "Akceptacja Managera",
  research_extract: "Przegląd hipotez", research: "Analiza rynku", finance: "Analiza finansowa",
  manager: "Ocena Managera", reviewer: "Niezależna ocena", product: "Tworzenie produktu",
  quality: "Kontrola jakości", product_review: "Ocena końcowa", marketing: "Oferta sprzedażowa",
  performance: "Wyniki", learning: "Wnioski", learning_review: "Weryfikacja wniosków",
};
// Etap powtórzony ma dopisek: product-r1 to pierwsza poprawka, research-2 drugie podejście.
export const stageLabels = new Proxy(stageNames, {
  get(names, stage) {
    const [, base = "", revision, round] = /^(.+?)(?:-r(\d+)|-(\d+))?$/.exec(String(stage)) || [];
    const name = Object.hasOwn(names, base) ? names[base] : undefined;
    return name && (revision ? `${name}: poprawka ${revision}` : round ? `${name}: podejście ${round}` : name);
  },
});
