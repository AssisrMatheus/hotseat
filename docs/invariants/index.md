# Invariants

Promises Hotseat keeps whatever the task. They come from the owner's request ("very careful without
losing the save file", "roll back to a previous day", "don't override the other person's save").

**Rule:** an agent never edits, reinterprets or removes an invariant, and never writes code that
breaks one. When a task would change one, contradicts one, or is ambiguous against one, stop and
tell the user which one and why, before writing code. A new invariant is added only with the
owner's confirmation; a reversed one is marked `Retired` with the date and what replaced it, and its
text stays.

| File                               | Domain                                             |
| ---------------------------------- | -------------------------------------------------- |
| [`save-safety.md`](save-safety.md) | Copying, moving, deleting and restoring save files |
