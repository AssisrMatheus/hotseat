// Pure decisions for the launch interceptor, kept apart from Steam's globals so they can be tested.
import type { Overview } from './schemas.ts';

/** Steam's game-action name for pressing Play. */
export const LAUNCH_ACTION = 'LaunchApp';

export type LaunchDecision =
  | { gameName: string; kind: 'ask' }
  | { gameName: string; kind: 'prepare'; profileId: string }
  | { gameName: null | string; kind: 'setup' }
  | { kind: 'pass' };

/**
 * - A managed game is always intercepted: its saves are backed up (and maybe swapped) before it
 *   starts. The picker is skipped when there's only one profile.
 * - A game Hotseat has never set up gets the first-launch setup, once: after the player finishes
 *   or skips it, the game's `setup` is no longer `new`.
 * - Everything else launches untouched, including every launch before the first overview loads.
 */
export const decideLaunch = (
  overview: null | Overview,
  appId: string,
  action: string
): LaunchDecision => {
  if (action !== LAUNCH_ACTION || overview === null) return { kind: 'pass' };
  const game = overview.games[appId];
  if (game?.managed) {
    const [only, ...others] = overview.profiles;
    if (only !== undefined && others.length === 0) {
      return { gameName: game.name, kind: 'prepare', profileId: only.id };
    }
    return { gameName: game.name, kind: 'ask' };
  }
  const firstLaunch = game === undefined || game.setup === 'new';
  if (overview.settings.first_launch_setup && firstLaunch) {
    return { gameName: game?.name ?? null, kind: 'setup' };
  }
  return { kind: 'pass' };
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
