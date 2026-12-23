# -*- coding: UTF-8 -*-
# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2022-2026 NVDA Chinese Community Contributors
# This file is covered by the GNU General Public License.
# See the file COPYING for more details.

"""Configuration spec and settings panel for the IME Expressive.

Monkey-patches NVDA's InputCompositionPanel to add custom settings.
Widget references are stored on the panel instance (self.imeXxx) following
NVDA's own InputCompositionPanel convention.
"""

from __future__ import annotations

from collections.abc import Callable

import addonHandler
import config
import gui
import wx

from .enums import DescriptionMode, NavigateKeyMode, ReportThreshold, SelectKeyMode

addonHandler.initTranslation()

CONF_SECTION = "inputExpressive"

confspec: dict[str, str] = {
	"autoReportAllCandidates": "boolean(default=False)",
	"candidateCharacterDescription": "integer(default=2)",
	"reportCandidateBeforeDescription": "integer(default=2)",
	"selectedLeftOrRight": "integer(default=0)",
	"navigateKeys": "integer(default=0)",
	"sogouArrowNavigation": "boolean(default=False)",
	"sogouPreviousPageEnd": "boolean(default=False)",
	"spellEnglishCandidates": "boolean(default=False)",
	"reportCompositionStringChanges": "boolean(default=True)",
}


def initConfig() -> None:
	config.conf.spec[CONF_SECTION] = confspec


def useSogouArrows() -> bool:
	return config.conf[CONF_SECTION].get("sogouArrowNavigation", False)


def useSogouPreviousPageEnd() -> bool:
	return config.conf[CONF_SECTION].get("sogouPreviousPageEnd", False)


def getDescriptionMode() -> DescriptionMode:
	return DescriptionMode(config.conf[CONF_SECTION]["candidateCharacterDescription"])


def getReportThreshold() -> ReportThreshold:
	return ReportThreshold(config.conf[CONF_SECTION]["reportCandidateBeforeDescription"])


def getSelectKeyMode() -> SelectKeyMode:
	return SelectKeyMode(config.conf[CONF_SECTION]["selectedLeftOrRight"])


def getNavigateKeyMode() -> NavigateKeyMode:
	return NavigateKeyMode(config.conf[CONF_SECTION]["navigateKeys"])


def isAutoReportAllCandidates() -> bool:
	return config.conf[CONF_SECTION]["autoReportAllCandidates"]


def isSpellEnglishCandidates() -> bool:
	return config.conf[CONF_SECTION]["spellEnglishCandidates"]


def isReportCompositionStringChanges() -> bool:
	return config.conf[CONF_SECTION]["reportCompositionStringChanges"]


