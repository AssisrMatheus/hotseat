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
import { type Candidate, type FindSavesResult, isOk } from '../schemas.ts';
import { strings } from '../strings.ts';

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
    strings.kindLabel[candidate.kind],
    strings.confidenceLabel[candidate.confidence],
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
    void api.findSaves(appId).then((reply) => {
      if (!isOk(reply)) {
        setPhase({ kind: 'failed', message: reply.message });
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

  const finish = (outcome: SetupOutcome) => {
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
      <h2 style={{ marginTop: 0 }}>{strings.setupTitle(gameName)}</h2>
      <div style={{ marginBottom: 12, opacity: 0.8 }}>{strings.setupIntro}</div>

      {phase.kind === 'searching' && (
        <Field
          description={strings.setupSearchingHint}
          label={strings.setupSearching(strings.setupSources)}
        >
          <Spinner style={{ height: 28 }} />
        </Field>
      )}

      {phase.kind === 'failed' && (
        <Field description={strings.setupFailed(phase.message)} />
      )}

      {found !== null && candidates.length > 0 && (
        <>
          <Field label={strings.setupFound} />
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
        <Field description={strings.setupNoneFound} />
      )}

      {found !== null && found.notes !== '' && (
        <Field description={found.notes} label={strings.setupAgentNotes} />
      )}
      {found !== null && found.errors.length > 0 && (
        <Field
          description={found.errors.join('\n')}
          label={strings.setupErrors}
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
            {strings.setupUse}
          </DialogButton>
        )}
        {phase.kind !== 'searching' && candidates.length === 0 && (
          <DialogButton
            onClick={() => {
              finish({ kind: 'watch' });
            }}
          >
            {strings.setupWatch}
          </DialogButton>
        )}
        <DialogButton
          onClick={() => {
            finish({ kind: 'skip' });
          }}
        >
          {strings.setupSkip}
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
