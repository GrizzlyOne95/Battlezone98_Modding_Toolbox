import sys
import unittest
from unittest.mock import MagicMock, patch
import os
import tempfile
import shutil
import io
import zipfile
import json

# Mock out GUI and network libraries that might fail in a headless test
# environment. The stubs are only installed while the uploader modules are
# imported so they cannot leak into the other suites of the unified toolbox
# (a mocked ``ctypes`` breaks SciPy, for example).
# The map writer the uploader uses needs the real PIL and SciPy, so it is
# imported before the stubs go in; otherwise it would keep the stubs for good.
import bztoolbox.modules.world.new_map  # noqa: E402,F401
# qrcode probes find_spec('PIL') at import; a MagicMock PIL has no __spec__,
# so import it for real before the stubs go in.
try:
    import qrcode  # noqa: E402,F401
except ImportError:
    pass

_HEADLESS_STUBS = {name: MagicMock() for name in (
    'tkinter', 'tkinter.ttk', 'tkinter.filedialog', 'tkinter.messagebox',
    'PIL', 'requests', 'ctypes', 'keyring',
)}
with patch.dict(sys.modules, _HEADLESS_STUBS):
    for _name in [m for m in sys.modules if m.startswith('bztoolbox.modules.publishing')]:
        del sys.modules[_name]
    from bztoolbox.modules.publishing import uploader
    from bztoolbox.modules.publishing.app_file_manager import AppFileManager
    from bztoolbox.modules.publishing.content_fixes import ContentFixer
    from bztoolbox.modules.publishing.project_store import ProjectStore
    from bztoolbox.modules.publishing.upload_preflight import UploadPreflight
    from bztoolbox.modules.publishing.steamworks_tags import SteamworksTagUpdater
    # the same module object the class above uses, so patches reach its globals
    from bztoolbox.modules.publishing import steamworks_tags


def _run_inline(work, then, busy=""):
    """The uploader's off-UI scan, run in place so a test sees the whole publish flow."""
    then(work(), None)

class DummyVar:
    def __init__(self, value=""):
        self._value = value
    def get(self):
        return self._value
    def set(self, value):
        self._value = value

