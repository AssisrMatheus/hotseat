import {
  ButtonItem,
  DialogButton,
  DropdownItem,
  Field,
  Focusable,
  PanelSection,
  PanelSectionRow,
  Router,
  Spinner,
  ToggleField
} from '@decky/ui';
import { useState } from 'react';
import { api, type DiscoverySource } from '../api.ts';
import { turnOffCloud, useCloudState } from '../cloud.ts';
import { displayName, gameDetails } from '../gameDetails.ts';
import {
  confidenceLabel,
  describeError,
  kindLabel,
  steamLanguage
} from '../i18n.ts';
import { getLastAppId } from '../lifecycle.ts';
import { m } from '../paraglide/messages.js';
import { formatPatterns } from '../patterns.ts';
import {
  AGENT_CHOICES,
  AgentChoiceSchema,
  type ApiError,
  type Candidate,
  type Game,
  isError,
  isOk,
  type Overview
} from '../schemas.ts';
import { normalizeAppId } from '../steamApps.ts';
import { refreshOverview, useOverview } from '../store.ts';
import { Avatar } from './Avatar.tsx';
import { confirmAction, promptText, showMessage } from './dialogs.tsx';
import { showHistory } from './HistoryModal.tsx';
import { editProfile } from './ProfileEditor.tsx';
import { pickProfile } from './ProfilePicker.tsx';

const AVATAR_SMALL_PX = 44;
const AVATAR_ICON_PX = 28;
// Long prefix paths don't fit the panel; keep the end, which names the game's folder.
const PATH_TAIL_SEGMENTS = 3;

const shortPath = (path: string) =>
  '…/' + path.split('/').slice(-PATH_TAIL_SEGMENTS).join('/');

const gameName = (overview: Overview, appId: string) =>
  overview.games[appId]?.name ?? displayName(appId);

/** Run an action, surface its error, then refresh. */
const act = async <T extends object>(
  reply: Promise<ApiError | T>,
  done?: string
) => {
  const result = await reply;
  if (isError(result)) showMessage(m.errorTitle(), describeError(result));
  else if (done !== undefined) showMessage(m.errorTitle(), done);
  await refreshOverview();
  return result;
};

const NextPlayerSection = ({ overview }: { overview: Overview }) => (
  <PanelSection title={m.sectionNextPlayer()}>
    <PanelSectionRow>
      <Focusable
        flow-children="horizontal"
        style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}
      >
        {overview.profiles.map((profile) => (
          <DialogButton
            key={profile.id}
            onClick={() => {
              void act(api.setActiveProfile(profile.id));
            }}
            style={{
              border: `3px solid ${profile.id === overview.active_profile ? 'white' : 'transparent'}`,
              minWidth: 0,
              padding: 2,
              width: 'auto'
            }}
          >
            <Avatar
              alt={profile.name}
              profile={profile}
              size={AVATAR_SMALL_PX}
            />
          </DialogButton>
        ))}
      </Focusable>
    </PanelSectionRow>
  </PanelSection>
);

