import {
  ConfirmModal,
  DialogButton,
  Field,
  Focusable,
  ModalRoot,
  showModal,
  TextField
} from '@decky/ui';
import { useState } from 'react';
import { strings } from '../strings.ts';

export const showMessage = (title: string, body: string) => {
  showModal(
    <ConfirmModal
      bAlertDialog
      strDescription={<span style={{ whiteSpace: 'pre-wrap' }}>{body}</span>}
      strOKButtonText={strings.close}
      strTitle={title}
    />
  );
};

/** Resolves true when the user confirms. */
export const confirmAction = (title: string, body: string, okText: string) =>
  new Promise<boolean>((resolve) => {
    showModal(
      <ConfirmModal
        bDestructiveWarning
        onCancel={() => {
          resolve(false);
        }}
        onOK={() => {
          resolve(true);
        }}
        strDescription={body}
        strOKButtonText={okText}
        strTitle={title}
      />
    );
  });

const TextPromptModal = ({
  closeModal,
  label,
  onDone,
  title
}: {
  closeModal?: () => void;
  label: string;
  onDone: (value: null | string) => void;
  title: string;
}) => {
  const [value, setValue] = useState('');
  return (
    <ModalRoot
      closeModal={() => {
        onDone(null);
        closeModal?.();
      }}
    >
      <h2>{title}</h2>
      <Field label={label}>
        <TextField
          onChange={(event) => {
            setValue(event.target.value);
          }}
          value={value}
        />
      </Field>
      <Focusable
        flow-children="horizontal"
        style={{ display: 'flex', gap: 8, marginTop: 16 }}
      >
        <DialogButton
          disabled={value.trim() === ''}
          onClick={() => {
            onDone(value.trim());
            closeModal?.();
          }}
        >
          {strings.save}
        </DialogButton>
        <DialogButton
          onClick={() => {
            onDone(null);
            closeModal?.();
          }}
        >
          {strings.cancel}
        </DialogButton>
      </Focusable>
    </ModalRoot>
  );
};

export const promptText = (title: string, label: string) =>
  new Promise<null | string>((resolve) => {
    showModal(<TextPromptModal label={label} onDone={resolve} title={title} />);
  });
