/** Code names in backend text (check_calendar, keyword_rule) as ordinary words. Links and addresses are kept. */
export const plain = (text: string) =>
  text
    .split(/(\s+)/)
    .map((w) => (/[@/]/.test(w) && /@|:\/\//.test(w) ? w : w.replace(/(?<=[A-Za-z0-9])_+(?=[A-Za-z0-9])/g, " ")))
    .join("");

/** A quoted piece of evidence; the page's site-name tag is shown as "Site name: …". */
export const plainQuote = (text: string) => text.replace(/^og:site_name = /, "Site name: ");