const ProfilesSection = ({ overview }: { overview: Overview }) => {
  const add = async () => {
    const name = await promptText(m.newProfileTitle(), m.newProfileLabel());
    if (name !== null) await act(api.addProfile(name));
  };
  return (
    <PanelSection title={m.sectionProfiles()}>
      {overview.profiles.map((profile) => (
        <PanelSectionRow key={profile.id}>
          <ButtonItem
            icon={<Avatar profile={profile} size={AVATAR_ICON_PX} />}
            label={profile.name}
            layout="inline"
            onClick={() => {
              editProfile(profile, overview.profiles.length > 1);
            }}
          >
            {m.edit()}
          </ButtonItem>
        </PanelSectionRow>
      ))}
      <PanelSectionRow>
        <ButtonItem
          layout="below"
          onClick={() => {
            void add();
          }}
        >
          {m.addProfile()}
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
};

const CandidateRow = ({
  appId,
  candidate,
  overview
}: {
  appId: string;
  candidate: Candidate;
  overview: Overview;
}) => {
  const use = async () => {
    const owner = await pickProfile({
      highlight: overview.active_profile,
      profiles: overview.profiles,
      subtitle: m.pickerOwnerHint(),
      title: m.pickerOwnerTitle()
    });
    if (owner === null) return;
    const game = overview.games[appId];
    const roots = [...(game?.roots ?? []), candidate.path];
    const filters = { ...game?.filters };
    if (candidate.include.length > 0)
      filters[candidate.path] = candidate.include;
    await act(api.confirmRoots(appId, roots, owner, filters));
  };
  return (
    <Field
      bottomSeparator="standard"
      description={[
        kindLabel(candidate.kind),
        confidenceLabel(candidate.confidence),
        candidate.include.length > 0
          ? m.candidateOnly({ patterns: formatPatterns(candidate.include) })
          : '',
        candidate.note
      ]
        .filter((part) => part !== '')
        .join(' · ')}
      label={shortPath(candidate.path)}
    >
      <Focusable flow-children="horizontal" style={{ display: 'flex', gap: 4 }}>
        <DialogButton
          onClick={() => void use()}
          style={{ minWidth: 0, padding: '4px 10px' }}
        >
          {m.useFolder()}
        </DialogButton>
        <DialogButton
          onClick={() => void act(api.widenCandidate(appId, candidate.path))}
          style={{ minWidth: 0, padding: '4px 10px' }}
        >
          {m.widenFolder()}
        </DialogButton>
        <DialogButton
          onClick={() => void act(api.dismissCandidate(appId, candidate.path))}
          style={{ minWidth: 0, padding: '4px 10px' }}
        >
          {m.dismiss()}
        </DialogButton>
      </Focusable>
    </Field>
  );
};

const DiscoveryButtons = ({
  appId,
  overview
}: {
  appId: string;
  overview: Overview;
}) => {
  const [busy, setBusy] = useState(false);
  const run = async (source: DiscoverySource) => {
    setBusy(true);
    await api.trackGame(appId, gameDetails(appId));
    const reply = await api.discover(appId, source, steamLanguage);
    setBusy(false);
    if (!isOk(reply)) showMessage(m.errorTitle(), describeError(reply));
    else if (source === 'session')
      showMessage(m.errorTitle(), m.findSessionArmed());
    else if (reply.added === 0) showMessage(m.errorTitle(), m.noneFound());
    await refreshOverview();
  };
  const agent =
    overview.settings.agent === 'auto'
      ? overview.agents[0]
      : overview.settings.agent;
  return (
    <>
      {busy && (
        <PanelSectionRow>
          <Field label={m.searching()}>
            <Spinner style={{ height: 24 }} />
          </Field>
        </PanelSectionRow>
      )}
      {overview.ludusavi && (
        <PanelSectionRow>
          <ButtonItem
            disabled={busy}
            layout="below"
            onClick={() => void run('ludusavi')}
          >
            {m.findLudusavi()}
          </ButtonItem>
        </PanelSectionRow>
      )}
      {agent !== undefined && (
        <PanelSectionRow>
          <ButtonItem
            disabled={busy}
            layout="below"
            onClick={() => void run('agent')}
          >
            {m.findAgent({ agent })}
          </ButtonItem>
        </PanelSectionRow>
      )}
      <PanelSectionRow>
        <ButtonItem
          disabled={busy}
          layout="below"
          onClick={() => void run('session')}
        >
          {m.findSession()}
        </ButtonItem>
      </PanelSectionRow>
    </>
  );
};

const CloudRow = ({ appId }: { appId: string }) => {
  const cloud = useCloudState(appId);
  if (cloud === 'unavailable' || cloud === 'unknown') return null;
  return (
    <PanelSectionRow>
      {cloud === 'on' ? (
        <ButtonItem
          description={m.cloudOn()}
          layout="below"
          onClick={() => {
            turnOffCloud(appId);
          }}
        >
          {m.cloudTurnOff()}
        </ButtonItem>
      ) : (
        <Field description={m.cloudOff()} />
      )}
    </PanelSectionRow>
  );
};

const MoveSavesRow = ({
  appId,
  game,
  overview
}: {
  appId: string;
  game: Game;
  overview: Overview;
}) => {
  const [moving, setMoving] = useState(false);
  const { profiles } = overview;
  if (profiles.length < 2) return null;

  const move = async () => {
    const sourceId = await pickProfile({
      highlight: game.on_disk,
      profiles,
      subtitle: game.name,
      title: m.moveSource()
    });
    const source = profiles.find((profile) => profile.id === sourceId);
    if (source === undefined) return;

    const recipients = profiles.filter((profile) => profile.id !== source.id);
    const targetId = await pickProfile({
      highlight: game.on_disk,
      profiles: recipients,
      subtitle: m.moveFrom({ game: game.name, source: source.name }),
      title: m.moveTarget()
    });
    const target = recipients.find((profile) => profile.id === targetId);
    if (target === undefined) return;

    const names = { game: game.name, source: source.name, target: target.name };
    if (
      !(await confirmAction(
        m.moveTitle(names),
        m.moveBody(names),
        m.moveSaves()
      ))
    )
      return;
    setMoving(true);
    try {
      await act(api.moveSaves(appId, source.id, target.id), m.moveDone(names));
    } finally {
      setMoving(false);
    }
  };

  return (
    <PanelSectionRow>
      <ButtonItem disabled={moving} layout="below" onClick={() => void move()}>
        {moving ? m.movingSaves() : m.moveSaves()}
      </ButtonItem>
    </PanelSectionRow>
  );
};

const ManagedGame = ({
  appId,
  game,
  overview
}: {
  appId: string;
  game: Game;
  overview: Overview;
}) => {
  const owner = overview.profiles.find(
    (profile) => profile.id === game.on_disk
  );
  const stop = async () => {
    if (
      await confirmAction(
        m.stopManagingTitle(),
        m.stopManagingBody(),
        m.stopManaging()
      )
    ) {
      await act(api.unmanage(appId));
    }
  };
  const backup = async () => {
    const reply = await api.snapshotNow(appId);
    showMessage(
      m.errorTitle(),
      isOk(reply)
        ? reply.commit === null
          ? m.backupUnchanged()
          : m.backupDone()
        : describeError(reply)
    );
  };
  return (
    <>
      <PanelSectionRow>
        <Field
          description={game.roots
            .map((root) => {
              const patterns = game.filters[root] ?? [];
              return patterns.length === 0
                ? shortPath(root)
                : m.rootWithPatterns({
                    path: shortPath(root),
                    patterns: formatPatterns(patterns)
                  });
            })
            .join('\n')}
          label={
            owner === undefined
              ? m.managedRoots()
              : m.onDiskOwner({ name: owner.name })
          }
        />
      </PanelSectionRow>
      <CloudRow appId={appId} />
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={() => void backup()}>
          {m.backupNow()}
        </ButtonItem>
      </PanelSectionRow>
      <MoveSavesRow appId={appId} game={game} overview={overview} />
      {overview.profiles.map((profile) => (
        <PanelSectionRow key={profile.id}>
          <ButtonItem
            label={`${m.restorePoints()}: ${profile.name}`}
            layout="inline"
            onClick={() => {
              showHistory({
                appId,
                gameName: game.name,
                profileId: profile.id,
                profileName: profile.name
              });
            }}
          >
            {m.restore()}
          </ButtonItem>
        </PanelSectionRow>
      ))}
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={() => void stop()}>
          {m.stopManaging()}
        </ButtonItem>
      </PanelSectionRow>
    </>
  );
};

const GameSection = ({
  appId,
  overview
}: {
  appId: null | string;
  overview: Overview;
}) => {
  if (appId === null) {
    return (
      <PanelSection title={m.sectionThisGame()}>
        <PanelSectionRow>
          <Field description={m.noGame()} />
        </PanelSectionRow>
      </PanelSection>
    );
  }
  const game = overview.games[appId];
  return (
    <PanelSection title={gameName(overview, appId)}>
      {game?.managed ? (
        <ManagedGame appId={appId} game={game} overview={overview} />
      ) : (
        <>
          <PanelSectionRow>
            <Field description={m.notManaged()} />
          </PanelSectionRow>
          <DiscoveryButtons appId={appId} overview={overview} />
        </>
      )}
      {game !== undefined && game.candidates.length > 0 && (
        <>
          <PanelSectionRow>
            <Field label={m.candidates()} />
          </PanelSectionRow>
          {game.candidates.map((candidate) => (
            <PanelSectionRow key={candidate.path}>
              <CandidateRow
                appId={appId}
                candidate={candidate}
                overview={overview}
              />
            </PanelSectionRow>
          ))}
        </>
      )}
    </PanelSection>
  );
};

const GamesSection = ({
  onSelect,
  overview
}: {
  onSelect: (appId: string) => void;
  overview: Overview;
}) => {
  const entries = Object.entries(overview.games).filter(
    ([, game]) => game.managed
  );
  if (entries.length === 0) return null;
  return (
    <PanelSection title={m.sectionGames()}>
      {entries.map(([appId, game]) => (
        <PanelSectionRow key={appId}>
          <ButtonItem
            layout="below"
            onClick={() => {
              onSelect(appId);
            }}
          >
            {game.name}
          </ButtonItem>
        </PanelSectionRow>
      ))}
    </PanelSection>
  );
};

const SettingsSection = ({ overview }: { overview: Overview }) => (
  <PanelSection title={m.sectionSettings()}>
    <PanelSectionRow>
      <DropdownItem
        label={m.agentLabel()}
        onChange={(option) => {
          const parsed = AgentChoiceSchema.safeParse(option.data);
          if (parsed.success) void act(api.setAgent(parsed.data));
        }}
        rgOptions={AGENT_CHOICES.map((choice) => ({
          data: choice,
          label: choice === 'auto' ? m.agentAuto() : choice
        }))}
        selectedOption={overview.settings.agent}
      />
    </PanelSectionRow>
    <PanelSectionRow>
      <ButtonItem
        description={`${overview.vault_dir}\n${m.vaultHint()}`}
        label={m.vaultLabel()}
        layout="below"
        onClick={() => {
          void (async () => {
            const path = await promptText(m.vaultLabel(), m.vaultPrompt());
            if (path !== null) await act(api.setVaultDir(path));
          })();
        }}
      >
        {m.vaultChange()}
      </ButtonItem>
    </PanelSectionRow>
    <PanelSectionRow>
      <ToggleField
        checked={overview.settings.first_launch_setup}
        description={m.sectionFirstLaunchHint()}
        label={m.sectionFirstLaunch()}
        onChange={(checked) => {
          void act(api.setFirstLaunchSetup(checked));
        }}
      />
    </PanelSectionRow>
  </PanelSection>
);

const initialAppId = () => {
  const running = Router.MainRunningApp?.appid;
  return running === undefined ? getLastAppId() : normalizeAppId(running);
};

export const Panel = () => {
  const overview = useOverview();
  const [appId, setAppId] = useState(initialAppId);
  if (overview === null) {
    return (
      <PanelSection>
        <Spinner style={{ height: 32 }} />
      </PanelSection>
    );
  }
  return (
    <>
      <NextPlayerSection overview={overview} />
      <GameSection appId={appId} overview={overview} />
      <GamesSection onSelect={setAppId} overview={overview} />
      <ProfilesSection overview={overview} />
      <SettingsSection overview={overview} />
    </>
  );
};
