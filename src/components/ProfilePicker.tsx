// The "Who's playing?" screen: a row of profile tiles, like a streaming service's profile switcher,
// navigable with the D-pad. Steam marks the focused element with `gpfocus`.
import { DialogButton, Focusable, ModalRoot, showModal } from '@decky/ui';
import { m } from '../paraglide/messages.js';
import type { Profile } from '../schemas.ts';
import { AVATAR_RADIUS_PX, Avatar } from './Avatar.tsx';

const AVATAR_SIZE_PX = 92;
const TILE_PADDING_PX = 10;

// Steam's (and themes') button styles are overridden so the tile is a plain square card: the
// picture and name sit inside it, and focus fills it white.
const css = `
.hotseat-picker { display: flex; flex-direction: column; align-items: center; gap: 24px; padding: 28px 8px 12px; }
.hotseat-picker h1 { margin: 0; font-size: 32px; font-weight: 300; letter-spacing: 0.5px; }
.hotseat-picker .hotseat-subtitle { margin-top: -14px; opacity: 0.65; font-size: 16px; text-align: center; }
.hotseat-tiles { display: flex; flex-wrap: wrap; justify-content: center; gap: 16px; }
.hotseat-picker .hotseat-tile.DialogButton {
  width: auto !important; min-width: 0 !important; height: auto !important;
  padding: ${String(TILE_PADDING_PX)}px !important;
  border-radius: ${String(AVATAR_RADIUS_PX + TILE_PADDING_PX / 2)}px !important;
  background: transparent !important; box-shadow: none !important;
  display: flex; flex-direction: column; align-items: center; gap: 8px;
  transition: background-color 120ms ease-out;
}
.hotseat-tile .hotseat-name { font-size: 16px; line-height: 20px; color: #b8bcbf; max-width: ${String(AVATAR_SIZE_PX)}px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.hotseat-tile .hotseat-badge { font-size: 11px; line-height: 14px; opacity: 0.7; }
.hotseat-picker .hotseat-tile.DialogButton.gpfocus, .hotseat-picker .hotseat-tile.DialogButton:hover { background: white !important; }
.hotseat-tile.gpfocus .hotseat-name, .hotseat-tile:hover .hotseat-name,
.hotseat-tile.gpfocus .hotseat-badge, .hotseat-tile:hover .hotseat-badge { color: #16191c; }
`;

type PickerProps = {
  closeModal?: () => void;
  highlight: null | string;
  onPick: (profileId: null | string) => void;
  profiles: Profile[];
  subtitle: string;
  title: string;
};

const ProfilePickerModal = ({
  closeModal,
  highlight,
  onPick,
  profiles,
  subtitle,
  title
}: PickerProps) => {
  const choose = (profileId: null | string) => {
    onPick(profileId);
    closeModal?.();
  };
  return (
    <ModalRoot
      bAllowFullSize
      closeModal={() => {
        choose(null);
      }}
      onCancel={() => {
        choose(null);
      }}
    >
      <style>{css}</style>
      <div className="hotseat-picker">
        <h1>{title}</h1>
        <div className="hotseat-subtitle">{subtitle}</div>
        <Focusable className="hotseat-tiles" flow-children="horizontal">
          {profiles.map((profile) => (
            <DialogButton
              className="hotseat-tile"
              key={profile.id}
              onClick={() => {
                choose(profile.id);
              }}
            >
              <Avatar profile={profile} size={AVATAR_SIZE_PX} />
              <div className="hotseat-name">{profile.name}</div>
              {profile.id === highlight && (
                <div className="hotseat-badge">{m.pickerOnDisk()}</div>
              )}
            </DialogButton>
          ))}
        </Focusable>
      </div>
    </ModalRoot>
  );
};

/** Show the picker. Resolves to the chosen profile id, or null if it was dismissed. */
export const pickProfile = (
  options: Omit<PickerProps, 'closeModal' | 'onPick'>
) =>
  new Promise<null | string>((resolve) => {
    let settled = false;
    const settle = (value: null | string) => {
      if (!settled) {
        settled = true;
        resolve(value);
      }
    };
    showModal(<ProfilePickerModal {...options} onPick={settle} />, window, {
      fnOnClose: () => {
        settle(null);
      }
    });
  });
