# This file is covered by the GNU General Public License.
# See the file COPYING for more details.

"""Exercise Sogou candidate navigation without a running NVDA or a real IME."""

import importlib
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch


PLUGIN_DIR = Path(__file__).resolve().parents[2] / "addon" / "globalPlugins"
LAYOUT = "搜狗拼音输入法"
FIRST = "你\n那\n呢"
SECOND = "能\n年\n内"


def load_plugin():
	# Only replace NVDA's OS/UI dependencies. Load the actual plugin,
	# candidate parser, settings, script handlers and duplicate suppression.
	stubs = {
		name: Mock()
		for name in (
			"api",
			"addonHandler",
			"brailleInput",
			"characterProcessing",
			"comtypes",
			"config",
			"controlTypes",
			"eventHandler",
			"inputCore",
			"NVDAHelper",
			"queueHandler",
			"speech",
			"textInfos",
			"winUser",
			"wx",
			"gui",
			"logHandler",
			"NVDAObjects",
			"NVDAObjects.behaviors",
			"NVDAObjects.UIA",
			"keyboardHandler",
			"ime_expressive.describer",
			"ime_expressive.uiaHelper",
		)
	}
	stubs["globalPluginHandler"] = NS(GlobalPlugin=object)
	with patch.dict(sys.modules, stubs), patch.object(sys, "path", [str(PLUGIN_DIR), *sys.path]):
		return importlib.import_module("ime_expressive")


ime = load_plugin()


