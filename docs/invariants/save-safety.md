# Save safety

Status: drafted 2026-11-28 from the owner's request; **awaiting the owner's confirmation**.

Each invariant names the test that holds it.

## S1. A live save is never removed before its bytes are in the vault

Before any file under a live save root is deleted, moved or overwritten, its exact content is
committed to the vault under the profile that owns it, and the commit is verified by hash against
the live file. If the commit or the check fails, the live files are left untouched.

Test: `tests/test_swap.py::test_swap_never_removes_live_files_before_verified_commit`

## S2. No swap while the game is running

A swap or restore for a game never starts while any process of that game is running. The game
would keep the old save in memory and write it back over the swapped one.

Test: `tests/test_swap.py::test_swap_refuses_while_game_running`

## S3. Only confirmed save roots are touched

Hotseat reads, copies or replaces files only under save roots the owner confirmed for that game.
Suggestions from Ludusavi, the session diff or an AI agent are candidates until confirmed, and
nothing outside a confirmed root is ever written.

Test: `tests/test_engine.py::test_candidates_are_never_swapped_until_confirmed`

## S4. Every swap can be undone

The live files a swap replaces are kept in a quarantine folder until a later swap of the same game
succeeds, beyond what the vault already holds. A swap that fails part-way puts the previous live
files back.

Test: `tests/test_swap.py::test_failed_swap_restores_previous_live_files`

## S5. History is append-only

The vault's history is never rewritten: no reset of committed history, no force-delete of commits,
no rewriting a profile's past. Rolling back creates a new commit whose content equals the chosen
restore point.

Test: `tests/test_vault.py::test_restore_point_rollback_appends_a_commit`

## S6. A profile's save is only ever written from that profile's own session

Progress made while files on disk belong to profile A is saved to A, whichever profile is selected
in the UI. If they differ when a game starts, the user is warned before progress is made.

Test: `tests/test_engine.py::test_session_snapshot_goes_to_the_on_disk_owner`

## S7. An AI agent never writes save files

An agent may only propose save paths. It runs without permission to modify files, its output is
validated, and its paths are candidates under S3.

Test: `tests/test_discovery.py::test_agent_output_only_produces_candidates`

Also: `tests/test_agents.py` (each agent's read-only mechanism: Claude's tool list, Codex's sandbox,
Antigravity's ACP permission answers) and `tests/test_context.py::test_shared_folders_of_any_prefix_are_rejected`.