def _makeSettings(self, settingsSizer: wx.Sizer) -> None:
	"""Replacement makeSettings for InputCompositionPanel.

	Stores widget references on self (the panel instance) using imeXxx prefix
	to avoid colliding with NVDA's own widget names.
	"""
	helper = gui.guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
	self.imeAutoReportCheckBox = helper.addItem(
		wx.CheckBox(
			self,
			label=_(
				# Translators: The label for a checkbox in input composition settings
				# to automatically report all candidates when the candidate window appears.
				"Report all candidates automatically",
			),
		),
	)
	self.imeAutoReportCheckBox.SetValue(config.conf[CONF_SECTION]["autoReportAllCandidates"])
	self.imeDescriptionModeChoice = helper.addLabeledControl(
		_(
			# Translators: The label for a choice in input composition settings
			# configuring how many characters of a candidate should be described.
			"Candidate character description pattern",
		),
		wx.Choice,
		choices=[
			# Translators: A choice indicating character description is disabled.
			_("Off"),
			# Translators: A choice indicating up to 1 character will be described.
			_("Up to 1 character"),
			# Translators: A choice indicating up to 2 characters will be described.
			_("Up to 2 characters"),
			# Translators: A choice indicating up to 3 characters will be described.
			_("Up to 3 characters"),
			# Translators: A choice indicating up to 4 characters will be described.
			_("Up to 4 characters"),
			# Translators: A choice indicating all characters will be described.
			_("All characters"),
		],
	)
	self.imeDescriptionModeChoice.SetSelection(config.conf[CONF_SECTION]["candidateCharacterDescription"])
	self.imeReportThresholdChoice = helper.addLabeledControl(
		_(
			# Translators: The label for a choice in input composition settings
			# configuring whether the candidate name is reported before character descriptions.
			"Report candidate before description",
		),
		wx.Choice,
		choices=[
			# Translators: A choice indicating candidate name is reported for 1 char or more.
			_("For 1 character or more"),
			# Translators: A choice indicating candidate name is reported for 2 chars or more.
			_("For 2 characters or more"),
			# Translators: A choice indicating candidate name is reported for 3 chars or more.
			_("For 3 characters or more"),
			# Translators: A choice indicating candidate name is reported for 4 chars or more.
			_("For 4 characters or more"),
			# Translators: A choice indicating candidate name is reported for 5 chars or more.
			_("For 5 characters or more"),
			# Translators: A choice indicating candidate name is reported for 6 chars or more.
			_("For 6 characters or more"),
			# Translators: A choice indicating candidate name is never reported before description.
			_("Never"),
		],
	)
	self.imeReportThresholdChoice.SetSelection(config.conf[CONF_SECTION]["reportCandidateBeforeDescription"])
	self.imeSelectKeyChoice = helper.addLabeledControl(
		_(
			# Translators: The label for a choice in input composition settings
			# configuring the shortcut for selecting a candidate character.
			"Select candidate character shortcut",
		),
		wx.Choice,
		choices=[
			# Translators: A choice indicating no shortcut is assigned.
			_("None"),
			# Translators: A choice indicating left/right brackets are used as shortcuts.
			_("[ / ]"),
			# Translators: A choice indicating comma/period are used as shortcuts.
			_(", / ."),
			# Translators: A choice indicating PageUp/PageDown are used as shortcuts.
			_("PageUp / PageDown"),
		],
	)
	self.imeSelectKeyChoice.SetSelection(config.conf[CONF_SECTION]["selectedLeftOrRight"])
	self.imeNavigateKeyChoice = helper.addLabeledControl(
		_(
			# Translators: The label for a choice in input composition settings
			# configuring the shortcut for navigating to previous/next candidate.
			"Navigate candidate shortcut",
		),
		wx.Choice,
		choices=[
			"NVDA+S / NVDA+F",
			"NVDA+J / NVDA+L",
			"NVDA+F / NVDA+J",
		],
	)
	self.imeNavigateKeyChoice.SetSelection(config.conf[CONF_SECTION]["navigateKeys"])
	self.imeSogouArrowNavigationCheckBox = helper.addItem(
		wx.CheckBox(
			self,
			label=_(
				# Translators: Use the vertical arrows to move one candidate at a time in a horizontal list.
				"Use Up and Down to move between candidates in Sogou Pinyin (horizontal layout)",
			),
		),
	)
	self.imeSogouArrowNavigationCheckBox.SetValue(useSogouArrows())
	self.imeSogouPreviousPageEndCheckBox = helper.addItem(
		wx.CheckBox(
			self,
			label=_(
				# Translators: When moving back from the first candidate, select the last item on the previous page.
				"Select the last candidate when moving back a page in Sogou Pinyin (single row)",
			),
		),
	)
	self.imeSogouPreviousPageEndCheckBox.SetValue(useSogouPreviousPageEnd())
	self.imeSpellEnglishCheckBox = helper.addItem(
		wx.CheckBox(
			self,
			label=_(
				# Translators: The label for a checkbox in input composition settings
				# to spell out English word candidates character by character.
				"Spell out English word candidates",
			),
		),
	)
	self.imeSpellEnglishCheckBox.SetValue(config.conf[CONF_SECTION]["spellEnglishCandidates"])
	self.imeReportCompChangesCheckBox = helper.addItem(
		wx.CheckBox(
			self,
			label=_(
				# Translators: The label for a checkbox in input composition settings
				# to report composition string changes during typing.
				"Report composition string changes",
			),
		),
	)
	self.imeReportCompChangesCheckBox.SetValue(config.conf[CONF_SECTION]["reportCompositionStringChanges"])


