// The one-time setup shown the first time an unconfigured game is launched: find its save
// folders (Ludusavi, then an AI agent), let the player confirm them, then hand back to the launch.
import {
  DialogButton,
  Field,
  Focusable,
  ModalRoot,
  showModal,
  Spinner,
  ToggleField
} from '@decky/ui';
import { useEffect, useState } from 'react';
import { api } from '../api.ts';
import { turnOffCloud, useCloudState } from '../cloud.ts';
import {
  confidenceLabel,
  describeError,
  kindLabel,
  steamLanguage
} from '../i18n.ts';
import { m } from '../paraglide/messages.js';
import { type Candidate, type FindSavesResult, isOk } from '../schemas.ts';

export type SetupOutcome =
  { kind: 'skip' } | { kind: 'use'; roots: string[] } | { kind: 'watch' };

type Phase =
  | { kind: 'failed'; message: string }
  | { kind: 'found'; result: FindSavesResult }
  | { kind: 'searching' };

// Preselect what the source was confident about; a guess has to be picked on purpose.
const PRESELECTED = new Set<Candidate['confidence']>(['high', 'medium']);

const CandidateToggle = ({
  candidate,
  checked,
  onChange
}: {
  candidate: Candidate;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) => {
  const tags = [
    kindLabel(candidate.kind),
    confidenceLabel(candidate.confidence),
    candidate.source
  ].filter((tag) => tag !== '');
  return (
    <ToggleField
      checked={checked}
      description={
        <>
          <div style={{ opacity: 0.8 }}>{tags.join(' · ')}</div>
          {candidate.note !== '' && <div>{candidate.note}</div>}
        </>
      }
      label={<span style={{ wordBreak: 'break-all' }}>{candidate.path}</span>}
      onChange={onChange}
    />
  );
};

const SetupModal = ({
  appId,
  closeModal,
  gameName,
  onDone
}: {
  appId: string;
  closeModal?: () => void;
  gameName: string;
  onDone: (outcome: SetupOutcome) => void;
}) => {
  const [phase, setPhase] = useState<Phase>({ kind: 'searching' });
  const [selected, setSelected] = useState<Set<string>>(new Set());

  useEffect(() => {
    void api.findSaves(appId, steamLanguage).then((reply) => {
      if (!isOk(reply)) {
        setPhase({ kind: 'failed', message: describeError(reply) });
        return;
      }
      setSelected(
        new Set(
          reply.candidates
            .filter((c) => PRESELECTED.has(c.confidence))
            .map((c) => c.path)
        )
      );
      setPhase({ kind: 'found', result: reply });
    });
  }, [appId]);

  const cloud = useCloudState(appId);
  // Asked up front and on by default: managed saves and Steam Cloud fight over the same files.
  const [disableCloud, setDisableCloud] = useState(true);

  const finish = (outcome: SetupOutcome) => {
    if (outcome.kind !== 'skip' && cloud === 'on' && disableCloud)
      turnOffCloud(appId);
    if (phase.kind === 'searching') void api.cancelSearch(appId);
    onDone(outcome);
    closeModal?.();
  };

  const toggle = (path: string, on: boolean) => {
    const next = new Set(selected);
    if (on) next.add(path);
    else next.delete(path);
    setSelected(next);
  };

  const found = phase.kind === 'found' ? phase.result : null;
  const candidates = found?.candidates ?? [];

  return (
    <ModalRoot
      bAllowFullSize
      closeModal={() => {
        finish({ kind: 'skip' });
      }}
    >
      <h2 style={{ marginTop: 0 }}>{m.setupTitle({ game: gameName })}</h2>
      <div style={{ marginBottom: 12, opacity: 0.8 }}>{m.setupIntro()}</div>

      {phase.kind === 'searching' && (
        <Field
          description={m.setupSearchingHint()}
          label={m.setupSearching({ sources: m.setupSources() })}
        >
          <Spinner style={{ height: 28 }} />
        </Field>
      )}

      {phase.kind === 'failed' && (
        <Field description={m.setupFailed({ message: phase.message })} />
      )}

      {found !== null && candidates.length > 0 && (
        <>
          <Field label={m.setupFound()} />
          {candidates.map((candidate) => (
            <CandidateToggle
              candidate={candidate}
              checked={selected.has(candidate.path)}
              key={candidate.path}
              onChange={(on) => {
                toggle(candidate.path, on);
              }}
            />
          ))}
        </>
      )}

      {phase.kind !== 'searching' && candidates.length === 0 && (
        <Field description={m.setupNoneFound()} />
      )}

      {found !== null && found.notes !== '' && (
        <Field description={found.notes} label={m.setupAgentNotes()} />
      )}
      {found !== null && found.errors.length > 0 && (
        <Field description={found.errors.join('\n')} label={m.setupErrors()} />
      )}

      {cloud === 'on' && (
        <ToggleField
          checked={disableCloud}
          description={m.setupCloudHint()}
          label={m.setupCloud()}
          onChange={setDisableCloud}
        />
      )}

      <Focusable
        flow-children="horizontal"
        style={{ display: 'flex', gap: 8, marginTop: 16 }}
      >
        {candidates.length > 0 && (
          <DialogButton
            disabled={selected.size === 0}
            onClick={() => {
              finish({ kind: 'use', roots: [...selected] });
            }}
          >
            {m.setupUse()}
          </DialogButton>
        )}
        {phase.kind !== 'searching' && candidates.length === 0 && (
          <DialogButton
            onClick={() => {
              finish({ kind: 'watch' });
            }}
          >
            {m.setupWatch()}
          </DialogButton>
        )}
        <DialogButton
          onClick={() => {
            finish({ kind: 'skip' });
          }}
        >
          {m.setupSkip()}
        </DialogButton>
      </Focusable>
    </ModalRoot>
  );
};

/** Run the first-launch setup. Resolves with what the player chose; closing it means "skip". */
export const runFirstLaunchSetup = (appId: string, gameName: string) =>
  new Promise<SetupOutcome>((resolve) => {
    let settled = false;
    const settle = (outcome: SetupOutcome) => {
      if (!settled) {
        settled = true;
        resolve(outcome);
      }
    };
    showModal(
      <SetupModal appId={appId} gameName={gameName} onDone={settle} />,
      window,
      {
        fnOnClose: () => {
          void api.cancelSearch(appId);
          settle({ kind: 'skip' });
        }
      }
    );
  });
