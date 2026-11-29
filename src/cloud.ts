// Steam Cloud for one game. Hotseat swaps saves under one Steam account, and Steam Cloud keeps one
// save per account, so it must be off for managed games or Steam uploads whichever profile's save
// is on disk. Read from Steam's app details; turned off with the client's own toggle.
import { useEffect, useState } from 'react';
import { storeAppId } from './steamApps.ts';

export type CloudState = 'off' | 'on' | 'unavailable' | 'unknown';

export const cloudState = (appId: string): CloudState => {
  const details = appDetailsStore.GetAppDetails(storeAppId(appId));
  if (details === null) return 'unknown';
  if (!details.bCloudAvailable) return 'unavailable';
  return details.bCloudEnabledForApp ? 'on' : 'off';
};

/** Turn Steam Cloud off for a game. A no-op unless it's on: Steam only offers a toggle. */
export const turnOffCloud = (appId: string) => {
  if (cloudState(appId) === 'on')
    SteamClient.Apps.ToggleAppSteamCloudEnabled(storeAppId(appId));
};

/** The game's Steam Cloud state, kept current as Steam updates the app's details. */
export const useCloudState = (appId: string): CloudState => {
  const [state, setState] = useState(() => cloudState(appId));
  useEffect(() => {
    setState(cloudState(appId));
    const registration = SteamClient.Apps.RegisterForAppDetails(
      storeAppId(appId),
      (details) => {
        setState(
          !details.bCloudAvailable
            ? 'unavailable'
            : details.bCloudEnabledForApp
              ? 'on'
              : 'off'
        );
      }
    );
    return () => {
      registration.unregister();
    };
  }, [appId]);
  return state;
};
