// Shapes of every backend reply. The frontend never trusts an RPC result without parsing it
// (AGENTS.md → TypeScript, Rule). Kept free of Decky imports so tests can load it.
import { z } from 'zod';

export const ApiErrorSchema = z.object({
  error: z.string(),
  message: z.string()
});
export type ApiError = z.infer<typeof ApiErrorSchema>;

const ok = <T extends z.ZodRawShape>(shape: T) =>
  z.object({ ok: z.literal(true), ...shape });

export const ProfileSchema = z.object({
  // A Steam avatar image URL, or '' for the coloured initial.
  avatar: z.string(),
  color: z.string(),
  id: z.string(),
  name: z.string()
});
export type Profile = z.infer<typeof ProfileSchema>;

export const CONFIDENCES = ['high', 'medium', 'low', ''] as const;
export const CandidateSchema = z.object({
  confidence: z.enum(CONFIDENCES),
  include: z.array(z.string()),
  kind: z.enum(['saves', 'settings']),
  note: z.string(),
  path: z.string(),
  source: z.string()
});
export type Candidate = z.infer<typeof CandidateSchema>;

export const SETUP_STATES = ['new', 'done', 'ignored'] as const;
export const GameSchema = z.object({
  candidates: z.array(CandidateSchema),
  filters: z.record(z.string(), z.array(z.string())),
  managed: z.boolean(),
  name: z.string(),
  on_disk: z.string().nullable(),
  roots: z.array(z.string()),
  setup: z.enum(SETUP_STATES)
});
export type Game = z.infer<typeof GameSchema>;

export const AGENT_CHOICES = [
  'auto',
  'claude',
  'codex',
  'antigravity'
] as const;
export const AgentChoiceSchema = z.enum(AGENT_CHOICES);
export type AgentChoice = z.infer<typeof AgentChoiceSchema>;

export const OverviewSchema = ok({
  active_profile: z.string(),
  agents: z.array(z.string()),
  games: z.record(z.string(), GameSchema),
  ludusavi: z.boolean(),
  profiles: z.array(ProfileSchema),
  settings: z.object({
    agent: AgentChoiceSchema,
    first_launch_setup: z.boolean()
  }),
  vault_dir: z.string()
});
export type Overview = z.infer<typeof OverviewSchema>;

export const OkSchema = ok({});
export const AvatarSchema = z.object({
  appid: z.string(),
  id: z.string(),
  still: z.url(),
  title: z.string(),
  url: z.url()
});
export type Avatar = z.infer<typeof AvatarSchema>;
export const AvatarSearchSchema = ok({
  avatars: z.array(AvatarSchema),
  total: z.number()
});
export const AddProfileSchema = ok({ profile: ProfileSchema });
export const LaunchSchema = ok({ managed: z.boolean(), swapped: z.boolean() });
export const SessionSchema = ok({
  candidates: z.number(),
  commit: z.string().nullable(),
  managed: z.boolean()
});
export const CommitSchema = ok({ commit: z.string().nullable() });
export const DiscoverSchema = ok({ added: z.number() });
export const WidenSchema = ok({ path: z.string() });
export const FindSavesSchema = ok({
  candidates: z.array(CandidateSchema),
  errors: z.array(z.string()),
  notes: z.string(),
  tried: z.array(z.string())
});
export type FindSavesResult = z.infer<typeof FindSavesSchema>;
export const HistorySchema = ok({
  points: z.array(
    z.object({ commit: z.string(), message: z.string(), timestamp: z.number() })
  )
});
export type RestorePoint = z.infer<typeof HistorySchema>['points'][number];

/** Parse a backend reply: the success shape, else the error shape, else an InvalidResponse error. */
export const parseReply = <S extends z.ZodType>(
  schema: S,
  raw: unknown
): ApiError | z.infer<S> => {
  const success = schema.safeParse(raw);
  if (success.success) return success.data;
  const failure = ApiErrorSchema.safeParse(raw);
  if (failure.success) return failure.data;
  return { error: 'InvalidResponse', message: success.error.message };
};

/** Errors are values without an `ok` key; narrow by its presence (AGENTS.md → Errors are values). */
export const isOk = <T extends object>(
  reply: ApiError | T
): reply is Exclude<T, ApiError> => 'ok' in reply;

/** The other side of `isOk`, for generic callers where TypeScript can't narrow the else branch. */
export const isError = (reply: object): reply is ApiError => !('ok' in reply);
