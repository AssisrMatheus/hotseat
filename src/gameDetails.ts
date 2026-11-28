// Reads what Steam knows about a game for the backend's game context (`hotseat.context`).
import type { GameDetails } from './api.ts';
import { isShortcut, storeAppId } from './steamApps.ts';

export const gameDetails = (appId: string): GameDetails => {
  const id = storeAppId(appId);
  const overview = appStore.GetAppOverviewByAppID(id);
  const details = appDetailsStore.GetAppDetails(id);
  const name = overview?.display_name ?? '';
  if (!isShortcut(appId) || details === null) {
    return { compat_tool: details?.strCompatToolName ?? '', name };
  }
  return {
    compat_tool: details.strCompatToolName,
    exe: details.strShortcutExe,
    launch_options: details.strShortcutLaunchOptions,
    name,
    start_dir: details.strShortcutStartDir
  };
};

export const displayName = (appId: string): string =>
  appStore.GetAppOverviewByAppID(storeAppId(appId))?.display_name ?? appId;