def _onSave(self) -> None:
	"""Replacement onSave for InputCompositionPanel."""
	config.conf[CONF_SECTION]["autoReportAllCandidates"] = self.imeAutoReportCheckBox.IsChecked()
	config.conf[CONF_SECTION]["candidateCharacterDescription"] = self.imeDescriptionModeChoice.GetSelection()
	config.conf[CONF_SECTION]["reportCandidateBeforeDescription"] = (
		self.imeReportThresholdChoice.GetSelection()
	)
	config.conf[CONF_SECTION]["selectedLeftOrRight"] = self.imeSelectKeyChoice.GetSelection()
	config.conf[CONF_SECTION]["navigateKeys"] = self.imeNavigateKeyChoice.GetSelection()
	config.conf[CONF_SECTION]["sogouArrowNavigation"] = self.imeSogouArrowNavigationCheckBox.IsChecked()
	config.conf[CONF_SECTION]["sogouPreviousPageEnd"] = self.imeSogouPreviousPageEndCheckBox.IsChecked()
	config.conf[CONF_SECTION]["spellEnglishCandidates"] = self.imeSpellEnglishCheckBox.IsChecked()
	config.conf[CONF_SECTION]["reportCompositionStringChanges"] = (
		self.imeReportCompChangesCheckBox.IsChecked()
	)
	for cb in _saveCallbacks:
		cb()


_saveCallbacks: list[Callable[[], None]] = []
_original_makeSettings = None
_original_onSave = None


def registerSaveCallback(callback: Callable[[], None]) -> None:
	"""Register a callback to be invoked after settings are saved."""
	if callback not in _saveCallbacks:
		_saveCallbacks.append(callback)


def unregisterSaveCallback(callback: Callable[[], None]) -> None:
	"""Unregister a previously registered save callback."""
	if callback in _saveCallbacks:
		_saveCallbacks.remove(callback)


def installSettingsPanel() -> None:
	"""Monkey-patch NVDA's InputCompositionPanel with our custom settings."""
	global _original_makeSettings, _original_onSave
	_original_makeSettings = gui.settingsDialogs.InputCompositionPanel.makeSettings
	_original_onSave = gui.settingsDialogs.InputCompositionPanel.onSave
	gui.settingsDialogs.InputCompositionPanel.makeSettings = _makeSettings
	gui.settingsDialogs.InputCompositionPanel.onSave = _onSave


def restoreSettingsPanel() -> None:
	"""Restore the original InputCompositionPanel methods."""
	global _original_makeSettings, _original_onSave
	if _original_makeSettings:
		gui.settingsDialogs.InputCompositionPanel.makeSettings = _original_makeSettings
		_original_makeSettings = None
	if _original_onSave:
		gui.settingsDialogs.InputCompositionPanel.onSave = _original_onSave
		_original_onSave = None


def buildGestureMap() -> dict[str, str]:
	"""Build the gesture map based on current selectKeyMode setting."""
	gestures: dict[str, str] = {
		"kb:upArrow": "pressKey",
		"kb:downArrow": "pressKey",
		"kb:leftArrow": "pressKey",
		"kb:rightArrow": "pressKey",
		"kb:escape": "pressKey",
	}
	navMode = getNavigateKeyMode()
	if navMode == NavigateKeyMode.NVDA_S_F:
		gestures["kb:nvda+s"] = "pressKeyUp"
		gestures["kb:nvda+f"] = "pressKeyDown"
	elif navMode == NavigateKeyMode.NVDA_J_L:
		gestures["kb:nvda+j"] = "pressKeyUp"
		gestures["kb:nvda+l"] = "pressKeyDown"
	elif navMode == NavigateKeyMode.NVDA_F_J:
		gestures["kb:nvda+f"] = "pressKeyUp"
		gestures["kb:nvda+j"] = "pressKeyDown"
	mode = getSelectKeyMode()
	if mode == SelectKeyMode.BRACKETS:
		gestures["kb:["] = "selectLeft"
		gestures["kb:]"] = "selectRight"
	elif mode == SelectKeyMode.COMMA_PERIOD:
		gestures["kb:,"] = "selectLeft"
		gestures["kb:."] = "selectRight"
	elif mode == SelectKeyMode.PAGE_UPDOWN:
		gestures["kb:pageUp"] = "selectLeft"
		gestures["kb:pageDown"] = "selectRight"
	for keyboardKey in range(1, 10):
		gestures[f"kb:{keyboardKey}"] = "pressKey"
	return gestures
