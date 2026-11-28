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
  close: 'Close'
} as const;