class TestWorkshopUploader(unittest.TestCase):
    def setUp(self):
        # Create a temporary directory for file operations
        self.test_dir = tempfile.mkdtemp()

        # Instantiate the uploader with a mocked root
        mock_root = MagicMock()
        self.uploader = uploader.WorkshopUploader(mock_root)

        # Redirect log to not pollute stdout during tests
        self.uploader.log = MagicMock()
        # Publish would go through a running Steam client on a machine that has
        # one; tests take the SteamCMD route unless they say otherwise.
        self.uploader._steamworks_publish_available = MagicMock(return_value=False)
        uploader.messagebox.showerror.reset_mock()
        uploader.messagebox.askyesno.return_value = True

    def tearDown(self):
        # Clean up the temporary directory
        shutil.rmtree(self.test_dir)

    def test_legacy_files(self):
        """Test scan_legacy_files and delete_legacy_files detect and remove .map files."""
        # Create dummy legacy files
        map_file1 = os.path.join(self.test_dir, "test1.map")
        map_file2 = os.path.join(self.test_dir, "test2.map")
        with open(map_file1, "w") as f: f.write("dummy map content")
        with open(map_file2, "w") as f: f.write("dummy map content")

        # Also create a non-legacy file
        good_file = os.path.join(self.test_dir, "test1.trn")
        with open(good_file, "w") as f: f.write("good file content")

        # Scan for legacy files
        legacy_files = self.uploader.scan_legacy_files(self.test_dir)
        self.assertEqual(len(legacy_files), 2)
        self.assertIn(map_file1, legacy_files)
        self.assertIn(map_file2, legacy_files)

        # Delete legacy files
        deleted_count = self.uploader.delete_legacy_files(legacy_files)
        self.assertEqual(deleted_count, 2)

        # Verify files are deleted
        self.assertFalse(os.path.exists(map_file1))
        self.assertFalse(os.path.exists(map_file2))
        self.assertTrue(os.path.exists(good_file))

    def test_trn_safety(self):
        """Test scan_trn_safety detects bad line endings and duplicate [Size] headers."""
        bad_le_file = os.path.join(self.test_dir, "bad_le.trn")
        with open(bad_le_file, "wb") as f:
            f.write(b"[Size]\nTileSize=8\n") # missing CR

        dup_size_file = os.path.join(self.test_dir, "dup_size.trn")
        with open(dup_size_file, "wb") as f: # Use wb to explicitly control line endings
            f.write(b"[Size]\r\nTileSize=8\r\n[Size]\r\nTileSize=16\r\n")

        good_trn_file = os.path.join(self.test_dir, "good.trn")
        with open(good_trn_file, "wb") as f:
            f.write(b"[Size]\r\nTileSize=8\r\n")

        le_issues, dup_issues = self.uploader.scan_trn_safety(self.test_dir)

        self.assertEqual(len(le_issues), 1)
        self.assertEqual(le_issues[0], bad_le_file)

        self.assertEqual(len(dup_issues), 1)
        self.assertEqual(dup_issues[0], dup_size_file)

    def test_fix_trn_files(self):
        """Test fix_trn_files corrects line endings."""
        bad_le_file = os.path.join(self.test_dir, "bad_le.trn")
        with open(bad_le_file, "wb") as f:
            f.write(b"[Size]\nTileSize=8\n")

        fixed_count = self.uploader.fix_trn_files([bad_le_file])
        self.assertEqual(fixed_count, 1)

        with open(bad_le_file, "rb") as f:
            content = f.read()
            self.assertEqual(content, b"[Size]\r\nTileSize=8\r\n")

    def test_fix_trn_duplicates(self):
        """Test fix_trn_duplicates removes duplicate headers."""
        dup_size_file = os.path.join(self.test_dir, "dup_size.trn")
        with open(dup_size_file, "w", encoding="utf-8") as f:
            f.write("[Size]\nTileSize=8\n[Size]\nTileSize=16\n[Other]\nTest=1\n")

        fixed_count = self.uploader.fix_trn_duplicates([dup_size_file])
        self.assertEqual(fixed_count, 1)

        with open(dup_size_file, "r", encoding="utf-8") as f:
            content = f.read()
            # Should keep the first [Size] and remove the second one
            # Including its content until the next header
            self.assertEqual(content, "[Size]\nTileSize=8\n[Other]\nTest=1\n")

    def test_validate_content_structure_missing_ini(self):
        """Test validate_content_structure identifies missing INI files."""
        errors, warnings = self.uploader.validate_content_structure(self.test_dir)
        self.assertTrue(any("Missing configuration (.ini) file" in err for err in errors))

    def test_validate_content_structure_desktop_ini(self):
        """Test validate_content_structure removes desktop.ini before checking."""
        desktop_ini_path = os.path.join(self.test_dir, "desktop.ini")
        with open(desktop_ini_path, "w") as f: f.write("dummy")

        # Still missing the real INI
        errors, warnings = self.uploader.validate_content_structure(self.test_dir)
        self.assertTrue(any("Missing configuration (.ini) file" in err for err in errors))
        self.assertFalse(os.path.exists(desktop_ini_path)) # Verify it was deleted

    def test_validate_content_structure_multiplayer(self):
        """Test validate_content_structure with valid multiplayer structure."""
        ini_content = "[DESCRIPTION]\nmissionName=\"test\"\n[WORKSHOP]\nmapType=\"multiplayer\"\n[MULTIPLAYER]\nminPlayers=2\nmaxPlayers=4\ngameType=S\n"
        with open(os.path.join(self.test_dir, "test.ini"), "w") as f: f.write(ini_content)

        # Create required files
        for ext in [".hg2", ".trn", ".mat", ".bzn", ".lgt", ".bmp", ".des", ".vxt"]:
            with open(os.path.join(self.test_dir, f"test{ext}"), "w") as f: f.write("")

        errors, warnings = self.uploader.validate_content_structure(self.test_dir)
        self.assertEqual(len(errors), 0)
        self.assertEqual(len(warnings), 0)

    def test_scan_asset_references(self):
        """Test scan_asset_references finds missing ODF/material assets."""
        # Create an ODF file with a missing geometry reference
        odf_file = os.path.join(self.test_dir, "test.odf")
        with open(odf_file, "w") as f:
            f.write('geometryName = "missing_model.xsi"\n')

        # Create a material file with a missing texture reference
        mat_file = os.path.join(self.test_dir, "test.material")
        with open(mat_file, "w") as f:
            f.write('texture missing_tex.tga\n')

        issues = self.uploader.scan_asset_references(self.test_dir)

        self.assertEqual(len(issues), 2)

        # Issues are tuples: (path, issue_type, detail, line)
        odf_issue = next(i for i in issues if i[0] == odf_file)
        self.assertEqual(odf_issue[1], "Missing Asset")
        self.assertTrue("missing_model.xsi" in odf_issue[2])

        mat_issue = next(i for i in issues if i[0] == mat_file)
        self.assertEqual(mat_issue[1], "Missing Asset")
        self.assertTrue("missing_tex.tga" in mat_issue[2])

    def test_build_upload_vdf_content_escapes_special_chars(self):
        content = self.uploader._build_upload_vdf_content(
            appid="301650",
            publishedfileid="123",
            contentfolder=r"C:\mods\test",
            previewfile=r"C:\mods\preview \"new\".jpg",
            visibility="0",
            title='A "Quoted" Title',
            description="Line1\nLine2",
            changenote="Backslash \\ test"
        )
        self.assertIn('\\"Quoted\\"', content)
        self.assertIn("Line1\\nLine2", content)
        self.assertIn("\\\\", content)

    def test_build_upload_vdf_content_omits_blank_optional_fields(self):
        # SteamCMD applies every key present: a blank description or preview
        # would wipe the item's current one on Steam.
        content = self.uploader._build_upload_vdf_content(
            appid="301650", publishedfileid="123", contentfolder=r"C:\mods\test",
            previewfile="", visibility="2", title="Title", description="  ", changenote="",
        )
        self.assertNotIn('"description"', content)
        self.assertNotIn('"previewfile"', content)
        self.assertNotIn('"changenote"', content)
        self.assertIn('"title" "Title"', content)
        self.assertIn('"visibility" "2"', content)

    def test_upload_preflight_preview_required_only_for_new_items(self):
        preflight = UploadPreflight()
        steamcmd_path = os.path.join(self.test_dir, "steamcmd.exe")
        with open(steamcmd_path, "w", encoding="utf-8") as f:
            f.write("exe")
        kwargs = dict(title="Test Mod", description="", steamcmd_path=steamcmd_path,
                      content_path=self.test_dir, preview_path="", username="user",
                      use_cached_creds=False, title_limit=128, description_limit=8000)

        self.assertEqual(preflight.validate_inputs(**kwargs)[1], "A new Workshop item needs a Preview Image.")
        self.assertIsNone(preflight.validate_inputs(is_update=True, **kwargs))
        kwargs["preview_path"] = os.path.join(self.test_dir, "missing.jpg")
        self.assertIn("Preview image not found", preflight.validate_inputs(is_update=True, **kwargs)[1])

    def test_stage_preview_names_file_by_content(self):
        self.uploader.base_dir = self.test_dir
        preview = os.path.join(self.test_dir, "preview.jpg")
        with open(preview, "wb") as f:
            f.write(b"first image")
        first = self.uploader._stage_preview_for_upload(preview)
        self.assertEqual(first, self.uploader._stage_preview_for_upload(preview))

        with open(preview, "wb") as f:
            f.write(b"second image")
        second = self.uploader._stage_preview_for_upload(preview)
        self.assertNotEqual(os.path.basename(first), os.path.basename(second))
        self.assertTrue(second.endswith(".jpg"))
        self.assertFalse(os.path.exists(first))   # older staged copies are pruned
        with open(second, "rb") as f:
            self.assertEqual(f.read(), b"second image")

    def test_library_sorts_by_each_column(self):
        self.uploader.library_items = [
            {"title": "beta", "publishedfileid": "300", "visibility_label": "Private", "updated_ts": 1, "updated_label": ""},
            {"title": "Alpha", "publishedfileid": "20", "visibility_label": "Public", "updated_ts": 9, "updated_label": ""},
            {"title": "gamma", "publishedfileid": "1000", "visibility_label": "Friends", "updated_ts": 5, "updated_label": ""},
        ]

        def order():
            return [i["publishedfileid"] for i in self.uploader._sorted_library_items()]

        self.assertEqual(order(), ["20", "1000", "300"])          # default: newest first
        self.uploader.sort_library("Title")
        self.assertEqual(order(), ["20", "300", "1000"])
        self.uploader.sort_library("Title")
        self.assertEqual(order(), ["1000", "300", "20"])
        self.uploader.sort_library("ID")
        self.assertEqual(order(), ["20", "300", "1000"])          # numeric, not text
        self.uploader.sort_library("Visibility")
        self.assertEqual(order(), ["1000", "300", "20"])

    def test_workshop_backend_tag_names(self):
        names = self.uploader.workshop_backend.tag_names(
            [{"tag": "Map"}, {"display_name": "Multiplayer"}, "Map", {"tag": " "}, "Mod"])
        self.assertEqual(names, ["Map", "Multiplayer", "Mod"])

    def test_overwrite_warnings_compare_with_steam(self):
        self.uploader.library_items = [
            {"title": "Old", "publishedfileid": "55", "visibility_label": "Private"}]
        self.uploader.title_var = DummyVar("New")
        self.uploader.visibility_var = DummyVar("0 (Public)")
        self.uploader.desc_text = MagicMock()
        self.uploader.desc_text.get.return_value = ""

        warnings = self.uploader._steam_overwrite_warnings("55")
        self.assertTrue(any("description" in w for w in warnings))
        self.assertTrue(any('"Old" -> "New"' in w for w in warnings))
        self.assertTrue(any("Private -> Public" in w for w in warnings))

    def test_workshop_backend_builds_manual_steamcmd_command(self):
        cmd = self.uploader.workshop_backend.build_steamcmd_command(
            exe="steamcmd.exe",
            user="tester",
            pwd="secret",
            vdf="upload.vdf",
            use_cached=False,
            guard_code="abc123",
        )
        self.assertEqual(cmd, [
            "steamcmd.exe", "+login", "tester", "secret", "abc123",
            "+workshop_build_item", "upload.vdf", "+quit"
        ])

    def test_workshop_backend_requires_username_without_cached_creds(self):
        with self.assertRaises(ValueError):
            self.uploader.workshop_backend.build_steamcmd_command(
                exe="steamcmd.exe",
                user="",
                pwd="secret",
                vdf="upload.vdf",
                use_cached=False,
                guard_code="",
            )

    def test_workshop_backend_queries_all_workshop_pages(self):
        def detail(index):
            return {
                "title": f"Item {index}",
                "publishedfileid": str(1000 + index),
                "visibility": 0 if index % 2 else 2,
                "time_updated": 1700000000 + index,
            }

        first = MagicMock()
        first.json.return_value = {
            "response": {
                "total": 38,
                "publishedfiledetails": [detail(i) for i in range(1, 11)],
            }
        }
        second = MagicMock()
        second.json.return_value = {
            "response": {
                "total": 38,
                "publishedfiledetails": [detail(i) for i in range(11, 39)],
            }
        }
        self.uploader.workshop_backend.steam_service.request_with_retry = MagicMock(
            side_effect=[first, second]
        )

        steam_id, items, meta = self.uploader.workshop_backend.query_workshop_items(
            api_key="key", identity_input="76561198000000001", appid="301650",
            resolve_steam_id=lambda identity, _key: identity,
        )

        self.assertEqual(steam_id, "76561198000000001")
        self.assertEqual(len(items), 38)
        self.assertEqual(items[0]["publishedfileid"], "1001")
        self.assertEqual(items[-1]["publishedfileid"], "1038")
        self.assertEqual(meta["pages"], 2)
        self.assertEqual(meta["total"], 38)
        calls = self.uploader.workshop_backend.steam_service.request_with_retry.call_args_list
        self.assertEqual(len(calls), 2)
        self.assertIn("IPublishedFileService/GetUserFiles", calls[0].args[1])
        self.assertEqual(calls[0].kwargs["params"]["page"], 1)
        self.assertEqual(calls[1].kwargs["params"]["page"], 2)
        self.assertEqual(calls[0].kwargs["params"]["steamid"], "76561198000000001")
        self.assertEqual(calls[0].kwargs["params"]["appid"], "301650")
        self.assertEqual(calls[0].kwargs["params"]["numperpage"], 100)


    def test_workshop_backend_fetches_details_from_published_file_service(self):
        response = MagicMock()
        response.json.return_value = {"response": {"publishedfiledetails": [
            {"publishedfileid": "123", "result": 1, "title": "Steam Title", "file_description": "From Steam"}]}}
        request = MagicMock(return_value=response)
        self.uploader.workshop_backend.steam_service.request_with_retry = request

        details = self.uploader.workshop_backend.fetch_workshop_item_details("key", "123")

        self.assertEqual(details["title"], "Steam Title")
        self.assertEqual(details["description"], "From Steam")
        self.assertEqual(request.call_count, 1)
        self.assertIn("IPublishedFileService/GetDetails", request.call_args.args[1])

    def test_workshop_backend_falls_back_to_remote_storage_endpoint(self):
        missing = MagicMock()
        missing.json.return_value = {"response": {"publishedfiledetails": [{"publishedfileid": "123", "result": 9}]}}
        legacy = MagicMock()
        legacy.json.return_value = {"response": {"publishedfiledetails": [
            {"publishedfileid": "123", "title": "Old", "description": "Legacy"}]}}
        request = MagicMock(side_effect=[missing, legacy])
        self.uploader.workshop_backend.steam_service.request_with_retry = request

        details = self.uploader.workshop_backend.fetch_workshop_item_details("key", "123")

        self.assertEqual(details["description"], "Legacy")
        self.assertIn("ISteamRemoteStorage/GetPublishedFileDetails", request.call_args.args[1])

    def _sync_setup(self, details, project=None):
        self.uploader.root.after = lambda _delay, fn: fn()
        self.uploader.item_id_var = DummyVar("123")
        self.uploader.title_var = DummyVar("Local Title")
        self.uploader.visibility_var = DummyVar("0 (Public)")
        self.uploader.tags_var = DummyVar("OldTag")
        self.uploader.preview_path = DummyVar("")
        self.uploader.temp_dir = self.test_dir
        self.uploader.current_project_data = dict(project or {})
        self.uploader._set_desc_text_value = MagicMock()
        self.uploader.save_current_project_state = MagicMock()
        backend = MagicMock()
        backend.fetch_workshop_item_details.return_value = details
        backend.download_preview_bytes.return_value = b"\x89PNG fake"
        backend.tag_names = uploader.WorkshopBackend.tag_names
        self.uploader._get_workshop_backend = MagicMock(return_value=backend)
        return backend

    def test_sync_from_steam_replaces_editor_fields(self):
        self._sync_setup({"title": "Edited On Steam", "description": "New text", "visibility": 3,
                          "tags": [], "time_updated": 200, "preview_url": "https://img/1"})

        self.uploader._sync_from_steam_worker("123", "key")

        self.assertEqual(self.uploader.title_var.get(), "Edited On Steam")
        self.uploader._set_desc_text_value.assert_called_once_with("New text")
        self.assertEqual(self.uploader.visibility_var.get(), "3 (Unlisted)")
        self.assertEqual(self.uploader.tags_var.get(), "")   # tags removed on Steam are removed here
        self.assertEqual(self.uploader.preview_path.get(), "")   # Steam's preview is shown, not re-uploaded
        self.assertEqual(self.uploader.library_preview_cache["123"], b"\x89PNG fake")
        self.assertEqual(self.uploader.current_project_data["steam_time_updated"], "200")
        self.uploader.save_current_project_state.assert_called_once_with(quiet=True)

    def test_reopening_a_profile_keeps_local_edits_when_steam_is_unchanged(self):
        self._sync_setup({"title": "Steam", "time_updated": 200}, project={"steam_time_updated": "200"})

        self.uploader._sync_from_steam_worker("123", "key", only_if_newer=True, project={"steam_time_updated": "200"})

        self.assertEqual(self.uploader.title_var.get(), "Local Title")

    def test_sync_result_is_dropped_after_switching_items(self):
        self._sync_setup({"title": "Steam", "time_updated": 200})
        self.uploader.root.after = MagicMock()

        self.uploader._sync_from_steam_worker("123", "key")
        self.uploader.item_id_var.set("456")
        self.uploader.root.after.call_args.args[1]()

        self.assertEqual(self.uploader.title_var.get(), "Local Title")

    def test_workshop_backend_builds_login_test_command(self):
        cmd = self.uploader.workshop_backend.build_steamcmd_login_test_command(
            exe="steamcmd.exe",
            user="tester",
            pwd="secret",
            use_cached=False,
            guard_code="abc123",
        )

        self.assertEqual(cmd, ["steamcmd.exe", "+login", "tester", "secret", "abc123", "+quit"])

    def test_workshop_backend_classifies_steam_guard_code_prompt(self):
        state = self.uploader.workshop_backend.classify_steamcmd_login_output(
            "Steam Guard code is required for this account."
        )
        self.assertEqual(state, "guard_required")

    def test_workshop_backend_classifies_mobile_approval(self):
        state = self.uploader.workshop_backend.classify_steamcmd_login_output(
            "Use the Steam Mobile App to confirm your sign in."
        )
        self.assertEqual(state, "mobile_approval")

    def test_workshop_backend_mobile_approval_timeout_is_timeout(self):
        state = self.uploader.workshop_backend.classify_steamcmd_login_output(
            "Use the Steam Mobile App to confirm your sign in.",
            timed_out=True,
        )
        self.assertEqual(state, "timeout")

    def test_workshop_backend_classifies_bad_credentials(self):
        state = self.uploader.workshop_backend.classify_steamcmd_login_output(
            "FAILED (Invalid Password)"
        )
        self.assertEqual(state, "bad_credentials")

    def test_workshop_backend_classifies_successful_login(self):
        state = self.uploader.workshop_backend.classify_steamcmd_login_output(
            "Logging in user 'tester' to Steam Public...Logged in OK"
        )
        self.assertEqual(state, "verified")

    def test_workshop_backend_prefers_native_steamworks_tag_update(self):
        updater = MagicMock()
        updater.try_update_tags.return_value = {"method": "steamworks", "publishedfileid": "123"}

        result = self.uploader.workshop_backend.update_workshop_tags(
            api_key="",
            item_id="123",
            appid="301650",
            tags=["Map", "Vehicle"],
            change_note="note",
            steamworks_updater=updater,
            base_dir=self.test_dir,
            create_appid_file=True,
        )

        self.assertEqual(result["method"], "steamworks")
        updater.try_update_tags.assert_called_once()
        self.assertTrue(updater.try_update_tags.call_args.kwargs["create_appid_file"])

    def test_workshop_backend_falls_back_to_web_api_after_native_failure(self):
        updater = MagicMock()
        updater.try_update_tags.side_effect = RuntimeError("native failed")
        self.uploader.workshop_backend.steam_service.request_with_retry = MagicMock()

        result = self.uploader.workshop_backend.update_workshop_tags(
            api_key="test-key",
            item_id="123",
            appid="301650",
            tags=["Map"],
            change_note="note",
            steamworks_updater=updater,
            base_dir=self.test_dir,
            create_appid_file=False,
        )

        self.assertEqual(result["method"], "web_api")
        self.assertIn("native failed", result["native_error"])
        self.uploader.workshop_backend.steam_service.request_with_retry.assert_called_once()

    def test_content_fixer_builds_upload_plan_prompt(self):
        fixer = ContentFixer()
        prompt = fixer.build_upload_plan_prompt(
            item_id="123",
            game_name="BZ98R",
            appid="301650",
            visibility="0 (Public)",
            title="Test Mod",
            content=r"C:\mods\content",
            preview=r"C:\mods\preview.jpg",
            auth_mode="Cached credentials",
            manage_owner="76561198000000001",
            change_note="Initial Release",
        )
        self.assertIn("Upload Plan", prompt)
        self.assertIn("UPDATE (123)", prompt)
        self.assertIn("Cached credentials", prompt)
        self.assertIn("Proceed with upload?", prompt)

    def test_save_config_writes_to_config_path_not_cwd(self):
        self.uploader.config_path = os.path.join(self.test_dir, "uploader_config.json")
        other_cwd = os.path.join(self.test_dir, "othercwd")
        os.makedirs(other_cwd, exist_ok=True)
        original_cwd = os.getcwd()
        try:
            os.chdir(other_cwd)
            self.uploader.steamcmd_path.set("C:\\steamcmd\\steamcmd.exe")
            self.uploader.game_var.set("BZ98R")
            self.uploader.username_var.set("tester")
            self.uploader.manage_identity_var.set("76561198000000001")
            self.uploader.use_cached_creds_var.set(True)
            self.uploader.save_config()
        finally:
            os.chdir(original_cwd)

        self.assertTrue(os.path.exists(self.uploader.config_path))
        self.assertFalse(os.path.exists(os.path.join(other_cwd, "uploader_config.json")))

    def test_load_config_uses_legacy_cwd_fallback(self):
        missing_config_path = os.path.join(self.test_dir, "missing", "uploader_config.json")
        legacy_cwd = os.path.join(self.test_dir, "legacycwd")
        os.makedirs(legacy_cwd, exist_ok=True)
        legacy_config = os.path.join(legacy_cwd, "uploader_config.json")
        with open(legacy_config, "w", encoding="utf-8") as f:
            f.write('{"steamcmd_path": "C:\\\\legacy\\\\steamcmd.exe"}')

        self.uploader.config_path = missing_config_path
        original_cwd = os.getcwd()
        try:
            os.chdir(legacy_cwd)
            config = self.uploader.load_config()
        finally:
            os.chdir(original_cwd)

        self.assertEqual(config["steamcmd_path"], "C:\\legacy\\steamcmd.exe")

    def test_app_file_manager_profile_round_trip(self):
        manager = AppFileManager()
        profile_path = os.path.join(self.test_dir, "profiles", "sample.json")
        payload = {
            "mod_path": "C:\\mods\\sample",
            "title": "Sample",
            "item_id": "123",
        }

        manager.save_profile(profile_path, payload)
        loaded = manager.load_profile(profile_path)

        self.assertEqual(loaded, payload)

    def test_activate_content_folder_creates_local_upload_profile(self):
        profiles_dir = os.path.join(self.test_dir, "profiles")
        self.uploader.project_store = ProjectStore(profiles_dir, AppFileManager())
        content_dir = os.path.join(self.test_dir, "CampaignReimagined")
        os.makedirs(content_dir, exist_ok=True)

        self.uploader.mod_path = DummyVar("")
        self.uploader.preview_path = DummyVar("old-preview.jpg")
        self.uploader.title_var = DummyVar("Old Title")
        self.uploader.visibility_var = DummyVar("2 (Private)")
        self.uploader.item_id_var = DummyVar("999")
        self.uploader.note_var = DummyVar("old note")
        self.uploader.tags_var = DummyVar("OldTag")
        self.uploader.manage_identity_var = DummyVar("76561198000000001")
        self.uploader.project_name_var = DummyVar("")
        self.uploader.project_hint_var = DummyVar("")
        self.uploader.desc_text = MagicMock()
        self.uploader.desc_text.get.return_value = ""
        self.uploader.refresh_current_project_readiness = MagicMock()
        self.uploader.refresh_recent_projects = MagicMock()
        self.uploader.current_project_profile_path = ""
        self.uploader.current_project_data = {}

        result = self.uploader._activate_content_folder(content_dir, quiet=True)

        self.assertEqual(result, "created")
        self.assertEqual(self.uploader.mod_path.get(), os.path.abspath(content_dir))
        self.assertEqual(self.uploader.title_var.get(), "CampaignReimagined")
        self.assertEqual(self.uploader.item_id_var.get(), "0")
        self.assertEqual(self.uploader.preview_path.get(), "")
        saved = self.uploader.project_store.find_by_mod_path(content_dir)
        self.assertIsNotNone(saved)
        self.assertEqual(saved["item_id"], "0")
        self.assertEqual(saved["title"], "CampaignReimagined")

    def test_activate_content_folder_opens_existing_upload_profile(self):
        profiles_dir = os.path.join(self.test_dir, "profiles")
        self.uploader.project_store = ProjectStore(profiles_dir, AppFileManager())
        content_dir = os.path.join(self.test_dir, "ExistingMod")
        os.makedirs(content_dir, exist_ok=True)
        self.uploader.project_store.save_project({
            "project_name": "ExistingMod",
            "mod_path": content_dir,
            "preview_path": "preview.jpg",
            "title": "Existing Workshop Title",
            "description": "Existing description",
            "visibility": "1 (Friends)",
            "item_id": "123456",
            "change_note": "Update",
            "tags": "Map",
        })

        self.uploader.mod_path = DummyVar("")
        self.uploader.preview_path = DummyVar("")
        self.uploader.title_var = DummyVar("")
        self.uploader.visibility_var = DummyVar("0 (Public)")
        self.uploader.item_id_var = DummyVar("0")
        self.uploader.note_var = DummyVar("")
        self.uploader.tags_var = DummyVar("")
        self.uploader.manage_identity_var = DummyVar("")
        self.uploader.project_name_var = DummyVar("")
        self.uploader.project_hint_var = DummyVar("")
        self.uploader.publish_target_var = DummyVar("")
        self.uploader.last_upload_var = DummyVar("")
        self.uploader.changed_since_upload_var = DummyVar("")
        self.uploader.desc_text = MagicMock()
        self.uploader.refresh_current_project_readiness = MagicMock()
        self.uploader.refresh_recent_projects = MagicMock()
        self.uploader.current_project_profile_path = ""
        self.uploader.current_project_data = {}

        result = self.uploader._activate_content_folder(content_dir, quiet=True)

        self.assertEqual(result, "opened")
        self.assertEqual(self.uploader.title_var.get(), "Existing Workshop Title")
        self.assertEqual(self.uploader.item_id_var.get(), "123456")
        self.assertEqual(self.uploader.visibility_var.get(), "1 (Friends)")

    def test_use_workshop_item_requires_content_folder_first(self):
        self.uploader.mod_path = DummyVar("")
        self.uploader.item_id_var = DummyVar("0")
        self.uploader.tree = MagicMock()
        self.uploader.tree.selection.return_value = ["item1"]
        self.uploader.tree.item.return_value = {"values": ["My Item", "123"]}

        ok = self.uploader.use_selected_item_id_for_upload(quiet=False)

        self.assertFalse(ok)
        self.assertEqual(self.uploader.item_id_var.get(), "0")
        uploader.messagebox.showinfo.assert_called()

    def test_item_indicator_infers_new_or_existing_from_workshop_id(self):
        self.uploader.item_id_var = DummyVar("0")
        self.uploader.publish_target_var = DummyVar("")
        self.uploader.upload_mode_label = MagicMock()

        self.uploader._update_upload_mode_indicator()
        self.assertEqual(self.uploader.publish_target_var.get(), "PUBLISH CREATES: A NEW ITEM")
        self.assertEqual(self.uploader.upload_mode_label.config.call_args.kwargs["text"], "NEW WORKSHOP ITEM")

        self.uploader.item_id_var.set("987654")
        self.uploader._update_upload_mode_indicator()
        self.assertEqual(self.uploader.publish_target_var.get(), "PUBLISH REPLACES: WORKSHOP ITEM #987654")
        self.assertEqual(self.uploader.upload_mode_label.config.call_args.kwargs["text"], "WORKSHOP ITEM #987654")

    def test_project_store_round_trip_by_mod_path(self):
        manager = AppFileManager()
        store = ProjectStore(os.path.join(self.test_dir, "profiles"), manager)
        mod_path = os.path.join(self.test_dir, "mods", "sample_mod")
        os.makedirs(mod_path, exist_ok=True)

        saved_path = store.save_project({
            "project_name": "sample_mod",
            "mod_path": mod_path,
            "title": "Sample Mod",
            "item_id": "123",
        })
        loaded = store.find_by_mod_path(mod_path)

        self.assertTrue(os.path.exists(saved_path))
        self.assertEqual(loaded["title"], "Sample Mod")
        self.assertEqual(loaded["item_id"], "123")

    def _profile_delete_setup(self, active=True, missing_folder=False):
        u = self.uploader
        u.project_store = ProjectStore(os.path.join(self.test_dir, "profiles"), AppFileManager())
        folder = os.path.join(self.test_dir, "mod")
        if not missing_folder:
            os.makedirs(folder)
            with open(os.path.join(folder, "mymod.ini"), "w", encoding="utf-8") as f:
                f.write("content")
        path = u.project_store.save_project({"project_name": "mod", "mod_path": folder, "item_id": "123"})
        u.project_tree = MagicMock()
        u.project_tree.selection.return_value = ["profile"]
        u.project_tree.item.return_value = {"tags": [path]}
        u.current_project_profile_path = path if active else "another-profile.json"
        u.current_project_data = {"mod_path": folder, "item_id": "123"}
        for name, value in (("mod_path", folder), ("preview_path", "preview.jpg"),
                            ("title_var", "Mod"), ("visibility_var", "0 (Public)"),
                            ("item_id_var", "123"), ("note_var", "Update"), ("tags_var", "Map"),
                            ("project_name_var", "MOD"), ("project_hint_var", folder)):
            setattr(u, name, DummyVar(value))
        u.desc_text = MagicMock()
        u.desc_text.get.return_value = "description"
        u.refresh_current_project_readiness = MagicMock()
        u.refresh_recent_projects = MagicMock()
        u.on_profile_deleted = MagicMock()
        u.project_autosave_token = "pending-autosave"
        return path, folder

    def test_delete_open_profile_cancels_autosave_and_keeps_content(self):
        path, folder = self._profile_delete_setup()
        u = self.uploader
        self.assertTrue(u.delete_selected_project())
        self.assertFalse(os.path.exists(path))
        self.assertTrue(os.path.isfile(os.path.join(folder, "mymod.ini")))
        self.assertEqual(u.current_project_profile_path, "")
        self.assertEqual(u.current_project_data, {})
        self.assertEqual(u.mod_path.get(), "")
        self.assertEqual(u.item_id_var.get(), "0")
        self.assertEqual(u.title_var.get(), "")
        self.assertEqual(u.preview_path.get(), "")
        u.root.after_cancel.assert_called_with("pending-autosave")
        self.assertIsNone(u.project_autosave_token)
        u.on_profile_deleted.assert_called_once_with(path)
        u.refresh_recent_projects.assert_called_once()
        # Even an already queued autosave callback cannot recreate it.
        u._autosave_project_state()
        self.assertFalse(os.path.exists(path))
        self.assertIsNone(u.project_store.find_by_mod_path(folder))
        self.assertIn(folder, uploader.messagebox.askyesno.call_args.args[1])

    def test_delete_stale_profile_preserves_other_open_profile(self):
        path, folder = self._profile_delete_setup(active=False, missing_folder=True)
        self.assertTrue(self.uploader.delete_selected_project())
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.uploader.current_project_profile_path, "another-profile.json")
        self.assertEqual(self.uploader.mod_path.get(), folder)
        self.assertEqual(self.uploader.item_id_var.get(), "123")
        self.assertEqual(self.uploader.project_autosave_token, "pending-autosave")
        self.uploader.on_profile_deleted.assert_called_once_with(path)

    def test_cancel_profile_deletion_keeps_profile_and_editor(self):
        path, folder = self._profile_delete_setup()
        uploader.messagebox.askyesno.return_value = False
        self.assertFalse(self.uploader.delete_selected_project())
        self.assertTrue(os.path.exists(path))
        self.assertEqual(self.uploader.mod_path.get(), folder)
        self.assertEqual(self.uploader.project_autosave_token, "pending-autosave")
        self.uploader.on_profile_deleted.assert_not_called()

    def test_failed_profile_deletion_keeps_profile_and_editor(self):
        path, folder = self._profile_delete_setup()
        with patch.object(self.uploader.project_store, "delete_project", side_effect=PermissionError("locked")):
            self.assertFalse(self.uploader.delete_selected_project())
        self.assertTrue(os.path.exists(path))
        self.assertEqual(self.uploader.mod_path.get(), folder)
        self.uploader.on_profile_deleted.assert_not_called()
        uploader.messagebox.showerror.assert_called_once()

    def test_profile_deletion_requires_selection_and_idle_workshop(self):
        path, _ = self._profile_delete_setup()
        self.uploader.project_tree.selection.return_value = []
        self.assertFalse(self.uploader.delete_selected_project())
        self.uploader.project_tree.selection.return_value = ["profile"]
        self.uploader._active_operations.add("Upload")
        self.assertFalse(self.uploader.delete_selected_project())
        self.assertTrue(os.path.exists(path))
        self.uploader.on_profile_deleted.assert_not_called()

    def test_project_store_delete_rejects_files_outside_profiles(self):
        store = ProjectStore(os.path.join(self.test_dir, "profiles"), AppFileManager())
        outside = os.path.join(self.test_dir, "export.json")
        AppFileManager().save_profile(outside, {"title": "Export"})
        with self.assertRaises(ValueError):
            store.delete_project(outside)
        self.assertTrue(os.path.exists(outside))

    def test_changed_file_count_uses_last_publish_snapshot(self):
        tracked = os.path.join(self.test_dir, "tracked.txt")
        added = os.path.join(self.test_dir, "added.txt")
        with open(tracked, "w", encoding="utf-8") as f:
            f.write("one")

        first_inventory = self.uploader._build_mod_inventory(self.test_dir)
        snapshot = self.uploader._build_inventory_snapshot(first_inventory)

        with open(tracked, "w", encoding="utf-8") as f:
            f.write("two changed")
        with open(added, "w", encoding="utf-8") as f:
            f.write("new")

        second_inventory = self.uploader._build_mod_inventory(self.test_dir)
        changed = self.uploader._count_changed_files(second_inventory, snapshot)

        self.assertEqual(changed, 2)

    def test_build_inventory_diff_reports_added_modified_removed(self):
        baseline = {
            "keep.txt": {"size": 10, "mtime_ns": 1},
            "edit.txt": {"size": 5, "mtime_ns": 1},
            "gone.txt": {"size": 3, "mtime_ns": 1},
        }
        inventory = [
            {"rel_path": "keep.txt", "size": 10, "mtime_ns": 1},
            {"rel_path": "edit.txt", "size": 6, "mtime_ns": 2},
            {"rel_path": "new.txt", "size": 4, "mtime_ns": 1},
        ]

        diff = self.uploader._build_inventory_diff(inventory, baseline)

        self.assertEqual(diff["added"], ["new.txt"])
        self.assertEqual(diff["modified"], ["edit.txt"])
        self.assertEqual(diff["removed"], ["gone.txt"])

    def test_access_advanced_panel_collapses_and_expands(self):
        self.uploader.access_advanced_frame = MagicMock()
        self.uploader.access_toggle_btn = MagicMock()

        self.uploader._set_access_advanced(False)
        self.assertFalse(self.uploader.access_advanced_expanded)
        self.uploader.access_advanced_frame.grid_remove.assert_called()
        self.assertEqual(
            self.uploader.access_toggle_btn.config.call_args.kwargs["text"],
            "SETUP / ADVANCED",
        )

        self.uploader.access_advanced_frame.reset_mock()
        self.uploader.access_toggle_btn.reset_mock()
        self.uploader._set_access_advanced(True)
        self.assertTrue(self.uploader.access_advanced_expanded)
        self.uploader.access_advanced_frame.grid.assert_called()
        self.assertEqual(
            self.uploader.access_toggle_btn.config.call_args.kwargs["text"],
            "HIDE ADVANCED",
        )

    def test_steamcmd_unavailable_surfaces_advanced_setup(self):
        self.uploader.access_advanced_frame = MagicMock()
        self.uploader.access_toggle_btn = MagicMock()
        self.uploader.steam_login_status_var = DummyVar("")
        self.uploader.auth_detail_var = DummyVar("")

        self.uploader._set_auth_state("steamcmd_unavailable")

        self.assertTrue(self.uploader.access_advanced_expanded)
        self.uploader.access_advanced_frame.grid.assert_called()

    def test_readiness_auto_collapses_when_ready_and_expands_for_attention(self):
        self.uploader.mod_path = DummyVar(self.test_dir)
        self.uploader.readiness_tree = MagicMock()
        self.uploader.readiness_details_frame = MagicMock()
        self.uploader.readiness_toggle_btn = MagicMock()
        self.uploader.readiness_summary_var = DummyVar("")
        self.uploader.readiness_detail_var = DummyVar("")
        self.uploader.publish_target_var = DummyVar("")
        self.uploader.last_upload_var = DummyVar("")
        self.uploader.changed_since_upload_var = DummyVar("")
        self.uploader.item_id_var = DummyVar("0")
        self.uploader.current_project_data = {}
        self.uploader._build_mod_inventory = MagicMock(return_value=[
            {"rel_path": "mymod.ini", "size": 1, "mtime_ns": 1}])
        self.uploader._fingerprint_inventory = MagicMock(return_value="sig")
        self.uploader._update_project_status = MagicMock()

        clean = {
            "issues": [],
            "validation_errors": [],
            "validation_warnings": [],
            "trn_line_endings": [],
            "trn_duplicate_headers": [],
            "legacy_files": [],
        }
        warning = dict(clean)
        warning["validation_warnings"] = ["Preview image is large."]

        self.uploader._collect_mod_findings = MagicMock(return_value=clean)
        self.uploader.refresh_current_project_readiness()
        self.assertFalse(self.uploader.readiness_expanded)
        self.uploader.readiness_details_frame.pack_forget.assert_called()

        self.uploader.readiness_details_frame.reset_mock()
        self.uploader._collect_mod_findings = MagicMock(return_value=warning)
        self.uploader.refresh_current_project_readiness()
        self.assertTrue(self.uploader.readiness_expanded)
        self.uploader.readiness_details_frame.pack.assert_called()

    def test_activity_summary_updates_without_opening_raw_log(self):
        self.uploader.activity_summary_var = DummyVar("Ready.")
        self.uploader.activity_log_expanded = False
        self.uploader.log_box = MagicMock()

        self.uploader._log_impl("Workshop library ready:\n38 items loaded.")

        self.assertEqual(
            self.uploader.activity_summary_var.get(),
            "Workshop library ready: 38 items loaded.",
        )
        self.assertFalse(self.uploader.activity_log_expanded)
        self.uploader.log_box.insert.assert_called_once()

    def test_build_readiness_rows_marks_fixable_actions(self):
        bad_trn = os.path.join(self.test_dir, "bad.trn")
        legacy_map = os.path.join(self.test_dir, "old.map")
        with open(bad_trn, "w", encoding="utf-8") as f:
            f.write("[Size]\n")
        with open(legacy_map, "w", encoding="utf-8") as f:
            f.write("legacy")

        from battlezone.validation.mod_scanner import LintFinding

        self.uploader.mod_path.set(self.test_dir)
        rows = self.uploader._build_readiness_rows({
            "issues": [(bad_trn, "Missing Fields", "[CraftClass] missing: weaponName", 2),
                       LintFinding(bad_trn, "Wrong Key", "[GameObjectClass] faction", 3,
                                   ("rename-key", "faction", "nation", "Rename faction to nation."))],
            "validation_errors": [],
            "validation_warnings": [],
            "trn_line_endings": [bad_trn],
            "trn_duplicate_headers": [],
            "legacy_files": [legacy_map],
        })

        actions = {(row["type"], row["action"]) for row in rows}
        self.assertIn(("Missing Fields", ""), actions)       # never auto-filled: no safe value exists
        self.assertIn(("Wrong Key", "quick_fix"), actions)   # one-to-one rename
        self.assertIn(("TRN Line Endings", "fix_trn_endings"), actions)
        self.assertIn(("Legacy File", "delete_legacy"), actions)

    def test_readiness_includes_validation_engine_findings(self):
        with open(os.path.join(self.test_dir, "mission.bzn"), "w", encoding="utf-8") as f:
            f.write("PrjID [1] =\nghosttank\nPrjID [1] =\navtank\n")
        self.uploader.mod_path.set(self.test_dir)

        findings = self.uploader._collect_mod_findings(self.test_dir)
        engine = findings["engine_issues"]
        self.assertTrue(any("ghosttank.odf" in issue.message for issue in engine))

        rows = self.uploader._build_readiness_rows(findings)
        mission_rows = [row for row in rows if row["type"] == "Mission"]
        self.assertEqual(mission_rows[0]["severity"], "Blocking")
        self.assertTrue(mission_rows[0]["full_path"].endswith("mission.bzn"))

        self.uploader.username_var.set("tester")
        self.uploader.title_var.set("Sample")
        plan = self.uploader._build_publish_plan(self.test_dir, self.test_dir, True, findings, [])
        self.assertTrue(any("ghosttank.odf" in blocker for blocker in plan["blockers"]))

    def test_build_publish_plan_includes_changed_file_preview(self):
        self.uploader.username_var.set("tester")
        self.uploader.title_var.set("Sample")
        self.uploader.note_var.set("note")
        self.uploader.visibility_var.set("0 (Public)")
        self.uploader.item_id_var.set("123")
        self.uploader.current_project_data = {
            "last_upload_inventory": {
                "same.txt": {"size": 1, "mtime_ns": 1},
                "edited.txt": {"size": 1, "mtime_ns": 1},
            }
        }
        inventory = [
            {"rel_path": "same.txt", "size": 1, "mtime_ns": 1},
            {"rel_path": "edited.txt", "size": 2, "mtime_ns": 2},
            {"rel_path": "new.txt", "size": 1, "mtime_ns": 1},
        ]
        findings = {
            "issues": [],
            "validation_errors": [],
            "validation_warnings": [],
            "trn_line_endings": [],
            "trn_duplicate_headers": [],
            "legacy_files": [],
        }

        plan = self.uploader._build_publish_plan("C:\\mods\\content", "C:\\mods\\preview.jpg", False, findings, inventory)

        self.assertEqual(plan["changed_files"], 2)
        self.assertTrue(any("Modified: edited.txt" == line for line in plan["changed_preview"]))
        self.assertTrue(any("Added: new.txt" == line for line in plan["changed_preview"]))

    def test_app_file_manager_downloads_and_extracts_steamcmd(self):
        manager = AppFileManager()
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("steamcmd.exe", "stub")

        response = MagicMock()
        response.content = buffer.getvalue()

        request_with_retry = MagicMock(return_value=response)
        exe_path = manager.download_steamcmd(self.test_dir, request_with_retry, platform="win32")

        self.assertTrue(os.path.exists(exe_path))
        request_with_retry.assert_called_once()

    def test_app_file_manager_downloads_steamcmd_tarball_on_macos_and_linux(self):
        import tarfile

        for platform in ("linux", "darwin"):
            buffer = io.BytesIO()
            with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
                data = b"#!/bin/sh\n"
                info = tarfile.TarInfo("steamcmd.sh")
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
            response = MagicMock()
            response.content = buffer.getvalue()
            request_with_retry = MagicMock(return_value=response)
            target = os.path.join(self.test_dir, platform)
            exe_path = AppFileManager().download_steamcmd(target, request_with_retry, platform=platform)
            self.assertTrue(exe_path.endswith("steamcmd.sh"))
            self.assertIn(platform if platform == "linux" else "osx", request_with_retry.call_args[0][1])
            if os.name != "nt":
                self.assertTrue(os.access(exe_path, os.X_OK))

    def test_upload_preflight_validate_inputs_rejects_missing_username_without_cached_creds(self):
        preflight = UploadPreflight()
        steamcmd_path = os.path.join(self.test_dir, "steamcmd.exe")
        with open(steamcmd_path, "w", encoding="utf-8") as f:
            f.write("exe")

        result = preflight.validate_inputs(
            title="Test Mod",
            description="desc",
            steamcmd_path=steamcmd_path,
            content_path="C:\\mods\\content",
            preview_path="C:\\mods\\preview.jpg",
            username="",
            use_cached_creds=False,
            title_limit=128,
            description_limit=8000,
        )

        self.assertEqual(result, ("Error", "Steam Username is required unless 'USE CACHED CREDENTIALS' is enabled."))

    def test_upload_preflight_builds_relative_safety_rows(self):
        preflight = UploadPreflight()
        mod_dir = os.path.join(self.test_dir, "mod")
        os.makedirs(mod_dir, exist_ok=True)
        odf_path = os.path.join(mod_dir, "test.odf")
        with open(odf_path, "w", encoding="utf-8") as f:
            f.write("[CraftClass]\n")

        rows = preflight.build_safety_rows(
            [(odf_path, "Missing Fields", "Missing: weaponName", 2)],
            mod_dir,
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["display_path"], "test.odf")
        self.assertEqual(rows[0]["full_path"], odf_path)

    def test_upload_preflight_writes_upload_vdf(self):
        preflight = UploadPreflight()

        def build_upload_vdf_content(**kwargs):
            return f"vdf:{kwargs['appid']}:{kwargs['publishedfileid']}"

        vdf_path = preflight.write_upload_vdf(
            base_dir=self.test_dir,
            appid="301650",
            publishedfileid="123",
            contentfolder=r"C:\mods\content",
            previewfile=r"C:\mods\preview.jpg",
            visibility="0",
            title="Test Mod",
            description="desc",
            changenote="note",
            build_upload_vdf_content=build_upload_vdf_content,
        )

        self.assertTrue(os.path.exists(vdf_path))
        with open(vdf_path, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "vdf:301650:123")

    def test_update_item_id_from_vdf_returns_parsed_id(self):
        vdf_path = os.path.join(self.test_dir, "upload.vdf")
        with open(vdf_path, "w", encoding="utf-8") as f:
            f.write('"workshopitem"\n{\n    "publishedfileid"    "7654321"\n}\n')

        self.uploader.root.after = lambda delay, fn: fn()
        parsed = self.uploader.update_item_id_from_vdf(vdf_path)

        self.assertEqual(parsed, "7654321")

    def test_steamworks_tag_updater_creates_and_removes_temp_appid_file(self):
        updater = SteamworksTagUpdater()
        appid_path = os.path.join(self.test_dir, "steam_appid.txt")

        created = updater._ensure_appid_file(self.test_dir, "301650")
        self.assertEqual(created, appid_path)
        self.assertTrue(os.path.exists(appid_path))
        with open(appid_path, "r", encoding="ascii") as f:
            self.assertEqual(f.read(), "301650\n")

        created_again = updater._ensure_appid_file(self.test_dir, "301650")
        self.assertIsNone(created_again)

    def test_steamworks_finds_the_dll_matching_the_process_bitness(self):
        updater = SteamworksTagUpdater()
        game_dir = os.path.join(self.test_dir, "game")
        os.makedirs(game_dir)
        open(os.path.join(game_dir, "steam_api.dll"), "wb").close()
        with patch.object(steamworks_tags, "IS_64BIT", True), \
                patch.object(steamworks_tags, "STEAM_API_DLL", "steam_api64.dll"), \
                patch.object(updater, "_candidate_dirs", return_value=[game_dir]):
            # A 64-bit process cannot load the game's 32-bit DLL in-process; the helper drives it.
            self.assertIsNone(updater.find_steam_api_path())
            self.assertEqual(updater.find_32bit_steam_api_path(), os.path.join(game_dir, "steam_api.dll"))
            open(os.path.join(game_dir, "steam_api64.dll"), "wb").close()
            self.assertEqual(updater.find_steam_api_path(), os.path.join(game_dir, "steam_api64.dll"))

    def test_interface_version_is_read_from_the_dll_or_the_game_beside_it(self):
        game_dir = os.path.join(self.test_dir, "game")
        os.makedirs(game_dir)
        dll = os.path.join(game_dir, "steam_api.dll")
        with open(dll, "wb") as f:
            f.write(b"\0SteamClient017\0SteamUtils008\0")
        with open(os.path.join(game_dir, "battlezone98redux.exe"), "wb") as f:
            f.write(b"MZ\0STEAMUGC_INTERFACE_VERSION009\0")

        self.assertEqual(steamworks_tags.embedded_interface_version(dll, "SteamUtils"), "SteamUtils008")
        # Old SDKs compile the ISteamUGC version into the game, not the DLL.
        self.assertEqual(steamworks_tags.embedded_interface_version(dll, "STEAMUGC_INTERFACE_VERSION"),
                         "STEAMUGC_INTERFACE_VERSION009")
        self.assertIsNone(steamworks_tags.embedded_interface_version(dll, "SteamApps"))

    def test_64bit_toolbox_drives_the_games_32bit_dll_through_the_helper(self):
        updater = SteamworksTagUpdater()
        with patch.object(steamworks_tags.os, "name", "nt"), \
                patch.object(steamworks_tags, "steam_client_running", return_value=True), \
                patch.object(updater, "find_steam_api_path", return_value=None), \
                patch.object(updater, "helper_available", return_value="C:/game/steam_api.dll"), \
                patch.object(updater, "_update_tags_via_helper", return_value={"method": "steamworks"}) as helper:
            result = updater.try_update_tags("301650", "123", [" CRA ", "", "Pilot"])

        self.assertEqual(result["method"], "steamworks")
        helper.assert_called_once_with("C:/game/steam_api.dll", "301650", "123", ["CRA", "Pilot"], "", 20.0,
                                       preview_path=None, init_app_id=None)

    def test_items_made_by_the_uploader_tool_are_updated_as_that_app(self):
        # Steam ignores a preview sent as the game for an item the official
        # uploader tool (450970) created; Steamworks must run as the creator.
        backend = self.uploader.workshop_backend
        self.assertEqual(backend.creator_app_id({"creator_app_id": 450970}, default="301650"), "450970")
        self.assertEqual(backend.creator_app_id({}, default="301650"), "301650")

        updater = SteamworksTagUpdater()
        with patch.object(steamworks_tags.os, "name", "nt"), \
                patch.object(steamworks_tags, "steam_client_running", return_value=True), \
                patch.object(updater, "find_steam_api_path", return_value=None), \
                patch.object(updater, "helper_available", return_value="C:/game/steam_api.dll"), \
                patch.object(updater, "_update_tags_via_helper", return_value={"method": "steamworks"}) as helper:
            updater.try_update_item("301650", "123", preview_path=__file__, init_app_id="450970")
        self.assertEqual(helper.call_args.kwargs["init_app_id"], "450970")
        self.assertEqual(helper.call_args.args[1], "301650")   # the item still belongs to the game

    def test_steamworks_update_says_so_when_steam_is_not_running(self):
        updater = SteamworksTagUpdater()
        with patch.object(steamworks_tags.os, "name", "nt"), \
                patch.object(steamworks_tags, "steam_client_running", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "Steam is not running"):
                updater.try_update_tags("301650", "123", ["CRA"])

    def _fake_helper_dll(self):
        game_dir = os.path.join(self.test_dir, "game")
        os.makedirs(game_dir, exist_ok=True)
        dll = os.path.join(game_dir, "steam_api.dll")
        with open(dll, "wb") as f:
            f.write(b"STEAMUGC_INTERFACE_VERSION009 SteamUtils008 SteamUser019")
        return dll

    @staticmethod
    def _fake_popen(*lines, returncode=0):
        proc = MagicMock()
        proc.stdout = iter(line + "\n" for line in lines)
        proc.returncode = returncode
        proc.poll.return_value = returncode
        return proc

    def test_tag_helper_passes_tags_one_per_line_and_reads_its_json_result(self):
        import base64

        dll = self._fake_helper_dll()
        updater = SteamworksTagUpdater()
        proc = self._fake_popen("noise", '{"ok": true, "publishedfileid": "123", "needs_legal_agreement": false}')
        with patch.object(steamworks_tags, "_powershell_32", return_value="powershell32.exe"), \
                patch.object(steamworks_tags.subprocess, "Popen", return_value=proc) as popen:
            result = updater._update_tags_via_helper(dll, "301650", "123", ["CRA", "Pilot, Ölig"], "", 20)

        cmd = popen.call_args.args[0]
        self.assertEqual(cmd[cmd.index("-InitAppId") + 1], "301650")   # defaults to the game
        tags = base64.b64decode(cmd[cmd.index("-TagsB64") + 1]).decode("utf-8")
        self.assertEqual(tags.split("\n"), ["CRA", "Pilot, Ölig"])
        self.assertEqual(cmd[cmd.index("-UgcVersion") + 1], "STEAMUGC_INTERFACE_VERSION009")
        self.assertEqual(cmd[cmd.index("-UserVersion") + 1], "SteamUser019")
        self.assertNotIn("-ContentB64", cmd)    # a tag update never touches the content
        self.assertEqual(popen.call_args.kwargs["env"]["SteamAppId"], "301650")
        self.assertEqual(result["publishedfileid"], "123")

        proc = self._fake_popen('{"ok": false, "error": "SteamAPI_Init failed."}', returncode=1)
        with patch.object(steamworks_tags, "_powershell_32", return_value="powershell32.exe"), \
                patch.object(steamworks_tags.subprocess, "Popen", return_value=proc):
            with self.assertRaisesRegex(RuntimeError, "SteamAPI_Init failed"):
                updater._update_tags_via_helper(dll, "301650", "123", ["CRA"], "", 20)

    def test_publish_item_creates_new_items_and_streams_progress(self):
        import base64

        dll = self._fake_helper_dll()
        updater = SteamworksTagUpdater()
        proc = self._fake_popen(
            '{"created": "999", "needs_legal_agreement": false}',
            '{"progress": {"status": 3, "processed": 50, "total": 100}}',
            '{"ok": true, "eresult": 1, "needs_legal_agreement": false, "publishedfileid": "999"}')
        progress, created = [], []
        with patch.object(steamworks_tags, "steam_client_running", return_value=True), \
                patch.object(updater, "helper_available", return_value=dll), \
                patch.object(steamworks_tags, "_powershell_32", return_value="powershell32.exe"), \
                patch.object(steamworks_tags.subprocess, "Popen", return_value=proc) as popen:
            result = updater.publish_item(
                "301650", "0", title="My Mod", description="", content_folder=self.test_dir,
                preview_path="", tags=["Map", " "], visibility="3", change_note="first",
                on_progress=progress.append, on_created=lambda i, legal: created.append(i))

        cmd = popen.call_args.args[0]
        self.assertEqual(cmd[cmd.index("-ItemId") + 1], "0")                   # 0 creates the item
        self.assertEqual(base64.b64decode(cmd[cmd.index("-ContentB64") + 1]).decode(), os.path.abspath(self.test_dir))
        self.assertEqual(cmd[cmd.index("-Visibility") + 1], "3")
        self.assertNotIn("-DescriptionB64", cmd)                               # blank keeps Steam's
        self.assertNotIn("-PreviewB64", cmd)
        self.assertEqual(created, ["999"])
        self.assertEqual(progress, [{"status": 3, "processed": 50, "total": 100}])
        self.assertEqual(result, {"publishedfileid": "999", "needs_legal_agreement": False, "created": True})

    def test_publish_item_keeps_the_new_id_when_the_upload_fails(self):
        dll = self._fake_helper_dll()
        updater = SteamworksTagUpdater()
        proc = self._fake_popen('{"created": "999", "needs_legal_agreement": false}',
                                '{"ok": false, "eresult": 9, "stage": "submit"}', returncode=1)
        with patch.object(steamworks_tags, "steam_client_running", return_value=True), \
                patch.object(updater, "helper_available", return_value=dll), \
                patch.object(steamworks_tags, "_powershell_32", return_value="powershell32.exe"), \
                patch.object(steamworks_tags.subprocess, "Popen", return_value=proc):
            with self.assertRaises(RuntimeError) as ctx:
                updater.publish_item("301650", "0", title="T", description="", content_folder=self.test_dir)
        self.assertIn("EResult 9: FileNotFound", str(ctx.exception))
        self.assertIn("What to do:", str(ctx.exception))
        self.assertEqual(ctx.exception.created_item_id, "999")

    def test_steamcmd_failure_explains_what_steam_reported(self):
        self.uploader.steamcmd_path = DummyVar(os.path.join(self.test_dir, "steamcmd.exe"))
        self.uploader.game_var = DummyVar(next(iter(self.uploader.games)))
        os.makedirs(os.path.join(self.test_dir, "logs"))
        with open(os.path.join(self.test_dir, "logs", "console_log.txt"), "w") as f:
            f.write("ERROR! Failed to update workshop item (Access Denied).\n")

        hidden = self.uploader._steamcmd_reported_error()   # SteamCMD exited 0 anyway
        self.assertIn("rejected the upload", hidden)
        self.assertIn("EResult 15", hidden)
        self.assertIn("What to do:", hidden)

        msg = self.uploader._steamcmd_failure_message(5, use_cached=False)
        self.assertIn("code 5", msg)
        self.assertIn("Access Denied (EResult 15)", msg)

    def test_publishing_through_steamworks_needs_no_steamcmd_login(self):
        preview = os.path.join(self.test_dir, "p.jpg")
        open(preview, "wb").close()
        check = dict(title="T", description="", steamcmd_path="", content_path=self.test_dir, preview_path=preview,
                     username="", use_cached_creds=False, title_limit=128, description_limit=8000)
        preflight = UploadPreflight()
        self.assertIsNotNone(preflight.validate_inputs(**check))                     # SteamCMD route
        self.assertIsNone(preflight.validate_inputs(**check, via_steamworks=True))   # Steam client route

    def test_steamworks_publish_records_the_item_and_updates_the_link(self):
        self.uploader.root.after = lambda _delay, fn: fn()
        self.uploader.item_id_var = DummyVar("0")
        self.uploader._record_successful_publish = MagicMock()
        self.uploader._ensure_steam_preview = MagicMock()
        self.uploader.refresh_current_project_readiness = MagicMock()
        self.uploader._set_busy = MagicMock()
        updater = MagicMock()
        updater.publish_item.return_value = {"publishedfileid": "999", "needs_legal_agreement": False, "created": True}
        self.uploader._get_steamworks_tag_updater = MagicMock(return_value=updater)

        self.uploader.run_steamworks_publish("0", "301650", self.test_dir, "", "T", "", "0", ["Map"], "note")

        self.assertEqual(updater.publish_item.call_args.kwargs["init_app_id"], "301650")   # new items: the game
        self.assertEqual(self.uploader.item_id_var.get(), "999")
        self.uploader._record_successful_publish.assert_called_once_with("999")
        self.uploader._set_busy.assert_called_with("Upload", False)

    def test_steamworks_init_uses_the_entry_point_the_dll_exports(self):
        updater = SteamworksTagUpdater()
        flat = MagicMock(spec=["SteamAPI_InitFlat"])
        flat.SteamAPI_InitFlat.return_value = 0
        updater._init_steam_api(flat)
        flat.SteamAPI_InitFlat.assert_called_once()

        legacy = MagicMock(spec=["SteamAPI_Init"])
        legacy.SteamAPI_Init.return_value = False
        with self.assertRaises(RuntimeError):
            updater._init_steam_api(legacy)

    def test_tag_update_reports_the_native_failure_when_the_web_api_refuses(self):
        updater = MagicMock()
        updater.try_update_tags.side_effect = FileNotFoundError("needs steam_api64.dll")
        service = self.uploader.workshop_backend.steam_service
        service.request_with_retry = MagicMock(side_effect=RuntimeError("HTTP 403"))

        with self.assertRaises(RuntimeError) as ctx:
            self.uploader.workshop_backend.update_workshop_tags(
                api_key="key", item_id="123", appid="301650", tags=["Pilot"], steamworks_updater=updater)

        self.assertIn("needs steam_api64.dll", str(ctx.exception))
        self.assertIn("publisher key", str(ctx.exception))

    def test_scan_mod_safety_does_not_require_every_allowed_param(self):
        self.uploader.resource_dir = self.test_dir

        with open(os.path.join(self.test_dir, "odfHeaderList.txt"), "w", encoding="utf-8") as f:
            f.write("CraftClass\n")
        with open(os.path.join(self.test_dir, "bzrODFparams.txt"), "w", encoding="utf-8") as f:
            f.write("[CraftClass]\nweaponName\nreloadDelay?\n")
        with open(os.path.join(self.test_dir, "test.odf"), "w", encoding="utf-8") as f:
            f.write("[CraftClass]\nweaponName = \"gun\"\n")

        issues = self.uploader.scan_mod_safety(self.test_dir)
        self.assertFalse(any(issue[1] == "Missing Fields" for issue in issues))

    def test_scan_mod_safety_honors_explicit_required_param_marker(self):
        self.uploader.resource_dir = self.test_dir

        with open(os.path.join(self.test_dir, "odfHeaderList.txt"), "w", encoding="utf-8") as f:
            f.write("CraftClass\n")
        with open(os.path.join(self.test_dir, "bzrODFparams.txt"), "w", encoding="utf-8") as f:
            f.write("[CraftClass]\n!weaponName\nreloadDelay?\n")
        with open(os.path.join(self.test_dir, "test.odf"), "w", encoding="utf-8") as f:
            f.write("[CraftClass]\nreloadDelay = 1\n")

        issues = self.uploader.scan_mod_safety(self.test_dir)
        missing = [issue for issue in issues if issue[1] == "Missing Fields"]
        self.assertEqual(len(missing), 1)
        self.assertIn("weaponname", missing[0][2].lower())

    def test_fingerprint_inventory_changes_when_file_changes(self):
        target = os.path.join(self.test_dir, "test.txt")
        with open(target, "w", encoding="utf-8") as f:
            f.write("alpha")

        first = self.uploader._fingerprint_inventory(self.uploader._build_mod_inventory(self.test_dir))

        with open(target, "w", encoding="utf-8") as f:
            f.write("beta content")

        second = self.uploader._fingerprint_inventory(self.uploader._build_mod_inventory(self.test_dir))
        self.assertNotEqual(first, second)

    def test_auth_state_guard_required_reveals_guard_field(self):
        self.uploader.use_cached_creds_var = DummyVar(False)
        self.uploader.steam_login_status_var = DummyVar("")
        self.uploader.auth_detail_var = DummyVar("")
        self.uploader.guard_label.reset_mock()
        self.uploader.guard_entry.reset_mock()

        self.uploader._set_auth_state("guard_required")

        self.uploader.guard_label.grid.assert_called()
        self.uploader.guard_entry.grid.assert_called()
        self.assertIn("Guard", self.uploader.steam_login_status_var.get())

    def test_auth_state_cached_ready_hides_manual_credentials(self):
        self.uploader.use_cached_creds_var = DummyVar(True)
        self.uploader.steam_login_status_var = DummyVar("")
        self.uploader.auth_detail_var = DummyVar("")
        self.uploader.user_entry.reset_mock()
        self.uploader.pwd_entry.reset_mock()
        self.uploader.guard_entry.reset_mock()
        self.uploader.auth_row.reset_mock()

        self.uploader._set_auth_state("cached_ready")

        self.uploader.user_entry.grid_remove.assert_called()
        self.uploader.pwd_entry.grid_remove.assert_called()
        self.uploader.guard_entry.grid_remove.assert_called()
        self.uploader.auth_row.grid_remove.assert_called()

    def test_steam_service_detects_configured_steamcmd_first(self):
        steamcmd_dir = os.path.join(self.test_dir, "steamcmd")
        os.makedirs(steamcmd_dir, exist_ok=True)
        steamcmd_path = os.path.join(steamcmd_dir, "steamcmd.exe")
        with open(steamcmd_path, "w", encoding="utf-8") as f:
            f.write("stub")

        detected = self.uploader.steam_service.detect_steamcmd(
            configured_path=steamcmd_path,
            base_dir=self.test_dir,
        )

        self.assertEqual(detected, os.path.abspath(steamcmd_path))

    def test_steam_service_detects_cached_steamcmd_identity(self):
        steamcmd_dir = os.path.join(self.test_dir, "steamcmd")
        config_dir = os.path.join(steamcmd_dir, "config")
        os.makedirs(config_dir, exist_ok=True)
        steamcmd_path = os.path.join(steamcmd_dir, "steamcmd.exe")
        with open(steamcmd_path, "w", encoding="utf-8") as f:
            f.write("stub")
        loginusers = os.path.join(config_dir, "loginusers.vdf")
        with open(loginusers, "w", encoding="utf-8") as f:
            f.write('"users"\n{\n"76561198000000001"\n{\n"AccountName" "alpha"\n"PersonaName" "Alpha User"\n"MostRecent" "1"\n}\n}\n')

        account = self.uploader.steam_service.detect_cached_steamcmd_identity(steamcmd_path)

        self.assertIsNotNone(account)
        self.assertEqual(account["steamid"], "76561198000000001")
        self.assertEqual(account["account_name"], "alpha")

    def test_resolving_owner_schedules_library_refresh(self):
        self.uploader.api_key_var = DummyVar("key")
        self.uploader.manage_identity_var = DummyVar("grizzly")
        self.uploader.owner_status_var = DummyVar("")
        self.uploader.resolve_steam_id = MagicMock(return_value="76561198000000001")
        self.uploader.refresh_workshop_items = MagicMock()
        self.uploader.root.after = lambda _delay, fn: fn()

        steam_id = self.uploader.resolve_owner_identity(quiet=False)

        self.assertEqual(steam_id, "76561198000000001")
        self.uploader.refresh_workshop_items.assert_called_once_with(quiet=True)

    def test_extract_loginusers_accounts_vdf_parser(self):
        vdf_content = """
"users"
{
    "76561198000000001"
    {
        "AccountName" "alpha"
        "PersonaName" "Alpha User"
        "MostRecent" "1"
    }
    "76561198000000002"
    {
        "AccountName" "beta"
        "PersonaName" "Beta User"
        "MostRecent" "0"
    }
}
"""
        vdf_path = os.path.join(self.test_dir, "loginusers.vdf")
        with open(vdf_path, "w", encoding="utf-8") as f:
            f.write(vdf_content)

        accounts = self.uploader._extract_loginusers_accounts(vdf_path)
        self.assertEqual(len(accounts), 2)
        self.assertEqual(accounts[0]["steamid"], "76561198000000001")
        self.assertEqual(accounts[0]["account_name"], "alpha")
        self.assertEqual(accounts[0]["persona_name"], "Alpha User")

    def test_resolve_steam_id_profile_url(self):
        steam_id = self.uploader.resolve_steam_id("https://steamcommunity.com/profiles/76561198000000001", "dummy")
        self.assertEqual(steam_id, "76561198000000001")

    def test_resolve_steam_id_vanity(self):
        with patch.object(self.uploader.steam_service, "resolve_vanity_to_steamid", return_value="76561198000000009") as resolve_mock:
            steam_id = self.uploader.resolve_steam_id("https://steamcommunity.com/id/grizzly", "dummy")
            self.assertEqual(steam_id, "76561198000000009")
            resolve_mock.assert_called_once()

    def test_qr_poll_uses_request_id_from_session(self):
        self.uploader.qr_session_id = "client-123"
        self.uploader.qr_request_id = "request-456"
        response = MagicMock()
        response.status_code = 200
        response.json.return_value = {"response": {}}
        self.uploader.steam_service.poll_qr_auth_session = MagicMock(return_value=response)
        self.uploader.root.after = MagicMock()

        self.uploader.poll_qr_status()

        self.uploader.steam_service.poll_qr_auth_session.assert_called_once_with(
            client_id="client-123",
            request_id="request-456",
            timeout=5,
        )

    def test_use_selected_item_id_for_upload_sets_update_target(self):
        content_dir = os.path.join(self.test_dir, "content")
        os.makedirs(content_dir, exist_ok=True)
        self.uploader.mod_path = DummyVar(content_dir)
        self.uploader.item_id_var = DummyVar("0")
        self.uploader.tree = MagicMock()
        self.uploader.tree.selection.return_value = ["item1"]
        self.uploader.tree.item.return_value = {"values": ["My Mod", "999"]}
        self.uploader.notebook = MagicMock()
        self.uploader.upload_tab = MagicMock()
        self.uploader.save_current_project_state = MagicMock()

        ok = self.uploader.use_selected_item_id_for_upload()
        self.assertTrue(ok)
        self.assertEqual(self.uploader.item_id_var.get(), "999")
        self.uploader.notebook.select.assert_called_once()
        self.uploader.save_current_project_state.assert_called_once_with(quiet=True)

    def test_linking_a_folder_unlinks_other_profiles_targeting_the_item(self):
        u = self.uploader
        u.project_store = ProjectStore(os.path.join(self.test_dir, "profiles"), AppFileManager())
        mine, other = (os.path.join(self.test_dir, n, "content") for n in ("a", "b"))
        os.makedirs(mine)
        os.makedirs(other)
        other_profile = u.project_store.save_project({"project_name": "content", "mod_path": other, "item_id": "999"})
        u.mod_path = DummyVar(mine)
        u.item_id_var = DummyVar("0")
        u.tree = MagicMock()
        u.tree.selection.return_value = ["item1"]
        u.tree.item.return_value = {"values": ["My Mod", "999"]}
        u.notebook = MagicMock()
        u.upload_tab = MagicMock()
        u.save_current_project_state = MagicMock()
        u.log = MagicMock()
        u.refresh_recent_projects = MagicMock()

        with patch.object(uploader.messagebox, "askyesno", return_value=False) as ask:
            self.assertFalse(u.use_selected_item_id_for_upload())
            self.assertIn(other_profile, ask.call_args.args[1])   # the dialog names what will be unlinked
        self.assertEqual(u.project_store.load_project(other_profile)["item_id"], "999")   # declined: untouched

        with patch.object(uploader.messagebox, "askyesno", return_value=True):
            self.assertTrue(u.use_selected_item_id_for_upload())
        self.assertEqual(u.item_id_var.get(), "999")
        self.assertEqual(u.project_store.load_project(other_profile)["item_id"], "0")
        self.assertTrue(any(other_profile in c.args[0] for c in u.log.call_args_list))
        self.assertEqual(u._check_publish(mine, [{"rel_path": "x.ini"}]).linked_elsewhere, [])

    def test_start_upload_cached_credentials_does_not_require_username(self):
        sc_path = os.path.join(self.test_dir, "steamcmd.exe")
        with open(sc_path, "w", encoding="utf-8") as f:
            f.write("exe")

        content_dir = os.path.join(self.test_dir, "content")
        os.makedirs(content_dir, exist_ok=True)
        with open(os.path.join(content_dir, "mymod.ini"), "w", encoding="utf-8") as f:
            f.write('[WORKSHOP]\nmapType = "mod"\n')
        preview_path = os.path.join(self.test_dir, "preview.jpg")
        with open(preview_path, "w", encoding="utf-8") as f:
            f.write("img")

        self.uploader.base_dir = self.test_dir
        self.uploader.desc_text = MagicMock()
        self.uploader.desc_text.get.return_value = "desc"

        self.uploader.title_var = DummyVar("Test Mod")
        self.uploader.steamcmd_path = DummyVar(sc_path)
        self.uploader.mod_path = DummyVar(content_dir)
        self.uploader.preview_path = DummyVar(preview_path)
        self.uploader.username_var = DummyVar("")
        self.uploader.password_var = DummyVar("")
        self.uploader.use_cached_creds_var = DummyVar(True)
        self.uploader.visibility_var = DummyVar("0 (Public)")
        self.uploader.item_id_var = DummyVar("0")
        self.uploader.note_var = DummyVar("note")
        self.uploader.game_var = DummyVar("BZ98R")
        self.uploader.manage_identity_var = DummyVar("")

        self.uploader._build_mod_inventory = MagicMock(return_value=[
            {"rel_path": "mymod.ini", "size": 1, "mtime_ns": 1}])
        self.uploader._collect_mod_findings = MagicMock(return_value={
            "inventory": [],
            "issues": [],
            "validation_errors": [],
            "validation_warnings": [],
            "trn_line_endings": [],
            "trn_duplicate_headers": [],
            "legacy_files": [],
        })
        self.uploader.show_safety_warning = MagicMock(return_value=True)
        self.uploader.save_config = MagicMock()
        self.uploader._confirm_upload_plan = MagicMock(return_value=True)
        self.uploader._run_off_ui = _run_inline

        with patch.object(uploader.threading, "Thread") as thread_mock:
            thread_instance = MagicMock()
            thread_mock.return_value = thread_instance
            self.uploader.start_upload()
            thread_mock.assert_called_once()

        uploader.messagebox.showerror.assert_not_called()

    # --- publish safety ---------------------------------------------------------
    def _publish_setup(self, files=("mymod.ini",)):
        content = os.path.join(self.test_dir, "content")
        os.makedirs(content, exist_ok=True)
        for name in files:
            with open(os.path.join(content, name), "w", encoding="utf-8") as f:
                f.write("x")
        sc = os.path.join(self.test_dir, "steamcmd.exe")
        preview = os.path.join(self.test_dir, "preview.jpg")
        for path in (sc, preview):
            with open(path, "w", encoding="utf-8") as f:
                f.write("x")
        u = self.uploader
        u.base_dir = self.test_dir
        u.desc_text = MagicMock()
        u.desc_text.get.return_value = "desc"
        for name, value in (("title_var", "Mod"), ("steamcmd_path", sc), ("mod_path", content),
                            ("preview_path", preview), ("username_var", ""), ("password_var", ""),
                            ("use_cached_creds_var", True), ("visibility_var", "0 (Public)"),
                            ("item_id_var", "0"), ("note_var", "n"), ("game_var", "BZ98R"),
                            ("manage_identity_var", "")):
            setattr(u, name, DummyVar(value))
        u.save_config = MagicMock()
        u._confirm_upload_plan = MagicMock(return_value=True)
        u._workshop_dirs = MagicMock(return_value=[])
        u._run_off_ui = _run_inline
        return content

    def _upload_starts(self):
        with patch.object(uploader.threading, "Thread") as thread_mock:
            self.uploader.start_upload()
            return thread_mock.called

    def test_publish_goes_through_the_steam_client_when_it_can(self):
        self._publish_setup()
        self.uploader.steamcmd_path = DummyVar("")          # no SteamCMD needed on this route
        self.uploader._steamworks_publish_available = MagicMock(return_value=True)
        with patch.object(uploader.threading, "Thread") as thread_mock:
            self.uploader.start_upload()
        uploader.messagebox.showerror.assert_not_called()
        self.assertEqual(thread_mock.call_args.kwargs["target"], self.uploader.run_steamworks_publish)
        self.assertFalse(os.path.exists(os.path.join(self.test_dir, "upload.vdf")))

    def test_empty_or_non_mod_folder_is_never_published(self):
        self._publish_setup(files=())
        uploader.messagebox.showerror.reset_mock()
        self.assertFalse(self._upload_starts())
        self.assertIn("empty", uploader.messagebox.showerror.call_args[0][1])
        self._publish_setup(files=("readme.txt",))
        self.assertFalse(self._upload_starts())
        self.assertIn("no .ini file", uploader.messagebox.showerror.call_args[0][1])

    def test_update_that_wipes_most_files_needs_its_own_confirmation(self):
        self._publish_setup()
        self.uploader.item_id_var.set("123")
        self.uploader.current_project_data = {"last_upload_inventory": {f"odf/u{i}.odf": {} for i in range(30)}}
        uploader.messagebox.askyesno.return_value = False
        self.assertFalse(self._upload_starts())
        self.assertIn("removes 30 of the 30 files", uploader.messagebox.askyesno.call_args[0][1])
        uploader.messagebox.askyesno.return_value = True
        self.assertTrue(self._upload_starts())

    def test_selecting_a_library_row_does_not_change_the_upload_target(self):
        self._publish_setup()
        self.uploader.tree = MagicMock()
        self.uploader.tree.selection.return_value = ["row"]
        self.uploader.tree.item.return_value = {"values": ["Someone else's mod", "999"]}
        self.uploader._on_manage_selection()
        self.assertEqual(self.uploader.item_id_var.get(), "0")
        uploader.messagebox.askyesno.return_value = False   # the explicit link asks first
        self.uploader.save_current_project_state = MagicMock()
        self.assertFalse(self.uploader.use_selected_item_id_for_upload())
        self.assertEqual(self.uploader.item_id_var.get(), "0")

    def test_switching_to_a_folder_without_a_profile_drops_the_previous_item(self):
        content = self._publish_setup()
        other = os.path.join(self.test_dir, "other_mod")
        os.makedirs(other)
        self.uploader.project_store = ProjectStore(os.path.join(self.test_dir, "profiles"), AppFileManager())
        self.uploader.current_project_data = {"mod_path": content, "item_id": "123"}
        self.uploader.item_id_var.set("123")
        self.uploader.project_name_var = DummyVar("")
        self.uploader.project_hint_var = DummyVar("")
        self.uploader.mod_path.set(other)
        self.uploader._on_mod_path_changed()
        self.assertEqual(self.uploader.item_id_var.get(), "0")

    def test_installed_workshop_copy_is_offered_as_the_link(self):
        content = self._publish_setup(files=("isdfmscc.ini",))
        workshop = os.path.join(self.test_dir, "workshop", "301650")
        os.makedirs(os.path.join(workshop, "3001"))
        with open(os.path.join(workshop, "3001", "isdfmscc.ini"), "w", encoding="utf-8") as f:
            f.write("x")
        self.uploader._workshop_dirs = MagicMock(return_value=[workshop])
        self.uploader.project_store = ProjectStore(os.path.join(self.test_dir, "profiles"), AppFileManager())
        self.uploader.current_project_data = {}
        self.uploader.save_current_project_state = MagicMock()
        self.uploader._update_project_status = MagicMock()
        uploader.messagebox.askyesno.return_value = False
        self.assertIsNone(self.uploader.suggest_workshop_link(content))
        self.assertEqual(self.uploader.current_project_data["declined_links"], ["3001"])
        self.assertIsNone(self.uploader.suggest_workshop_link(content))      # a declined item is not offered again
        self.uploader.current_project_data = {}
        uploader.messagebox.askyesno.return_value = True
        self.assertEqual(self.uploader.suggest_workshop_link(content), "3001")
        self.assertEqual(self.uploader.item_id_var.get(), "3001")

    def test_legacy_files_are_moved_to_a_backup_not_deleted(self):
        mod = os.path.join(self.test_dir, "mod")
        os.makedirs(os.path.join(mod, "textures"))
        legacy = os.path.join(mod, "textures", "old.map")
        with open(legacy, "wb") as f:
            f.write(b"map")
        backup = os.path.join(self.test_dir, "backup")
        self.assertEqual(ContentFixer().delete_legacy_files([legacy], backup, mod), 1)
        self.assertFalse(os.path.exists(legacy))
        with open(os.path.join(backup, "textures", "old.map"), "rb") as f:
            self.assertEqual(f.read(), b"map")

    def test_legacy_backup_survives_paths_that_have_no_relative_form(self):
        legacy = os.path.join(self.test_dir, "old.map")
        backup = os.path.join(self.test_dir, "backup")
        with open(legacy, "wb") as f:
            f.write(b"map")
        with patch.object(os.path, "relpath", side_effect=ValueError("path is on mount 'C:', start on mount 'D:'")):
            self.assertEqual(ContentFixer().delete_legacy_files([legacy], backup, "C:/Mods/mod"), 1)
        self.assertTrue(os.path.exists(os.path.join(backup, "old.map")))
        bad_mod = MagicMock()
        bad_mod.__fspath__ = MagicMock(return_value=None)   # not a real path
        with open(legacy, "wb") as f:
            f.write(b"map")
        self.assertEqual(ContentFixer().delete_legacy_files([legacy], os.path.join(backup, "2"), bad_mod), 1)

    def test_backup_folder_name_is_valid_on_every_file_system(self):
        for folder in ('C:/Mods/My <Best> Mod: "v2"?', MagicMock()):
            self.uploader.mod_path = DummyVar(folder)
            name = os.path.basename(self.uploader._backup_dir("x"))
            self.assertRegex(name, r"^[\w.-]+$")

    def test_legacy_backup_never_lands_outside_the_backup_folder(self):
        outside = os.path.join(self.test_dir, "elsewhere", "stray.map")
        os.makedirs(os.path.dirname(outside))
        with open(outside, "wb") as f:
            f.write(b"map")
        backup = os.path.join(self.test_dir, "backup")
        mod = os.path.join(self.test_dir, "a", "b", "mod")   # the file is not inside the mod
        self.assertEqual(ContentFixer().delete_legacy_files([outside], backup, mod), 1)
        self.assertFalse(os.path.exists(outside))
        self.assertTrue(os.path.exists(os.path.join(backup, "stray.map")))

    def test_trn_fixes_keep_non_ascii_bytes(self):
        path = os.path.join(self.test_dir, "caf\u00e9.trn")
        with open(path, "wb") as f:
            f.write(b"[Size]\nName = caf\xe9\n[Size]\nWidth = 1\n")
        fixer = ContentFixer()
        fixer.fix_trn_duplicates([path])
        fixer.fix_trn_files([path])
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"[Size]\r\nName = caf\xe9\r\n")


if __name__ == '__main__':
    unittest.main()
