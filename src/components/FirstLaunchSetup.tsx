// The setup shown when a game that isn't set up is launched: find its save folders (Ludusavi,
// then an AI agent), let the player confirm them, then hand back to the launch. It comes back on
// every launch until the game is set up or the player picks "never for this game".
import {
  DialogButton,
  Field,
  Focusable,
  ModalRoot,
  showModal,
  Spinner,
  TextField,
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
import { filtersFor, formatPatterns } from '../patterns.ts';
import { type Candidate, type FindSavesResult, isOk } from '../schemas.ts';

export type SetupOutcome =
  | { kind: 'cancel' }
  | { kind: 'ignore' }
  | { kind: 'play' }
  | { filters: Record<string, string[]>; kind: 'use'; roots: string[] }
  | { kind: 'watch' };

// Steam Cloud is turned off only when Hotseat is about to look after this game's saves.
const MANAGES_SAVES = new Set<SetupOutcome['kind']>(['use', 'watch']);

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
  // Typed patterns per folder, prefilled with what the source suggested.
  const [patterns, setPatterns] = useState<Record<string, string>>({});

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
      setPatterns(
        Object.fromEntries(
          reply.candidates.map((c) => [c.path, formatPatterns(c.include)])
        )
      );
      setPhase({ kind: 'found', result: reply });
    });
  }, [appId]);

  const cloud = useCloudState(appId);
  // Asked up front and on by default: managed saves and Steam Cloud fight over the same files.
  const [disableCloud, setDisableCloud] = useState(true);

  const finish = (outcome: SetupOutcome) => {
    if (MANAGES_SAVES.has(outcome.kind) && cloud === 'on' && disableCloud)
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
        finish({ kind: 'cancel' });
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
            <div key={candidate.path}>
              <CandidateToggle
                candidate={candidate}
                checked={selected.has(candidate.path)}
                onChange={(on) => {
                  toggle(candidate.path, on);
                }}
              />
              {selected.has(candidate.path) && (
                <Field
                  childrenContainerWidth="max"
                  description={m.setupPatternsHint()}
                  label={m.setupPatterns()}
                >
                  <TextField
                    aria-label={m.setupPatterns()}
                    onChange={(event) => {
                      setPatterns({
                        ...patterns,
                        [candidate.path]: event.target.value
                      });
                    }}
                    placeholder={m.setupPatternsPlaceholder()}
                    value={patterns[candidate.path] ?? ''}
                  />
                </Field>
              )}
            </div>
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
              finish({
                filters: filtersFor([...selected], patterns),
                kind: 'use',
                roots: [...selected]
              });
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
            finish({ kind: 'play' });
          }}
        >
          {m.setupSkip()}
        </DialogButton>
        <DialogButton
          onClick={() => {
            finish({ kind: 'ignore' });
          }}
        >
          {m.setupIgnore()}
        </DialogButton>
      </Focusable>
    </ModalRoot>
  );
};

/** Run the setup. Resolves with what the player chose; closing it means "cancel": no launch. */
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
          settle({ kind: 'cancel' });
        }
      }
    );
  });
