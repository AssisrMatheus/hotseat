// Edit a profile: rename it, open the avatar picker page, or remove it.
import {
  DialogButton,
  Field,
  Focusable,
  ModalRoot,
  Navigation,
  showModal,
  TextField
} from '@decky/ui';
import { useState } from 'react';
import { api } from '../api.ts';
import { describeError } from '../i18n.ts';
import { m } from '../paraglide/messages.js';
import { isOk, type Profile } from '../schemas.ts';
import { refreshOverview } from '../store.ts';
import { Avatar } from './Avatar.tsx';
import { avatarRoute } from './AvatarPickerPage.tsx';
import { confirmAction, showMessage } from './dialogs.tsx';

const PREVIEW_SIZE_PX = 72;

const ProfileEditorModal = ({
  canRemove,
  closeModal,
  profile
}: {
  canRemove: boolean;
  closeModal?: () => void;
  profile: Profile;
}) => {
  const [name, setName] = useState(profile.name);

  const save = async () => {
    if (name.trim() !== profile.name) {
      const reply = await api.renameProfile(profile.id, name);
      if (!isOk(reply)) {
        showMessage(m.errorTitle(), describeError(reply));
        return;
      }
      await refreshOverview();
    }
    closeModal?.();
  };

  const choosePicture = () => {
    closeModal?.();
    Navigation.CloseSideMenus();
    Navigation.Navigate(avatarRoute(profile.id));
  };

  const remove = async () => {
    const confirmed = await confirmAction(
      m.removeProfileTitle({ name: profile.name }),
      m.removeProfileBody(),
      m.remove()
    );
    if (!confirmed) return;
    const reply = await api.removeProfile(profile.id);
    if (!isOk(reply)) {
      showMessage(m.errorTitle(), describeError(reply));
      return;
    }
    await refreshOverview();
    closeModal?.();
  };

  return (
    <ModalRoot closeModal={closeModal}>
      <h2 style={{ marginTop: 0 }}>{m.profileEditTitle()}</h2>
      <Field label={m.profileName()}>
        <TextField
          aria-label={m.profileName()}
          onChange={(event) => {
            setName(event.target.value);
          }}
          value={name}
        />
      </Field>
      <Field description={m.profilePictureHint()} label={m.profilePicture()}>
        <Focusable
          flow-children="horizontal"
          style={{ alignItems: 'center', display: 'flex', gap: 12 }}
        >
          <Avatar
            alt={m.profilePicture()}
            profile={profile}
            size={PREVIEW_SIZE_PX}
          />
          <DialogButton
            onClick={choosePicture}
            style={{ minWidth: 0, width: 'auto' }}
          >
            {m.profileChoosePicture()}
          </DialogButton>
        </Focusable>
      </Field>
      <Focusable
        flow-children="horizontal"
        style={{ display: 'flex', gap: 8, marginTop: 16 }}
      >
        <DialogButton
          disabled={name.trim() === ''}
          onClick={() => {
            void save();
          }}
        >
          {m.save()}
        </DialogButton>
        <DialogButton onClick={() => closeModal?.()}>{m.cancel()}</DialogButton>
        {canRemove && (
          <DialogButton
            onClick={() => {
              void remove();
            }}
          >
            {m.removeProfile()}
          </DialogButton>
        )}
      </Focusable>
    </ModalRoot>
  );
};

export const editProfile = (profile: Profile, canRemove: boolean) => {
  showModal(<ProfileEditorModal canRemove={canRemove} profile={profile} />);
};
