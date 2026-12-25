/** Display labels only; original values remain in API data and expanded details. */
export function displayTitle(value: string, testData = false) {
  if (!testData) return value;
  return value.replace(/Technical preview/gi, "Podgląd produktu")
    .replace(/DEV Product Engine smoke/gi, "Prototyp")
    .replace(/Browser E2E/gi, "Test")
    .replace(/\(?\bmock(?:-v1|\d+)?\b\)?/gi, "")
    .replace(/\s+[—–-]\s*$/g, "").replace(/\s+/g, " ").trim() || "Kampania testowa";
}
export const stageLabels: Record<string, string> = {
  research_extract: "Przegląd hipotez", research: "Analiza rynku", finance: "Analiza finansowa",
  manager: "Ocena Managera", reviewer: "Niezależna ocena", product: "Tworzenie produktu",
  quality: "Kontrola jakości", product_review: "Ocena końcowa", marketing: "Oferta sprzedażowa",
  performance: "Wyniki", learning: "Wnioski", learning_review: "Weryfikacja wniosków",
};
