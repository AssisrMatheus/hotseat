// The "Who's playing?" screen: big avatar tiles in a row, like a streaming service's profile
// switcher, navigable with the D-pad. Steam marks the focused element with `gpfocus`.
import { DialogButton, Focusable, ModalRoot, showModal } from '@decky/ui';
import type { Profile } from '../schemas.ts';
import { strings } from '../strings.ts';

const TILE_SIZE_PX = 132;

const css = `
.hotseat-picker { display: flex; flex-direction: column; align-items: center; gap: 28px; padding: 32px 8px 16px; }
.hotseat-picker h1 { margin: 0; font-size: 34px; font-weight: 300; letter-spacing: 0.5px; }
.hotseat-picker .hotseat-subtitle { margin-top: -18px; opacity: 0.65; font-size: 16px; text-align: center; }
.hotseat-tiles { display: flex; flex-wrap: wrap; justify-content: center; gap: 28px; }
.hotseat-tile.DialogButton { width: auto; min-width: 0; padding: 0; background: transparent !important; box-shadow: none; display: flex; flex-direction: column; align-items: center; gap: 12px; }
.hotseat-avatar { width: ${String(TILE_SIZE_PX)}px; height: ${String(TILE_SIZE_PX)}px; border-radius: 10px; display: flex; align-items: center; justify-content: center; font-size: 60px; font-weight: 600; color: white; border: 3px solid transparent; transition: transform 120ms ease-out, border-color 120ms ease-out; }
.hotseat-name { font-size: 18px; color: #9a9a9a; transition: color 120ms ease-out; }
.hotseat-tile.gpfocus .hotseat-avatar, .hotseat-tile:hover .hotseat-avatar { border-color: white; transform: scale(1.06); }
.hotseat-tile.gpfocus .hotseat-name, .hotseat-tile:hover .hotseat-name { color: white; }
.hotseat-badge { font-size: 12px; opacity: 0.7; margin-top: -8px; }
`;

type PickerProps = {
  closeModal?: () => void;
  highlight: null | string;
  onPick: (profileId: null | string) => void;
  profiles: Profile[];
  subtitle: string;
  title: string;
};

const initial = (name: string) => (name.trim()[0] ?? '?').toUpperCase();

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
              <div
                className="hotseat-avatar"
                style={{ background: profile.color }}
              >
                {initial(profile.name)}
              </div>
              <div className="hotseat-name">{profile.name}</div>
              {profile.id === highlight && (
                <div className="hotseat-badge">{strings.pickerOnDisk}</div>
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
