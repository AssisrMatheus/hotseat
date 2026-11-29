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
import { describeError, steamLanguage } from './i18n.ts';
import {
  createPasses,
  decideLaunch,
  LAUNCH_ACTION,
  type LaunchDecision
} from './launchPolicy.ts';
import { m } from './paraglide/messages.js';
import { isOk, type Overview } from './schemas.ts';
import { normalizeAppId, runGameId } from './steamApps.ts';
import { getCachedOverview, refreshOverview } from './store.ts';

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
  toaster.toast({ body, title: m.pluginName() });
};

const pickWhoIsPlaying = async (
  overview: Overview,
  highlight: null | string,
  subtitle: string
) => {
  const [only, ...others] = overview.profiles;
  if (only !== undefined && others.length === 0) return only.id;
  return pickProfile({
    highlight,
    profiles: overview.profiles,
    subtitle,
    title: m.pickerTitle()
  });
};

/** Hand the profile's saves to the game, then start it. Nothing starts if the swap failed. */
const launchAs = async (appId: string, profileId: string) => {
  const name =
    getCachedOverview()?.profiles.find((profile) => profile.id === profileId)
      ?.name ?? profileId;
  toast(m.switchingSaves({ name }));
  const reply = await api.prepareLaunch(appId, profileId);
  void refreshOverview();
  if (!isOk(reply)) {
    showMessage(
      m.launchBlockedTitle(),
      m.launchBlocked({ message: describeError(reply) })
    );
    return;
  }
  startGame(appId);
};

/**
 * Setup for a game that isn't set up yet, then the normal flow: who's playing, swap, start.
 * Only "use" sets the game up; every other answer leaves it to be asked on the next launch,
 * except "never for this game".
 */
const runSetup = async (appId: string, gameName: string) => {
  await api.trackGame(appId, gameDetails(appId));
  const outcome = await runFirstLaunchSetup(appId, gameName);
  switch (outcome.kind) {
    case 'cancel':
      return;
    case 'play':
      startGame(appId);
      return;
    case 'ignore': {
      const reply = await api.finishSetup(appId, 'ignored');
      void refreshOverview();
      if (!isOk(reply)) toast(describeError(reply));
      startGame(appId);
      return;
    }
    case 'watch': {
      const reply = await api.discover(appId, 'session', steamLanguage);
      if (!isOk(reply)) toast(describeError(reply));
      startGame(appId);
      return;
    }
    case 'use':
      break;
  }
  const overview = await refreshOverview();
  if (!isOk(overview)) {
    showMessage(m.errorTitle(), describeError(overview));
    return;
  }
  // Nobody owns the saves on disk yet: they become the picked player's, so the swap is a no-op
  // and the launch only takes the first backup.
  const profileId = await pickWhoIsPlaying(
    overview,
    overview.active_profile,
    m.pickerFirstHint({ game: gameName })
  );
  if (profileId === null) return;
  const reply = await api.confirmRoots(
    appId,
    outcome.roots,
    profileId,
    outcome.filters
  );
  void refreshOverview();
  if (!isOk(reply)) {
    showMessage(m.errorTitle(), describeError(reply));
    return;
  }
  await launchAs(appId, profileId);
};

const runIntercepted = async (
  appId: string,
  decision: Exclude<LaunchDecision, { kind: 'pass' }>
) => {
  const gameName = decision.gameName ?? displayName(appId);
  if (decision.kind === 'setup') {
    await runSetup(appId, gameName);
    return;
  }
  const overview = getCachedOverview();
  if (overview === null) return;
  const profileId =
    decision.kind === 'prepare'
      ? decision.profileId
      : await pickWhoIsPlaying(
          overview,
          overview.games[appId]?.on_disk ?? null,
          gameName
        );
  if (profileId === null) return;
  await launchAs(appId, profileId);
};

const onGameExit = async (appId: string) => {
  const game = getCachedOverview()?.games[appId];
  if (game === undefined) return;
  const reply = await api.sessionEnded(appId);
  void refreshOverview();
  if (!isOk(reply)) {
    toast(m.sessionBackupFailed({ message: describeError(reply) }));
    return;
  }
  if (reply.commit !== null) toast(m.backedUp({ game: game.name }));
  if (reply.candidates > 0)
    toast(m.foundCandidates({ game: game.name, count: reply.candidates }));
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
