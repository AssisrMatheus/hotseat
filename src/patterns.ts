// File patterns for a save folder, as typed by the player: one line in the UI, comma-separated.
// The backend owns the syntax and validation (`hotseat.selection`); this only splits and joins.

export const parsePatterns = (text: string): string[] =>
  text
    .split(/[,\n]/)
    .map((pattern) => pattern.trim())
    .filter((pattern) => pattern !== '');

export const formatPatterns = (patterns: readonly string[]): string =>
  patterns.join(', ');

/** The patterns to send for each chosen folder; a folder left empty is managed whole. */
export const filtersFor = (
  paths: readonly string[],
  typed: Readonly<Record<string, string>>
): Record<string, string[]> =>
  Object.fromEntries(
    paths
      .map((path) => [path, parsePatterns(typed[path] ?? '')] as const)
      .filter(([, patterns]) => patterns.length > 0)
  );
