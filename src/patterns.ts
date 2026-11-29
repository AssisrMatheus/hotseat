// File patterns for a save folder (`hotseat.selection`). The source that found the folder writes
// them (the agent, or Hotseat itself from the files it saw); the player only sees them.
import type { Candidate } from './schemas.ts';

export const formatPatterns = (patterns: readonly string[]): string =>
  patterns.join(', ');

/** The patterns to send for the chosen folders; a folder without any is managed whole. */
export const filtersFor = (
  chosen: readonly Pick<Candidate, 'include' | 'path'>[]
): Record<string, string[]> =>
  Object.fromEntries(
    chosen
      .filter((candidate) => candidate.include.length > 0)
      .map((candidate) => [candidate.path, candidate.include])
  );
