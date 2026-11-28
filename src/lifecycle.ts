// Steam hooks: intercept Play, and back up when a game exits.
//
// Interception uses Steam's undocumented game-action API, typed in @decky/ui: cancel the launch
// Steam just started, do Hotseat's part (first-launch setup, who's playing, the swap), then start
// the game ourselves with a one-time pass.
import { toaster } from '@decky/api';
// @decky/ui's root entry doesn't re-export this enum's value; the module itself is plain JS.
import { ELaunchSource } from '@decky/ui/dist/globals/steam-client/App.js';
import { api } from './api.ts';
import { runFirstLaunchSetup } from './components/FirstLaunchSetup.tsx';
import { pickProfile } from './components/ProfilePicker.tsx';
import { showMessage } from './components/dialogs.tsx';
import { displayName, gameDetails } from './gameDetails.ts';
import {
  createPasses,
  decideLaunch,
  LAUNCH_ACTION,
  type LaunchDecision
} from './launchPolicy.ts';
import { isOk, type Overview } from './schemas.ts';
import { normalizeAppId, runGameId } from './steamApps.ts';
import { getCachedOverview, refreshOverview } from './store.ts';
import { strings } from './strings.ts';

const RUN_GAME_DEFAULT_PARAM = -1;

const passes = createPasses();
let lastAppId: null | string = null;

/** The game the user last pressed Play on, for the panel's default selection. */
export const getLastAppId = () => lastAppId;

const startGame = (appId: string) => {
  passes.grant(appId);
  SteamClient.Apps.RunGame(
    runGameId(appId),
    '',
    RUN_GAME_DEFAULT_PARAM,
    ELaunchSource._2ftLibraryDetails
  );
};

const toast = (body: string) => {
  toaster.toast({ body, title: strings.pluginName });
};

const pickWhoIsPlaying = async (
  overview: Overview,
  appId: string,
  gameName: string
) => {
  const [only, ...others] = overview.profiles;
  if (only !== undefined && others.length === 0) return only.id;
  return pickProfile({
    highlight: overview.games[appId]?.on_disk ?? null,
    profiles: overview.profiles,
    subtitle: gameName,
    title: strings.pickerTitle
  });
};

/**
 * The one-time setup. Returns true when the game is now managed and the normal flow should
 * continue, false when it should just launch untouched.
 */
const firstLaunch = async (
  appId: string,
  gameName: string
): Promise<boolean> => {
  await api.trackGame(appId, gameDetails(appId));
  const outcome = await runFirstLaunchSetup(appId, gameName);
  if (outcome.kind === 'skip') {
    await api.finishSetup(appId, 'skipped');
    return false;
  }
  if (outcome.kind === 'watch') {
    const reply = await api.discover(appId, 'session');
    await api.finishSetup(appId, 'skipped');
    if (!isOk(reply)) toast(reply.message);
    return false;
  }
  const overview = getCachedOverview();
  if (overview === null) return false;
  const [only, ...others] = overview.profiles;
  const owner =
    only !== undefined && others.length === 0
      ? only.id
      : await pickProfile({
          highlight: overview.active_profile,
          profiles: overview.profiles,
          subtitle: strings.pickerOwnerHint,
          title: strings.pickerOwnerTitle
        });
  if (owner === null) {
    await api.finishSetup(appId, 'skipped');
    return false;
  }
  const reply = await api.confirmRoots(appId, outcome.roots, owner);
  if (!isOk(reply)) {
    showMessage(strings.errorTitle, reply.message);
    return false;
  }
  return true;
};

const runIntercepted = async (
  appId: string,
  decision: Exclude<LaunchDecision, { kind: 'pass' }>
) => {
  const gameName = decision.gameName ?? displayName(appId);
  if (decision.kind === 'setup') {
    const managed = await firstLaunch(appId, gameName);
    await refreshOverview();
    if (!managed) {
      startGame(appId);
      return;
    }
  }
  const overview = getCachedOverview();
  if (overview === null) return;
  const profileId =
    decision.kind === 'prepare'
      ? decision.profileId
      : await pickWhoIsPlaying(overview, appId, gameName);
  if (profileId === null) return;
  const profileName =
    overview.profiles.find((profile) => profile.id === profileId)?.name ??
    profileId;
  toast(strings.switchingSaves(profileName));

  const reply = await api.prepareLaunch(appId, profileId);
  void refreshOverview();
  if (!isOk(reply)) {
    showMessage(
      strings.launchBlockedTitle,
      strings.launchBlocked(reply.message)
    );
    return;
  }
  startGame(appId);
};

const onGameExit = async (appId: string) => {
  const game = getCachedOverview()?.games[appId];
  if (game === undefined) return;
  const reply = await api.sessionEnded(appId);
  void refreshOverview();
  if (!isOk(reply)) {
    toast(strings.sessionBackupFailed(reply.message));
    return;
  }
  if (reply.commit !== null) toast(strings.backedUp(game.name));
  if (reply.candidates > 0)
    toast(strings.foundCandidates(game.name, reply.candidates));
};

export const registerLifecycle = (): (() => void) => {
  const actions = SteamClient.Apps.RegisterForGameActionStart(
    (actionId, rawAppId, action) => {
      if (action !== LAUNCH_ACTION) return;
      const appId = normalizeAppId(rawAppId);
      lastAppId = appId;
      if (passes.take(appId)) return;
      const decision = decideLaunch(getCachedOverview(), appId, action);
      if (decision.kind === 'pass') return;
      // Cancel before any await: Steam keeps launching while we ask.
      SteamClient.Apps.CancelGameAction(actionId);
      void runIntercepted(appId, decision);
    }
  );
  const lifetimes =
    SteamClient.GameSessions.RegisterForAppLifetimeNotifications(
      (notification) => {
        if (!notification.bRunning)
          void onGameExit(normalizeAppId(notification.unAppID));
      }
    );
  return () => {
    actions.unregister();
    lifetimes.unregister();
  };
};
