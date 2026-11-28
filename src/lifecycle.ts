// Steam hooks: intercept Play for managed games, and back up when a game exits.
//
// Interception uses Steam's undocumented game-action API, typed in @decky/ui: cancel the launch
// Steam just started, swap saves, then start the game ourselves with a one-time pass.
import { toaster } from '@decky/api';
// @decky/ui's root entry doesn't re-export this enum's value; the module itself is plain JS.
import { ELaunchSource } from '@decky/ui/dist/globals/steam-client/App.js';
import { api } from './api.ts';
import { pickProfile } from './components/ProfilePicker.tsx';
import { showMessage } from './components/dialogs.tsx';
import {
  createPasses,
  decideLaunch,
  LAUNCH_ACTION,
  type LaunchDecision
} from './launchPolicy.ts';
import { isOk } from './schemas.ts';
import { getCachedOverview, refreshOverview } from './store.ts';
import { strings } from './strings.ts';

const RUN_GAME_DEFAULT_PARAM = -1;

const passes = createPasses();
let lastAppId: null | string = null;

/** The game the user last pressed Play on, for the panel's default selection. */
export const getLastAppId = () => lastAppId;

const runIntercepted = async (
  appId: string,
  decision: Exclude<LaunchDecision, { kind: 'pass' }>
) => {
  const overview = getCachedOverview();
  if (overview === null) return;
  const profileId =
    decision.kind === 'prepare'
      ? decision.profileId
      : await pickProfile({
          highlight: overview.games[appId]?.on_disk ?? null,
          profiles: overview.profiles,
          subtitle: decision.gameName,
          title: strings.pickerTitle
        });
  if (profileId === null) return;
  const profileName =
    overview.profiles.find((profile) => profile.id === profileId)?.name ??
    profileId;
  toaster.toast({
    body: strings.switchingSaves(profileName),
    title: strings.pluginName
  });

  const reply = await api.prepareLaunch(appId, profileId);
  void refreshOverview();
  if (!isOk(reply)) {
    showMessage(
      strings.launchBlockedTitle,
      strings.launchBlocked(reply.message)
    );
    return;
  }
  passes.grant(appId);
  SteamClient.Apps.RunGame(
    appId,
    '',
    RUN_GAME_DEFAULT_PARAM,
    ELaunchSource._2ftLibraryDetails
  );
};

const onGameExit = async (appId: string) => {
  const game = getCachedOverview()?.games[appId];
  if (game === undefined) return;
  const reply = await api.sessionEnded(appId);
  void refreshOverview();
  if (!isOk(reply)) {
    toaster.toast({
      body: strings.sessionBackupFailed(reply.message),
      title: strings.pluginName
    });
    return;
  }
  if (reply.commit !== null) {
    toaster.toast({
      body: strings.backedUp(game.name),
      title: strings.pluginName
    });
  }
  if (reply.candidates > 0) {
    toaster.toast({
      body: strings.foundCandidates(game.name, reply.candidates),
      title: strings.pluginName
    });
  }
};

export const registerLifecycle = (): (() => void) => {
  const actions = SteamClient.Apps.RegisterForGameActionStart(
    (actionId, appId, action) => {
      if (action !== LAUNCH_ACTION) return;
      lastAppId = appId;
      if (passes.take(appId)) return;
      const decision = decideLaunch(getCachedOverview(), appId, action);
      if (decision.kind === 'pass') return;
      // Cancel before any await: Steam keeps launching while we ask who's playing.
      SteamClient.Apps.CancelGameAction(actionId);
      void runIntercepted(appId, decision);
    }
  );
  const lifetimes =
    SteamClient.GameSessions.RegisterForAppLifetimeNotifications(
      (notification) => {
        if (!notification.bRunning)
          void onGameExit(String(notification.unAppID));
      }
    );
  return () => {
    actions.unregister();
    lifetimes.unregister();
  };
};
