// A full-screen page to pick a profile's picture from Steam's avatar catalogue (the Points Shop's
// animated avatars; see `hotseat.avatars`). Laid out like SteamGridDB's asset picker
// (github.com/SteamGridDB/decky-steamgriddb, `AssetTab.tsx`): a toolbar, then a grid of focusable
// tiles that loads more as it scrolls. No filters or tabs: a search box is all this needs.
import { toaster } from '@decky/api';
import {
  DialogButton,
  Focusable,
  Navigation,
  SteamSpinner,
  TextField,
  useParams
} from '@decky/ui';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../api.ts';
import { describeError } from '../i18n.ts';
import { m } from '../paraglide/messages.js';
import { type Avatar as SteamAvatar, isOk } from '../schemas.ts';
import { getCachedOverview, refreshOverview } from '../store.ts';
import { Avatar } from './Avatar.tsx';

export const AVATAR_ROUTE = '/hotseat/avatar/:profileId';
export const avatarRoute = (profileId: string) =>
  `/hotseat/avatar/${encodeURIComponent(profileId)}`;

const TILE_SIZE_PX = 136;
const SEARCH_DEBOUNCE_MS = 300;
// Start loading the next page this far before the end of the grid scrolls into view.
const LOAD_AHEAD_MARGIN = '600px';

const css = `
#hotseat-avatars { padding: 24px 2.8vw calc(var(--gamepadui-current-footer-height, 48px) + 16px); box-sizing: border-box; }
#hotseat-avatars .toolbar { display: flex; align-items: center; gap: 16px; margin-bottom: 16px; }
#hotseat-avatars .toolbar h2 { margin: 0; flex: 1; font-size: 24px; font-weight: 500; }
#hotseat-avatars .toolbar .search { width: 360px; }
#hotseat-avatars .grid { display: grid; justify-content: space-evenly; row-gap: 14px; column-gap: 10px;
  grid-template-columns: repeat(auto-fill, ${String(TILE_SIZE_PX)}px); }
#hotseat-avatars .tile { position: relative; width: ${String(TILE_SIZE_PX)}px; height: ${String(TILE_SIZE_PX)}px;
  background: #23262e; border-radius: 4px; overflow: hidden; outline: 3px solid transparent; outline-offset: 2px;
  transition: outline-color 100ms ease-out, transform 100ms ease-out; }
#hotseat-avatars .tile img { width: 100%; height: 100%; object-fit: cover; display: block; }
#hotseat-avatars .tile.gpfocus, #hotseat-avatars .tile:hover { outline-color: white; transform: scale(1.04); z-index: 2; }
#hotseat-avatars .tile.current { outline-color: #1a9fff; }
#hotseat-avatars .caption { position: absolute; left: 0; right: 0; bottom: 0; padding: 4px 6px; font-size: 12px;
  background: linear-gradient(transparent, rgba(0,0,0,.85)); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  opacity: 0; transition: opacity 100ms ease-out; }
#hotseat-avatars .tile.gpfocus .caption, #hotseat-avatars .tile:hover .caption { opacity: 1; }
#hotseat-avatars .status { display: flex; justify-content: center; padding: 24px; opacity: .8; }
`;

type Results = { avatars: SteamAvatar[]; total: number };

export const AvatarPickerPage = () => {
  const { profileId } = useParams<{ profileId: string }>();
  const profile = getCachedOverview()?.profiles.find((p) => p.id === profileId);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<null | Results>(null);
  const [error, setError] = useState<null | string>(null);
  const [loading, setLoading] = useState(false);
  const sentinel = useRef<HTMLDivElement>(null);

  const load = useCallback(async (search: string, offset: number) => {
    setLoading(true);
    const reply = await api.searchAvatars(search, offset);
    setLoading(false);
    if (!isOk(reply)) {
      setError(describeError(reply));
      return;
    }
    setError(null);
    setResults((previous) => ({
      avatars:
        offset === 0
          ? reply.avatars
          : [...(previous?.avatars ?? []), ...reply.avatars],
      total: reply.total
    }));
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      void load(query, 0);
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [load, query]);

  const hasMore = results !== null && results.avatars.length < results.total;
  useEffect(() => {
    if (sentinel.current === null || !hasMore || loading) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) void load(query, results.avatars.length);
      },
      { rootMargin: LOAD_AHEAD_MARGIN }
    );
    observer.observe(sentinel.current);
    return () => {
      observer.disconnect();
    };
  }, [hasMore, load, loading, query, results]);

  if (profile === undefined) return null;

  const apply = async (url: string) => {
    const reply = await api.setProfileAvatar(profile.id, url);
    if (!isOk(reply)) {
      toaster.toast({ body: describeError(reply), title: m.pluginName() });
      return;
    }
    await refreshOverview();
    toaster.toast({
      body: m.avatarApplied({ name: profile.name }),
      title: m.pluginName()
    });
    Navigation.NavigateBack();
  };

  return (
    <>
      <style>{css}</style>
      <div id="hotseat-avatars">
        <Focusable className="toolbar" flow-children="horizontal">
          <Avatar profile={profile} size={48} />
          <h2>{m.avatarPageTitle({ name: profile.name })}</h2>
          <div className="search">
            <TextField
              aria-label={m.avatarSearch()}
              onChange={(event) => {
                setQuery(event.target.value);
              }}
              placeholder={m.avatarSearchPlaceholder()}
              value={query}
            />
          </div>
          <DialogButton
            disabled={profile.avatar === ''}
            onClick={() => {
              void apply('');
            }}
            style={{ minWidth: 0, width: 'auto' }}
          >
            {m.profileUseInitial()}
          </DialogButton>
        </Focusable>

        {error !== null && <div className="status">{error}</div>}
        {results?.avatars.length === 0 && (
          <div className="status">{m.avatarNone()}</div>
        )}

        <Focusable className="grid">
          {results?.avatars.map((avatar) => (
            <Focusable
              className={
                avatar.url === profile.avatar ? 'tile current' : 'tile'
              }
              key={avatar.id}
              noFocusRing
              onActivate={() => {
                void apply(avatar.url);
              }}
              onClick={() => {
                void apply(avatar.url);
              }}
            >
              <img alt={avatar.title} loading="lazy" src={avatar.url} />
              <div aria-hidden className="caption">
                {avatar.title}
              </div>
            </Focusable>
          ))}
        </Focusable>
        <div ref={sentinel} />
        {(results === null || loading) && error === null && (
          <div aria-label={m.avatarLoading()} className="status" role="status">
            <SteamSpinner />
          </div>
        )}
      </div>
    </>
  );
};
