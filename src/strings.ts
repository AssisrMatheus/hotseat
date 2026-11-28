// Every user-visible string (AGENTS.md → TypeScript). Functions take the values they interpolate.
export const strings = {
  pluginName: 'Hotseat',
  pickerTitle: "Who's playing?",
  pickerOwnerTitle: 'Whose saves are on disk right now?',
  pickerOwnerHint:
    'Hotseat will file the current save under this profile before it starts swapping.',
  pickerOnDisk: 'Saves on disk',
  cancel: 'Cancel',
  switchingSaves: (name: string) => `Loading ${name}'s saves…`,
  launchBlockedTitle: "Saves weren't switched",
  launchBlocked: (message: string) =>
    `${message}\n\nThe game wasn't started, so nobody's save was touched.`,
  backedUp: (game: string) => `Saved this session of ${game}.`,
  foundCandidates: (game: string, count: number) =>
    `Found ${String(count)} possible save folder(s) for ${game}. Open Hotseat to review.`,
  sessionBackupFailed: (message: string) =>
    `End-of-session backup failed: ${message}`,

  sectionNextPlayer: 'Who plays next',
  sectionProfiles: 'Profiles',
  addProfile: 'Add profile',
  newProfileTitle: 'New profile',
  newProfileLabel: 'Name',
  save: 'Save',
  remove: 'Remove',
  removeProfileTitle: (name: string) => `Remove ${name}?`,
  removeProfileBody:
    "Their saves stay in Hotseat's history; they just won't be offered any more.",

  sectionThisGame: 'This game',
  noGame: 'Open a game in your library, or launch one, to manage its saves.',
  notManaged: "Hotseat isn't swapping this game's saves yet.",
  managedRoots: 'Save folders',
  onDiskOwner: (name: string) => `On disk now: ${name}`,
  cloudWarning:
    "Turn off Steam Cloud for this game (Properties → General). Otherwise Steam uploads whichever profile's save is on disk.",
  findLudusavi: 'Find with Ludusavi',
  findAgent: (agent: string) => `Ask ${agent} to find them`,
  findSession: 'Detect during next session',
  findSessionArmed:
    'Play the game once, then close it. Hotseat will list the folders it wrote to.',
  searching: 'Searching…',
  noneFound: 'No save folders found.',
  candidates: 'Possible save folders',
  useFolder: 'Use',
  widenFolder: 'Parent',
  dismiss: 'Dismiss',
  backupNow: 'Back up now',
  backupDone: 'Backed up.',
  backupUnchanged: 'Nothing changed since the last backup.',
  restorePoints: 'Restore points',
  stopManaging: 'Stop managing',
  stopManagingTitle: 'Stop managing this game?',
  stopManagingBody:
    'The files on disk stay as they are and the history is kept. Hotseat just stops swapping them.',

  sectionGames: 'Managed games',
  sectionSettings: 'Settings',
  agentLabel: 'AI agent for save discovery',
  agentAuto: 'Automatic',

  historyTitle: (game: string, profile: string) => `${game}: ${profile}`,
  historyEmpty: 'No restore points yet.',
  restore: 'Restore',
  restoreTitle: 'Restore this save?',
  restoreBody:
    'The current save is backed up first, so you can come back to it. Close the game before restoring.',
  restored: 'Restored.',
  errorTitle: 'Hotseat',
  close: 'Close',

  setupTitle: (game: string) => `Set up saves for ${game}`,
  setupIntro:
    'Hotseat keeps a separate save for each player. This is asked once per game.',
  setupSearching: (sources: string) =>
    `Looking for this game's save folders (${sources})…`,
  setupSearchingHint:
    "An AI agent may take a few minutes: it reads this game's folders and searches the web. It can't change any file.",
  setupSources: 'Ludusavi, then an AI agent',
  setupSkip: 'Skip and play',
  setupFound: "Pick the folders that hold this game's saves:",
  setupUse: 'Use selected and play',
  setupNoneFound:
    "Hotseat couldn't find this game's saves. It can watch this session and list the folders the game writes to; you'll confirm them in the Hotseat panel afterwards.",
  setupWatch: 'Watch this session',
  setupAgentNotes: 'Notes from the agent',
  setupErrors: 'What went wrong',
  setupFailed: (message: string) => `The search failed: ${message}`,
  confidenceLabel: {
    '': '',
    high: 'Sure',
    low: 'A guess',
    medium: 'Likely'
  },
  kindLabel: { saves: 'Saves', settings: 'Settings' },
  vaultLabel: 'Backups folder',
  vaultHint:
    "Every profile's saves and their history. Point it at a synced folder (Syncthing, Nextcloud) to keep a copy off this machine.",
  vaultChange: 'Change',
  vaultPrompt: 'Absolute path of an empty or new folder',
  sectionFirstLaunch: 'Set up new games on first launch',
  sectionFirstLaunchHint:
    "The first time you play a game Hotseat doesn't know, it offers to find its saves."
} as const;
