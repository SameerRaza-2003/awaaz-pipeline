/**
 * The survivor's language, read from what she writes: English, Roman Urdu or Urdu script.
 * Mirrors backend/app/language.py so the interface and the Intake Agent agree on it.
 */
export type Lang = "en" | "roman_ur" | "ur";

const ARABIC = /[؀-ۿ]/g;
const LATIN = /[A-Za-z]/g;
// Roman Urdu function words; words that are also common English ("he", "me", "or") are left out.
const ROMAN_UR = new Set(
  ("hai ha hain ka ki ke ko ne se mein main mai mujhe mujhay mjhe nahi nhi nai aur tha thi thay wo woh ye yeh kya kar kr " +
    "raha rahi rha rhi bhi jab phir usne uska uski mera meri mere hum aap ap kal abhi pata haan han ji bohat bohot bahut " +
    "sath saath kuch koi gaya gayi diya liya karta karti kiya hua hui wala wali lekin magar pehle pichle baad ghar bas " +
    "shukriya batana chahti sakti hoon hun").split(" "),
);

/** Her language in one message, or null when it is too short to tell (a city name, "skip", a number). */
export function detectLang(text: string): Lang | null {
  const arabic = (text.match(ARABIC) || []).length;
  const latin = (text.match(LATIN) || []).length;
  if (arabic && arabic >= latin) return "ur";
  const words = text.toLowerCase().match(/[a-z']+/g) || [];
  if (!words.length) return null;
  const roman = words.filter((w) => ROMAN_UR.has(w)).length;
  if (roman >= 2 || (roman && words.length <= 4) || roman / words.length >= 0.15) return "roman_ur";
  return words.length >= 4 ? "en" : null;
}

/** The conversation's language: her most recent message that clearly has one. */
export function conversationLang(messages: { role: string; text: string }[]): Lang {
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i].role !== "user") continue;
    const lang = detectLang(messages[i].text);
    if (lang) return lang;
  }
  return "en";
}
