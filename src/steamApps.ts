// Steam app ids, for Steam games and non-Steam shortcuts alike.
//
// Steam's events hand out a shortcut's id in several forms: unsigned 32-bit, signed 32-bit, or the
// 64-bit game id (app id << 32 | 0x02000000). Hotseat keys everything by the unsigned 32-bit id,
// as the backend does (`hotseat.steam.normalize_app_id`). RunGame needs the 64-bit id for a
// shortcut; passing the app id is a silent no-op (learned from unifideck's `getShortcutRunGameId`).

const UINT32_RANGE = 2n ** 32n;
const SHORTCUT_APP_ID_MIN = 2n ** 31n;
const SHORTCUT_GAME_ID_FLAG = 0x02000000n;

export const normalizeAppId = (raw: number | string): string => {
  let value = BigInt(raw);
  if (value < 0n) value += UINT32_RANGE;
  if (value >= UINT32_RANGE) value >>= 32n;
  return value.toString();
};

export const isShortcut = (appId: string): boolean =>
  BigInt(appId) >= SHORTCUT_APP_ID_MIN;

export const shortcutGameId = (appId: string): string =>
  ((BigInt(appId) << 32n) | SHORTCUT_GAME_ID_FLAG).toString();

/** The id RunGame accepts for this app. */
export const runGameId = (appId: string): string =>
  isShortcut(appId) ? shortcutGameId(appId) : appId;

/**
 * The id Steam's `appStore` and `appDetailsStore` take: the unsigned app id, for shortcuts too.
 * (Checked on a live client: the signed form of a shortcut's id finds nothing.)
 */
export const storeAppId = (appId: string): number => Number(BigInt(appId));
