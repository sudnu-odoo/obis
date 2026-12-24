/**
 * Copy an answer so it keeps its tables and headings when pasted in an email or a
 * document, and stays readable as plain text elsewhere.
 */
export async function copyAnswer(html: string, text: string): Promise<void> {
  try {
    await navigator.clipboard.write([
      new ClipboardItem({
        "text/html": new Blob([html], { type: "text/html" }),
        "text/plain": new Blob([text], { type: "text/plain" }),
      }),
    ]);
  } catch {
    // Not every engine takes formatted text.
    await navigator.clipboard.writeText(text);
  }
}
