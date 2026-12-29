/** An example number in the way people in each country write it locally. Ofcom and NANP reserve the GB and US ones for
 * fiction, and the others are placeholders, never real subscribers. The server turns any of these forms into +<code>… */
const LOCAL_EXAMPLE: Record<string, string> = {
  PK: "0300 1234567",
  IN: "98765 43210",
  BD: "01712 345678",
  GB: "07700 900123",
  US: "(201) 555-0123",
};

export const phonePlaceholder = (country: string | null | undefined) => LOCAL_EXAMPLE[(country || "PK").toUpperCase()] ?? LOCAL_EXAMPLE.PK;
