from __future__ import annotations

import json
import os
import time
from unittest import mock

from hotseat import avatars
from hotseat.errors import InvalidProfileError

from .fixtures import APP_ID, MachineTestCase


def _definition(defid: int, appid: str, title: str) -> dict[str, object]:
    return {"defid": defid, "appid": int(appid), "community_item_data": {
        "item_title": title, "item_image_small": f"{defid}.gif", "item_image_large": f"{defid}.jpg"}}  # fmt: skip


PAGES = {
    "": {"definitions": [_definition(1, "10", "Kitty Hat Avatar"), _definition(2, APP_ID, "Quest Hero")],
         "next_cursor": "page2"},
    "page2": {"definitions": [_definition(3, "20", "Kitty Portal Avatar"), {"broken": True}], "next_cursor": ""},
}  # fmt: skip


class AvatarTests(MachineTestCase):
    def fake_api(self, cursor: str) -> dict[str, object]:
        self.calls += 1
        return PAGES[cursor]

    def setUp(self) -> None:
        super().setUp()
        self.calls = 0
        self._api = mock.patch.object(avatars, "_fetch_page", side_effect=self.fake_api)
        self._api.start()

    def tearDown(self) -> None:
        self._api.stop()
        super().tearDown()

    def test_the_whole_catalogue_is_paged_and_bad_entries_dropped(self) -> None:
        result = self.engine.search_avatars("")
        self.assertEqual(result["total"], 3)
        first = result["avatars"][0]  # type: ignore[index]
        self.assertEqual(first["url"], f"{avatars.IMAGE_BASE}{APP_ID}/2.gif")

    def test_avatars_from_installed_games_come_first(self) -> None:
        titles = [a["title"] for a in self.engine.search_avatars("")["avatars"]]  # type: ignore[union-attr]
        self.assertEqual(titles[0], "Quest Hero")

    def test_search_matches_every_word_of_the_title(self) -> None:
        titles = [a["title"] for a in self.engine.search_avatars("kitty portal")["avatars"]]  # type: ignore[union-attr]
        self.assertEqual(titles, ["Kitty Portal Avatar"])

    def test_the_catalogue_is_cached_and_a_stale_cache_survives_an_outage(self) -> None:
        self.engine.search_avatars("")
        self.engine.search_avatars("kitty")
        self.assertEqual(self.calls, 2)  # two pages, fetched once
        cache = self.engine.data_dir / "cache" / "avatars.json"
        old = time.time() - avatars.CACHE_MAX_AGE_SECONDS - 10
        os.utime(cache, (old, old))
        with mock.patch.object(avatars, "_fetch_page", side_effect=OSError("offline")):
            self.assertEqual(self.engine.search_avatars("")["total"], 3)

    def test_a_profile_picture_must_be_a_steam_avatar(self) -> None:
        profile = str(self.engine.overview()["active_profile"])
        url = self.engine.search_avatars("hero")["avatars"][0]["url"]  # type: ignore[index]
        self.engine.set_profile_avatar(profile, url)
        self.assertEqual(self.engine.overview()["profiles"][0]["avatar"], url)  # type: ignore[index]
        for bad in ("https://evil.example/x.gif", avatars.IMAGE_BASE + "../../x.gif", "file:///etc/passwd"):
            with self.subTest(url=bad), self.assertRaises(InvalidProfileError):
                self.engine.set_profile_avatar(profile, bad)
        self.engine.set_profile_avatar(profile, "")
        self.assertEqual(self.engine.overview()["profiles"][0]["avatar"], "")  # type: ignore[index]

    def test_profiles_from_an_older_state_file_get_an_empty_avatar(self) -> None:
        state = self.engine.store.read()
        del state["profiles"][0]["avatar"]  # type: ignore[misc]
        self.engine.store.path.parent.mkdir(parents=True, exist_ok=True)
        self.engine.store.path.write_text(json.dumps(state), encoding="utf-8")
        self.assertEqual(self.engine.overview()["profiles"][0]["avatar"], "")  # type: ignore[index]
