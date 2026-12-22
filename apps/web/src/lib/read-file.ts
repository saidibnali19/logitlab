/**
 * Reads a chosen file as text without losing characters. Most CSVs are UTF-8, but files saved by
 * older Excel versions are Windows-1252, and reading those as UTF-8 would swap every accented
 * letter for a replacement mark. The engine makes the same two attempts on its side.
 */
export async function readFileText(file: File): Promise<string> {
  const bytes = await file.arrayBuffer();
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder("windows-1252").decode(bytes);
  }
}
