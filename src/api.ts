import { callable } from '@decky/api';
import type { z } from 'zod';
import {
  AddProfileSchema,
  type AgentChoice,
  type ApiError,
  CommitSchema,
  DiscoverSchema,
  HistorySchema,
  LaunchSchema,
  OkSchema,
  OverviewSchema,
  parseReply,
  SessionSchema,
  WidenSchema
} from './schemas.ts';

// eslint-disable-next-line @typescript-eslint/no-unnecessary-type-parameters -- Args is each route's declared argument tuple, given explicitly per route, the same contract as @decky/api's `callable`
const rpc = <Args extends unknown[], S extends z.ZodType>(
  route: string,
  schema: S
) => {
  const call = callable<Args, unknown>(route);
  return async (...args: Args): Promise<ApiError | z.infer<S>> => {
    try {
      return parseReply(schema, await call(...args));
    } catch (error: unknown) {
      return {
        error: 'RpcFailed',
        message: error instanceof Error ? error.message : String(error)
      };
    }
  };
};

export type DiscoverySource = 'agent' | 'ludusavi' | 'session';

export const api = {
  addProfile: rpc<[name: string], typeof AddProfileSchema>(
    'add_profile',
    AddProfileSchema
  ),
  confirmRoots: rpc<
    [appId: string, paths: string[], owner: string],
    typeof CommitSchema
  >('confirm_roots', CommitSchema),
  discover: rpc<
    [appId: string, source: DiscoverySource],
    typeof DiscoverSchema
  >('discover', DiscoverSchema),
  dismissCandidate: rpc<[appId: string, path: string], typeof OkSchema>(
    'dismiss_candidate',
    OkSchema
  ),
  getOverview: rpc<[], typeof OverviewSchema>('get_overview', OverviewSchema),
  history: rpc<[appId: string, profileId: string], typeof HistorySchema>(
    'history',
    HistorySchema
  ),
  prepareLaunch: rpc<[appId: string, profileId: string], typeof LaunchSchema>(
    'prepare_launch',
    LaunchSchema
  ),
  removeProfile: rpc<[profileId: string], typeof OkSchema>(
    'remove_profile',
    OkSchema
  ),
  restore: rpc<
    [appId: string, profileId: string, commit: string],
    typeof CommitSchema
  >('restore', CommitSchema),
  sessionEnded: rpc<[appId: string], typeof SessionSchema>(
    'session_ended',
    SessionSchema
  ),
  setActiveProfile: rpc<[profileId: string], typeof OkSchema>(
    'set_active_profile',
    OkSchema
  ),
  setAgent: rpc<[agent: AgentChoice], typeof OkSchema>('set_agent', OkSchema),
  snapshotNow: rpc<[appId: string], typeof CommitSchema>(
    'snapshot_now',
    CommitSchema
  ),
  trackGame: rpc<[appId: string, name: string], typeof OkSchema>(
    'track_game',
    OkSchema
  ),
  unmanage: rpc<[appId: string], typeof OkSchema>('unmanage', OkSchema),
  widenCandidate: rpc<[appId: string, path: string], typeof WidenSchema>(
    'widen_candidate',
    WidenSchema
  )
};
