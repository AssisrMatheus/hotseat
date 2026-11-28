// Pure decisions for the launch interceptor, kept apart from Steam's globals so they can be tested.
import type { Overview } from './schemas.ts';

/** Steam's game-action name for pressing Play. */
export const LAUNCH_ACTION = 'LaunchApp';

export type LaunchDecision =
  | { kind: 'ask'; gameName: string }
  | { kind: 'pass' }
  | { kind: 'prepare'; gameName: string; profileId: string };

/**
 * A managed game is always intercepted, because its saves are backed up (and maybe swapped)
 * before it starts. The picker is skipped when there's only one profile to pick.
 */
export const decideLaunch = (
  overview: null | Overview,
  appId: string,
  action: string
): LaunchDecision => {
  if (action !== LAUNCH_ACTION || overview === null) return { kind: 'pass' };
  const game = overview.games[appId];
  if (!game?.managed) return { kind: 'pass' };
  const [only, ...others] = overview.profiles;
  if (only !== undefined && others.length === 0) {
    return { gameName: game.name, kind: 'prepare', profileId: only.id };
  }
  return { gameName: game.name, kind: 'ask' };
};

/**
 * Our own relaunch after the swap fires the same event; these passes let it through once.
 * A pass expires so a launch that never happened can't let a later one skip the picker.
 */
export const PASS_TTL_MS = 30_000;

export const createPasses = (now: () => number = Date.now) => {
  const passes = new Map<string, number>();
  return {
    grant(appId: string) {
      passes.set(appId, now() + PASS_TTL_MS);
    },
    take(appId: string): boolean {
      const expires = passes.get(appId);
      passes.delete(appId);
      return expires !== undefined && expires >= now();
    }
  };
};