class NavigationTests(unittest.TestCase):
	def setUp(self):
		self.output, self.keys = [], []
		self.options = {
			"autoReportAllCandidates": False,
			"candidateCharacterDescription": 2,
			"reportCandidateBeforeDescription": 2,
			"selectedLeftOrRight": 0,
			"navigateKeys": 0,
			"spellEnglishCandidates": False,
			"sogouArrowNavigation": True,
			"sogouPreviousPageEnd": True,
		}
		ime.config.conf = {ime.settings.CONF_SECTION: self.options}
		ime.NVDAHelper.lastLayoutString = LAYOUT
		ime.NVDAHelper.lastLanguageID = 2052
		ime.api.getFocusObject.return_value = object()
		ime.KeyboardInputGesture.fromName.side_effect = lambda name: NS(send=lambda: self.keys.append(name))
		self.p = object.__new__(ime.GlobalPlugin)
		self.p._reportedProfileError = False
		self.p._activeSogouProfile = Mock(return_value=False)
		self.p._state = ime.ImeStateManager()
		self.p._state.lastLayoutString = LAYOUT
		self.p._describer = NS(buildSpeechParts=lambda text: (text, None, True))
		self.p._speakCharacter = lambda text, **kw: self.output.append(text)
		self.p.bindGestures = Mock()
		self.p._entryGestures = ime.settings.buildGestureMap()
		self.p._resetSogou()
		self.p._currentCompositionString = self.p._lastAutoReportCandidatesString = ""
		self.p._nextInputToken = self.p._lastInputToken = 1
		self.p._lastNonTrackedInputTime = None

	def update(self, page, index, method=""):
		self.p.handleInputCandidateListUpdate(page, index, method)

	def press(self, code):
		gesture = NS(vkCode=code, isModifier=False, send=lambda: self.keys.append(code))
		self.p._onDecideExecuteGesture(gesture)
		self.p.script_pressKey(gesture)

	def test_cross_page_and_repeated_notifications(self):
		self.update(FIRST, 2)
		self.press(ime.VK_DOWN)
		self.update(SECOND, 0)
		self.press(ime.VK_UP)
		for index in (0, 0, 0, 2, 2, 2):
			self.update(FIRST, index)
		self.assertEqual(self.keys, ["rightArrow", "pageUp", "end"])
		self.assertEqual(self.output, ["呢", "能", "呢"])
		self.assertEqual(self.p._state.selectedCandidate, "呢")

	def test_startup_without_a_layout_name(self):
		self.p._activeSogouProfile.return_value = True
		for layout in ("00000804", "0x0804", "", None):
			with self.subTest(layout=layout):
				self.keys.clear()
				ime.NVDAHelper.lastLayoutString = layout
				self.update(FIRST, 2)
				self.press(ime.VK_DOWN)
				self.update(SECOND, 0)
				self.press(ime.VK_UP)
				self.update(FIRST, 0)
				self.update(FIRST, 2)
				self.assertEqual(self.keys, ["rightArrow", "pageUp", "end"])

	def test_numeric_layout_is_not_proof_of_sogou(self):
		ime.NVDAHelper.lastLayoutString = "00000804"
		self.update(SECOND, 0)
		self.press(ime.VK_DOWN)
		self.assertEqual(self.keys, [ime.VK_DOWN])
		self.p._activeSogouProfile.assert_called_once()

	def test_profile_change_cancels_pending_end(self):
		ime.NVDAHelper.lastLayoutString = "00000804"
		self.p._activeSogouProfile.return_value = True
		self.update(SECOND, 0)
		self.press(ime.VK_UP)
		self.p._activeSogouProfile.return_value = False
		self.update(FIRST, 0)
		self.press(ime.VK_DOWN)
		self.assertEqual(self.keys, ["pageUp", ime.VK_DOWN])

	def test_explicit_ime_takes_priority_over_layout(self):
		ime.NVDAHelper.lastLayoutString = "00000804"
		for method in ("SogouTSF.ime", r"C:\Windows\SogouPY.ime"):
			self.assertTrue(self.p._useSogouNavigation(method))
		self.p._activeSogouProfile.return_value = True
		for method in ("ms", "Weasel", "QQPinyin.ime", "other.ime"):
			self.assertFalse(self.p._useSogouNavigation(method))
		self.p._activeSogouProfile.assert_not_called()

	def test_page_size_is_not_hard_coded(self):
		self.update(SECOND, 0)
		self.press(ime.VK_LEFT)
		self.update("甲\n乙\n丙\n丁", 0)
		self.update("甲\n乙\n丙\n丁", 3)
		self.assertEqual(self.keys, ["pageUp", "end"])
		self.assertEqual(self.output, ["能", "丁"])

	def test_no_wrap_before_first_item(self):
		self.update(FIRST, 0)
		self.press(ime.VK_UP)
		self.update(FIRST, 0)
		self.assertEqual(self.keys, ["pageUp"])

	def test_move_within_page(self):
		self.update(FIRST, 2)
		self.press(ime.VK_UP)
		self.update(FIRST, 1)
		self.assertEqual(self.keys, ["leftArrow"])
		self.assertEqual(self.output, ["呢", "那"])

	def test_empty_list_ends_interception(self):
		self.update(SECOND, 0)
		self.press(ime.VK_UP)
		self.update("", -1)
		self.press(ime.VK_DOWN)
		self.update(FIRST, 0)
		self.assertEqual(self.keys, ["pageUp", ime.VK_DOWN])

	def test_unrelated_ime_and_editing(self):
		self.press(ime.VK_DOWN)
		for layout in ("微软拼音", "搜狗五笔输入法", "小狼毫", "Weasel", "QQ拼音输入法", "QQ Pinyin", None):
			ime.NVDAHelper.lastLayoutString = layout
			self.update(FIRST, 0)
			self.press(ime.VK_DOWN)
			self.assertEqual(self.keys[-1], ime.VK_DOWN)
		self.assertEqual(self.keys, [ime.VK_DOWN] * 8)

	def test_defaults_do_not_intercept_or_query_tsf(self):
		for key in ("sogouArrowNavigation", "sogouPreviousPageEnd"):
			self.assertEqual(ime.settings.confspec[key], "boolean(default=False)")
			del self.options[key]
		ime.NVDAHelper.lastLayoutString = "00000804"
		self.p._activeSogouProfile.return_value = True
		self.update(SECOND, 0)
		for key in (ime.VK_UP, ime.VK_DOWN, ime.VK_LEFT):
			self.press(key)
		self.p.script_pressKeyDown(None)
		self.assertEqual(self.keys, [ime.VK_UP, ime.VK_DOWN, ime.VK_LEFT, "downarrow"])
		self.p._activeSogouProfile.assert_not_called()

	def test_other_ime_wins_over_stale_sogou_layout(self):
		for method in ("Weasel", "Weasel.ime", "QQPinyin.ime", "QQ拼音", "ms"):
			with self.subTest(method=method):
				self.update(SECOND, 0)
				self.press(ime.VK_UP)
				self.update(FIRST, 0, method)
				self.press(ime.VK_LEFT)
				self.p.script_pressKeyDown(None)
				self.assertEqual(self.keys[-3:], ["pageUp", ime.VK_LEFT, "downarrow"])

	def test_other_ime_with_identical_candidates_drops_interception(self):
		self.update(FIRST, 0)
		self.update(FIRST, 0, "Weasel.ime")
		self.press(ime.VK_DOWN)
		self.assertEqual(self.keys, [ime.VK_DOWN])

	def test_layout_changed_before_confirmation(self):
		self.update(SECOND, 0)
		self.press(ime.VK_UP)
		ime.NVDAHelper.lastLayoutString = "00000804"
		self.p._activeSogouProfile.return_value = True
		self.update(FIRST, 0)
		self.assertEqual(self.keys, ["pageUp"])

	def test_single_candidate_on_previous_page(self):
		self.update(SECOND, 0)
		self.press(ime.VK_UP)
		self.update("你", 0)
		self.assertEqual(self.keys, ["pageUp"])
		self.assertEqual(self.output, ["能", "你"])

	def test_new_focus_does_not_receive_candidate_navigation(self):
		self.update(SECOND, 0)
		ime.api.getFocusObject.return_value = object()
		self.press(ime.VK_UP)
		self.assertEqual(self.keys, [ime.VK_UP])

	def test_in_page_left_stays_native(self):
		self.update(FIRST, 1)
		self.press(ime.VK_LEFT)
		self.assertEqual(self.keys, [ime.VK_LEFT])

	def test_all_candidates_mode_only_reports_one_page_on_reversal(self):
		self.options["autoReportAllCandidates"] = True
		self.p._describer.formatAllCandidates = lambda text, index: text
		self.update(SECOND, 0)
		self.press(ime.VK_UP)
		self.update(FIRST, 0)
		self.update(FIRST, 2)
		self.assertEqual(self.keys, ["pageUp", "end"])
		self.assertEqual(self.output, [SECOND, "呢"])

	def test_delayed_page_never_sends_end_into_another_control(self):
		self.update(SECOND, 0)
		self.press(ime.VK_UP)
		ime.api.getFocusObject.return_value = object()
		self.update(FIRST, 0)
		self.assertEqual(self.keys, ["pageUp"])

	def test_new_key_cancels_pending_end(self):
		self.update(SECOND, 0)
		self.press(ime.VK_UP)
		self.p._onDecideExecuteGesture(NS(isModifier=False))
		self.update(FIRST, 0)
		self.assertNotIn("end", self.keys)

	def test_invalid_selection_ends_interception(self):
		self.update(SECOND, 0)
		self.press(ime.VK_LEFT)
		self.update("你", -1)
		self.update(FIRST, 0)
		self.assertEqual(self.keys, ["pageUp"])

	def test_settings_change_cancels_pending_end(self):
		self.update(SECOND, 0)
		self.press(ime.VK_UP)
		self.options["sogouPreviousPageEnd"] = False
		self.p._onSettingsSaved()
		self.update(FIRST, 0)
		self.assertEqual(self.keys, ["pageUp"])

	def test_active_microsoft_session_takes_precedence(self):
		self.p._state.isMicrosoftPinyin = True
		self.assertFalse(self.p._useSogouNavigation("SogouTSF.ime"))
		self.assertFalse(self.p._useSogouNavigation(""))

	def test_timeout(self):
		self.update(SECOND, 0)
		with patch.object(ime, "monotonic", side_effect=[1, 2]):
			self.press(ime.VK_UP)
			self.update(FIRST, 0)
		self.assertNotIn("end", self.keys)

	def test_only_reverse_paging_keeps_down_native(self):
		self.options["sogouArrowNavigation"] = False
		self.update(SECOND, 0)
		self.press(ime.VK_DOWN)
		self.p.script_pressKeyUp(None)
		self.press(ime.VK_LEFT)
		self.update(FIRST, 0)
		self.assertEqual(self.keys, [ime.VK_DOWN, "uparrow", "pageUp", "end"])

	def test_only_arrows_keeps_sogou_page_selection(self):
		self.options["sogouPreviousPageEnd"] = False
		self.update(SECOND, 0)
		self.press(ime.VK_UP)
		self.update(FIRST, 0)
		self.assertEqual(self.keys, ["leftArrow"])
		self.assertEqual(self.output, ["能", "你"])

	def test_shortcuts_navigate_across_pages(self):
		self.update(FIRST, 2)
		self.p.script_pressKeyDown(None)
		self.update(SECOND, 0)
		self.p.script_pressKeyUp(None)
		self.update(FIRST, 0)
		self.update(FIRST, 2)
		self.assertEqual(self.keys, ["rightArrow", "pageUp", "end"])
		self.assertEqual(self.output, ["呢", "能", "呢"])

	def test_no_extra_movement_for_already_selected_tail(self):
		self.update(SECOND, 0)
		self.press(ime.VK_UP)
		self.update(FIRST, 2)
		self.assertEqual(self.keys, ["pageUp"])
		self.assertEqual(self.output, ["能", "呢"])


if __name__ == "__main__":
	unittest.main()
