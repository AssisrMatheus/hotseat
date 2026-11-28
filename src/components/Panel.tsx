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
import { displayName, gameDetails } from '../gameDetails.ts';
import { getLastAppId } from '../lifecycle.ts';
import {
  AGENT_CHOICES,
  AgentChoiceSchema,
  type ApiError,
  type Candidate,
  type Game,
  isError,
  isOk,
  type Overview,
  type Profile
} from '../schemas.ts';
import { normalizeAppId } from '../steamApps.ts';
import { refreshOverview, useOverview } from '../store.ts';
import { strings } from '../strings.ts';
import { confirmAction, promptText, showMessage } from './dialogs.tsx';
import { showHistory } from './HistoryModal.tsx';
import { pickProfile } from './ProfilePicker.tsx';

const AVATAR_SMALL_PX = 44;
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
  if (isError(result)) showMessage(strings.errorTitle, result.message);
  else if (done !== undefined) showMessage(strings.errorTitle, done);
  await refreshOverview();
  return result;
};

const Avatar = ({ active, profile }: { active: boolean; profile: Profile }) => (
  <div
    style={{
      alignItems: 'center',
      background: profile.color,
      border: `3px solid ${active ? 'white' : 'transparent'}`,
      borderRadius: 8,
      color: 'white',
      display: 'flex',
      fontSize: 20,
      fontWeight: 600,
      height: AVATAR_SMALL_PX,
      justifyContent: 'center',
      width: AVATAR_SMALL_PX
    }}
  >
    {(profile.name.trim()[0] ?? '?').toUpperCase()}
  </div>
);

const NextPlayerSection = ({ overview }: { overview: Overview }) => (
  <PanelSection title={strings.sectionNextPlayer}>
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
            style={{ minWidth: 0, padding: 4, width: 'auto' }}
          >
            <Avatar
              active={profile.id === overview.active_profile}
              profile={profile}
            />
          </DialogButton>
        ))}
      </Focusable>
    </PanelSectionRow>
  </PanelSection>
);

const ProfilesSection = ({ overview }: { overview: Overview }) => {
  const add = async () => {
    const name = await promptText(
      strings.newProfileTitle,
      strings.newProfileLabel
    );
    if (name !== null) await act(api.addProfile(name));
  };
  const remove = async (profile: Profile) => {
    if (
      await confirmAction(
        strings.removeProfileTitle(profile.name),
        strings.removeProfileBody,
        strings.remove
      )
    ) {
      await act(api.removeProfile(profile.id));
    }
  };
  return (
    <PanelSection title={strings.sectionProfiles}>
      {overview.profiles.map((profile) => (
        <PanelSectionRow key={profile.id}>
          <ButtonItem
            disabled={overview.profiles.length === 1}
            label={profile.name}
            layout="inline"
            onClick={() => {
              void remove(profile);
            }}
          >
            {strings.remove}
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
          {strings.addProfile}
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
      subtitle: strings.pickerOwnerHint,
      title: strings.pickerOwnerTitle
    });
    if (owner === null) return;
    const roots = [...(overview.games[appId]?.roots ?? []), candidate.path];
    await act(api.confirmRoots(appId, roots, owner));
  };
  return (
    <Field
      bottomSeparator="standard"
      description={[
        strings.kindLabel[candidate.kind],
        strings.confidenceLabel[candidate.confidence],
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
          {strings.useFolder}
        </DialogButton>
        <DialogButton
          onClick={() => void act(api.widenCandidate(appId, candidate.path))}
          style={{ minWidth: 0, padding: '4px 10px' }}
        >
          {strings.widenFolder}
        </DialogButton>
        <DialogButton
          onClick={() => void act(api.dismissCandidate(appId, candidate.path))}
          style={{ minWidth: 0, padding: '4px 10px' }}
        >
          {strings.dismiss}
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
    const reply = await api.discover(appId, source);
    setBusy(false);
    if (!isOk(reply)) showMessage(strings.errorTitle, reply.message);
    else if (source === 'session')
      showMessage(strings.errorTitle, strings.findSessionArmed);
    else if (reply.added === 0)
      showMessage(strings.errorTitle, strings.noneFound);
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
          <Field label={strings.searching}>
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
            {strings.findLudusavi}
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
            {strings.findAgent(agent)}
          </ButtonItem>
        </PanelSectionRow>
      )}
      <PanelSectionRow>
        <ButtonItem
          disabled={busy}
          layout="below"
          onClick={() => void run('session')}
        >
          {strings.findSession}
        </ButtonItem>
      </PanelSectionRow>
    </>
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
        strings.stopManagingTitle,
        strings.stopManagingBody,
        strings.stopManaging
      )
    ) {
      await act(api.unmanage(appId));
    }
  };
  const backup = async () => {
    const reply = await api.snapshotNow(appId);
    showMessage(
      strings.errorTitle,
      isOk(reply)
        ? reply.commit === null
          ? strings.backupUnchanged
          : strings.backupDone
        : reply.message
    );
  };
  return (
    <>
      <PanelSectionRow>
        <Field
          description={game.roots.map(shortPath).join('\n')}
          label={
            owner === undefined
              ? strings.managedRoots
              : strings.onDiskOwner(owner.name)
          }
        />
      </PanelSectionRow>
      <PanelSectionRow>
        <Field description={strings.cloudWarning} />
      </PanelSectionRow>
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={() => void backup()}>
          {strings.backupNow}
        </ButtonItem>
      </PanelSectionRow>
      {overview.profiles.map((profile) => (
        <PanelSectionRow key={profile.id}>
          <ButtonItem
            label={`${strings.restorePoints}: ${profile.name}`}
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
            {strings.restore}
          </ButtonItem>
        </PanelSectionRow>
      ))}
      <PanelSectionRow>
        <ButtonItem layout="below" onClick={() => void stop()}>
          {strings.stopManaging}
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
      <PanelSection title={strings.sectionThisGame}>
        <PanelSectionRow>
          <Field description={strings.noGame} />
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
            <Field description={strings.notManaged} />
          </PanelSectionRow>
          <DiscoveryButtons appId={appId} overview={overview} />
        </>
      )}
      {game !== undefined && game.candidates.length > 0 && (
        <>
          <PanelSectionRow>
            <Field label={strings.candidates} />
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
    <PanelSection title={strings.sectionGames}>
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
  <PanelSection title={strings.sectionSettings}>
    <PanelSectionRow>
      <DropdownItem
        label={strings.agentLabel}
        onChange={(option) => {
          const parsed = AgentChoiceSchema.safeParse(option.data);
          if (parsed.success) void act(api.setAgent(parsed.data));
        }}
        rgOptions={AGENT_CHOICES.map((choice) => ({
          data: choice,
          label: choice === 'auto' ? strings.agentAuto : choice
        }))}
        selectedOption={overview.settings.agent}
      />
    </PanelSectionRow>
    <PanelSectionRow>
      <ButtonItem
        description={`${overview.vault_dir}\n${strings.vaultHint}`}
        label={strings.vaultLabel}
        layout="below"
        onClick={() => {
          void (async () => {
            const path = await promptText(
              strings.vaultLabel,
              strings.vaultPrompt
            );
            if (path !== null) await act(api.setVaultDir(path));
          })();
        }}
      >
        {strings.vaultChange}
      </ButtonItem>
    </PanelSectionRow>
    <PanelSectionRow>
      <ToggleField
        checked={overview.settings.first_launch_setup}
        description={strings.sectionFirstLaunchHint}
        label={strings.sectionFirstLaunch}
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
