import { DialogButton, Field, ModalRoot, showModal, Spinner } from '@decky/ui';
import { useEffect, useState } from 'react';
import { api } from '../api.ts';
import { type ApiError, isOk, type RestorePoint } from '../schemas.ts';
import { strings } from '../strings.ts';
import { confirmAction, showMessage } from './dialogs.tsx';

type Props = {
  appId: string;
  closeModal?: () => void;
  gameName: string;
  profileId: string;
  profileName: string;
};

const formatWhen = (timestamp: number) =>
  new Date(timestamp * 1000).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short'
  });

const HistoryModal = ({
  appId,
  closeModal,
  gameName,
  profileId,
  profileName
}: Props) => {
  const [points, setPoints] = useState<ApiError | null | RestorePoint[]>(null);

  useEffect(() => {
    void api.history(appId, profileId).then((reply) => {
      setPoints(isOk(reply) ? reply.points : reply);
    });
  }, [appId, profileId]);

  const restore = async (point: RestorePoint) => {
    if (
      !(await confirmAction(
        strings.restoreTitle,
        strings.restoreBody,
        strings.restore
      ))
    )
      return;
    const reply = await api.restore(appId, profileId, point.commit);
    showMessage(
      strings.errorTitle,
      isOk(reply) ? strings.restored : reply.message
    );
    closeModal?.();
  };

  return (
    <ModalRoot bAllowFullSize closeModal={closeModal}>
      <h2>{strings.historyTitle(gameName, profileName)}</h2>
      {points === null && <Spinner style={{ height: 32 }} />}
      {points !== null && !Array.isArray(points) && <div>{points.message}</div>}
      {Array.isArray(points) && points.length === 0 && (
        <div>{strings.historyEmpty}</div>
      )}
      {Array.isArray(points) &&
        points.map((point) => (
          <Field
            description={point.message}
            key={point.commit}
            label={formatWhen(point.timestamp)}
          >
            <DialogButton
              onClick={() => {
                void restore(point);
              }}
              style={{ minWidth: 120 }}
            >
              {strings.restore}
            </DialogButton>
          </Field>
        ))}
    </ModalRoot>
  );
};

export const showHistory = (props: Omit<Props, 'closeModal'>) => {
  showModal(<HistoryModal {...props} />);
};
