from __future__ import annotations

from hotseat import agents
from hotseat.context import build
from hotseat.errors import InvalidRootError
from hotseat.roots import validate_root

from .fixtures import APP_ID, GAME_NAME, SHORTCUT_ID, SHORTCUT_NAME, MachineTestCase


class ContextTests(MachineTestCase):
    def test_a_shortcut_context_names_its_install_folder_and_prefix(self) -> None:
        context = build(SHORTCUT_ID, self.machine.shortcut_details(), self.engine.layout)  # type: ignore[arg-type]
        self.assertEqual(context.kind, "non-steam")
        self.assertEqual(context.name, SHORTCUT_NAME)
        self.assertEqual(context.install_dir, str(self.machine.shortcut_install))
        self.assertIn(str(self.machine.shortcut_prefix), context.prefixes)
        self.assertIn(str(self.machine.home / "Games" / "Heroic"), context.launcher_dirs)

    def test_a_steam_context_finds_the_proton_prefix_and_steam_cloud_folder(self) -> None:
        context = build(APP_ID, {}, self.engine.layout)
        self.assertEqual(context.kind, "steam")
        self.assertEqual(context.name, GAME_NAME)
        self.assertEqual(len(context.prefixes), 1)
        self.assertEqual(context.steam_cloud_dirs, [str(self.machine.cloud_root.parent)])

    def test_shared_folders_of_any_prefix_are_rejected(self) -> None:
        """Invariant S3, for prefixes Hotseat didn't create (Heroic, Lutris…)."""
        context = build(SHORTCUT_ID, self.machine.shortcut_details(), self.engine.layout)  # type: ignore[arg-type]
        for broad in (
            self.machine.shortcut_prefix,
            self.machine.shortcut_prefix / "drive_c",
            self.machine.shortcut_user,
            self.machine.shortcut_user / "AppData" / "LocalLow",
        ):
            with self.subTest(path=broad), self.assertRaises(InvalidRootError):
                validate_root(str(broad), self.engine.layout, SHORTCUT_ID, [self.engine.data_dir], context.allowed_bases())
        accepted = validate_root(
            str(self.machine.shortcut_save_root), self.engine.layout, SHORTCUT_ID, [self.engine.data_dir],
            context.allowed_bases(),
        )  # fmt: skip
        self.assertEqual(accepted, str(self.machine.shortcut_save_root))

    def test_the_prompt_gives_the_agent_the_game_its_folders_and_the_reply_format(self) -> None:
        context = build(SHORTCUT_ID, self.machine.shortcut_details(), self.engine.layout)  # type: ignore[arg-type]
        prompt = agents.render_prompt(context)
        for expected in (
            SHORTCUT_NAME,
            str(self.machine.shortcut_install / "Hollow.exe"),
            str(self.machine.shortcut_prefix),
            str(self.machine.shortcut_user / "AppData" / "LocalLow" / "Moth") + "/",
            "PCGamingWiki",
            '"paths"',
            "Read only",
        ):
            self.assertIn(expected, prompt)
        self.assertNotIn("${", prompt)
