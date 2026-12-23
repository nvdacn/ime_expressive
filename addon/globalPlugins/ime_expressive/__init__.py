# -*- coding: UTF-8 -*-
# A part of NonVisual Desktop Access (NVDA)
# Copyright (C) 2022-2026 NVDA Chinese Community Contributors
# This file is covered by the GNU General Public License.
# See the file COPYING for more details.

"""IME Expressive — Enhanced Chinese IME speech feedback for NVDA.

Provides character-by-character descriptions for IME candidates,
modern IME (Windows 11 UIA) support, and customizable speech behavior.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from time import monotonic
from typing import Any

import api
import addonHandler
import brailleInput
import characterProcessing
from comtypes import COMError
import config
import controlTypes
import eventHandler
import globalPluginHandler
import inputCore
import NVDAHelper
import queueHandler
import speech
import textInfos
import winUser
import wx
from keyboardHandler import KeyboardInputGesture
from logHandler import log
from NVDAObjects import NVDAObject
from NVDAObjects.behaviors import CandidateItem
from NVDAObjects.UIA import UIA

from . import settings
from .describer import CandidateDescriber
from .provider import ImeStateManager
from .uiaHelper import InputSwitchItem, ModernImeHelper

addonHandler.initTranslation()

# Virtual key codes used in script_pressKey
VK_ESCAPE = 27
VK_LEFT = 37
VK_UP = 38
VK_DOWN = 40
VK_1 = 49
VK_9 = 57
# LCID for Simplified Chinese (used to detect Chinese IME active)
LCID_CHINESE_SIMPLIFIED = 2052


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	"""Enhanced Chinese IME feedback for NVDA.

	Intercepts IME callbacks from NVDAHelper and UIA events to provide
	character-by-character descriptions matching Chinese user habits.
	"""

	_MUTE_TRANSITION_TIMEOUT_MS = 150
	_SOGOU_PAGE_TIMEOUT = 0.35

	def __init__(self):
		super().__init__()
		settings.initConfig()
		settings.installSettingsPanel()
		self._originalHooks: dict[str, Any] = {}
		self._describer = CandidateDescriber(
			settings.getDescriptionMode(),
			settings.getReportThreshold(),
		)
		self._state = ImeStateManager()
		self._sogouFocus: NVDAObject | None = None
		self._reportedProfileError = False
		self._pendingPreviousPage: tuple[int | None, str, float] | None = None
		self._uia = ModernImeHelper()
		self._shouldMuteReturnTransition: bool = False
		self._currentCompositionString: str = ""
		self._lastAutoReportCandidatesString: str = ""
		self._lastNonTrackedInputTime: int | None = None
		self._lastInputToken: int | None = None
		self._nextInputToken: int = 0
		self._muteTransitionTimer: wx.CallLater | None = None
		self._speakPuncTimer: wx.CallLater | None = None
		self._entryGestures: dict[str, str] = settings.buildGestureMap()
		self._installHooks()
		inputCore.decide_executeGesture.register(self._onDecideExecuteGesture)
		settings.registerSaveCallback(self._onSettingsSaved)

	def chooseNVDAObjectOverlayClasses(self, obj: NVDAObject, clsList: list[type[NVDAObject]]) -> None:
		if (
			isinstance(obj, UIA)
			and obj.role == controlTypes.Role.LISTITEM
			and obj.UIAElement.cachedClassName == "ModeTile"
		):
			root = winUser.getAncestor(obj.windowHandle, winUser.GA_ROOT)
			if winUser.getClassName(root) == "Shell_InputSwitchTopLevelWindow":
				clsList.insert(0, InputSwitchItem)

	def _installHooks(self) -> None:
		"""Monkey-patch NVDAHelper and CandidateItem methods."""
		self._originalHooks["CandidateItem.getFormattedCandidateName"] = (
			CandidateItem.getFormattedCandidateName
		)
		self._originalHooks["CandidateItem.getFormattedCandidateDescription"] = (
			CandidateItem.getFormattedCandidateDescription
		)
		self._originalHooks["CandidateItem.reportFocus"] = CandidateItem.reportFocus
		self._originalHooks["NVDAHelper.handleInputCandidateListUpdate"] = (
			NVDAHelper.handleInputCandidateListUpdate
		)
		self._originalHooks["NVDAHelper.handleInputCompositionStart"] = NVDAHelper.handleInputCompositionStart
		self._originalHooks["NVDAHelper.handleInputCompositionEnd"] = NVDAHelper.handleInputCompositionEnd
		self._originalHooks["NVDAHelper.handleInputConversionModeUpdate"] = (
			NVDAHelper.handleInputConversionModeUpdate
		)
		CandidateItem.getFormattedCandidateName = self._noopFormatter
		CandidateItem.getFormattedCandidateDescription = self._noopDescFormatter
		CandidateItem.reportFocus = self._noopReportFocus
		NVDAHelper.handleInputCandidateListUpdate = self.handleInputCandidateListUpdate
		NVDAHelper.handleInputCompositionStart = self.handleInputCompositionStart
		NVDAHelper.handleInputCompositionEnd = self.handleInputCompositionEnd
		NVDAHelper.handleInputConversionModeUpdate = self.handleInputConversionModeUpdate

	def terminate(self) -> None:
		self._stopTimers()
		CandidateItem.getFormattedCandidateName = self._originalHooks.get(
			"CandidateItem.getFormattedCandidateName",
			CandidateItem.getFormattedCandidateName,
		)
		CandidateItem.getFormattedCandidateDescription = self._originalHooks.get(
			"CandidateItem.getFormattedCandidateDescription",
			CandidateItem.getFormattedCandidateDescription,
		)
		CandidateItem.reportFocus = self._originalHooks.get(
			"CandidateItem.reportFocus",
			CandidateItem.reportFocus,
		)
		NVDAHelper.handleInputCandidateListUpdate = self._originalHooks.get(
			"NVDAHelper.handleInputCandidateListUpdate",
			NVDAHelper.handleInputCandidateListUpdate,
		)
		NVDAHelper.handleInputCompositionStart = self._originalHooks.get(
			"NVDAHelper.handleInputCompositionStart",
			NVDAHelper.handleInputCompositionStart,
		)
		NVDAHelper.handleInputCompositionEnd = self._originalHooks.get(
			"NVDAHelper.handleInputCompositionEnd",
			NVDAHelper.handleInputCompositionEnd,
		)
		NVDAHelper.handleInputConversionModeUpdate = self._originalHooks.get(
			"NVDAHelper.handleInputConversionModeUpdate",
			NVDAHelper.handleInputConversionModeUpdate,
		)
		inputCore.decide_executeGesture.unregister(self._onDecideExecuteGesture)
		settings.unregisterSaveCallback(self._onSettingsSaved)
		settings.restoreSettingsPanel()
		super().terminate()

	def _noopFormatter(self, number: int, candidate: str) -> str:
		return ""

	def _noopDescFormatter(self, candidate: str) -> str:
		return ""

	def _noopReportFocus(self) -> None:
		pass

	def _onSettingsSaved(self) -> None:
		self._resetSogou()
		self._entryGestures = settings.buildGestureMap()

	def _onDecideExecuteGesture(self, gesture: inputCore.InputGesture) -> bool:
		if gesture.isModifier:
			return True
		self._nextInputToken += 1
		self._lastInputToken = self._nextInputToken
		return True

	def _refreshNonTrackedDedupBoundary(self) -> None:
		if self._currentCompositionString or self._state.isMicrosoftPinyin:
			return
		currentInputToken = self._lastInputToken
		if currentInputToken is None or currentInputToken == self._lastNonTrackedInputTime:
			return
		self._lastNonTrackedInputTime = currentInputToken
		self._state.lastCandidatesString = ""

	def _isModernMicrosoftPinyinSessionActive(self) -> bool:
		"""Return True only for the modern Microsoft IME UIA path on Win11."""
		return self._state.isMicrosoftPinyin and not self._state.isImeSessionFinished

	def _shouldSuppressTypedEcho(self, ch: str) -> bool:
		# Raw ASCII typedCharacter leakage is a modern Microsoft Pinyin quirk.
		# Do not treat it as a global Chinese IME behavior.
		if not self._isModernMicrosoftPinyinSessionActive():
			return False
		# Suppress only raw ASCII keystrokes that commonly leak through as pinyin /
		# typing echo during composition. Do not suppress committed CJK text.
		return ch.isascii() and (ch.isalpha() or ch in (" ", "'", "\b"))

	def _isModernMicrosoftPinyinTypedCharacterTarget(self, obj: NVDAObject, ch: str) -> bool:
		if not isinstance(obj, UIA):
			return False
		if self._uia.isModernImeProcess(obj):
			return True
		if not self._isModernMicrosoftPinyinSessionActive():
			return False
		if not ch.isascii():
			return False
		# Stale candidate UIA objects can lose enough state that process detection
		# fails, while still arriving as typedCharacter targets. Keep this fallback
		# scoped to an already-active modern Microsoft Pinyin session.
		return type(obj).__name__ in {"ListItem", "List"}

	def _tryRedirectTypedCharacterToRealFocus(self, obj: NVDAObject, ch: str) -> bool:
		if not self._isModernMicrosoftPinyinTypedCharacterTarget(obj, ch):
			return False
		try:
			realFocus = api.getDesktopObject().objectWithFocus()
		except Exception:
			return False
		if not realFocus or realFocus == obj:
			return False
		if self._isModernMicrosoftPinyinTypedCharacterTarget(realFocus, ch):
			return False
		eventHandler.executeEvent("typedCharacter", realFocus, ch=ch)
		return True

	def event_typedCharacter(self, obj: NVDAObject, nextHandler: Callable[[], None], ch: str) -> None:
		if self._tryRedirectTypedCharacterToRealFocus(obj, ch):
			return
		if self._shouldSuppressTypedEcho(ch):
			return
		try:
			nextHandler()
		except COMError:
			if self._isModernMicrosoftPinyinTypedCharacterTarget(obj, ch):
				log.debugWarning(
					"IME_EXP: Suppressed COMError in typedCharacter for unavailable IME UIA object",
					exc_info=True,
				)
				return
			raise

	def event_foreground(self, obj: NVDAObject, nextHandler: Callable[[], None]) -> None:
		# Focus noise suppression is specific to the Win11 Microsoft Pinyin
		# TextInputHost candidate window lifecycle.
		if self._uia.isModernImeProcess(obj) and not self._state.isImeSessionFinished:
			return
		if self._shouldMuteReturnTransition:
			return
		if self._state.isMicrosoftPinyin and not self._state.isImeSessionFinished:
			return
		nextHandler()

	def event_focusEntered(self, obj: NVDAObject, nextHandler: Callable[[], None]) -> None:
		# Focus noise suppression is specific to the Win11 Microsoft Pinyin
		# TextInputHost candidate window lifecycle.
		if self._uia.isModernImeProcess(obj) and not self._state.isImeSessionFinished:
			return
		if self._shouldMuteReturnTransition:
			return
		try:
			nextHandler()
		except TypeError:
			log.debug("IME_EXP: Suppressed TypeError in focusEntered (UIA element not ready)", exc_info=True)

	def event_gainFocus(self, obj: NVDAObject, nextHandler: Callable[[], None]) -> None:
		if self._sogouFocus is not None and obj is not self._sogouFocus:
			self._resetSogou()
		# Focus noise suppression is specific to the Win11 Microsoft Pinyin
		# TextInputHost candidate window lifecycle.
		if self._uia.isModernImeProcess(obj) and not self._state.isImeSessionFinished:
			return
		if self._shouldMuteReturnTransition:
			return
		if self._uia.isMicrosoftPinyinFromUia and isinstance(obj, UIA):
			self._uia.isMicrosoftPinyinFromUia = False
		else:
			nextHandler()

	def event_UIA_window_windowOpen(self, obj: NVDAObject, nextHandler: Callable[[], None]) -> None:
		if self._uia.isImeCandidateWindow(obj):
			self._state.isMicrosoftPinyin = True
			self._state.startSession()
			try:
				firstChild = obj.firstChild
				if firstChild and firstChild.firstChild:
					self._uia.cacheWindow(obj)
					result = self._uia.findCandidateTarget()
					if result:
						target, candidateText = result
						self._uia.isMicrosoftPinyinFromUia = True
						self._state.isMicrosoftPinyin = True
						self.handleInputCandidateListUpdate(candidateText, 0, "ms")
						self._setNavigatorObject(target)
			except Exception:
				log.debugWarning("IME_EXP: Error processing modern IME window", exc_info=True)
			return
		try:
			nextHandler()
		except TypeError:
			log.debugWarning(
				"IME_EXP: Suppressed TypeError in windowOpen (UIA element not ready)",
				exc_info=True,
			)

	def event_UIA_elementSelected(self, obj: NVDAObject, nextHandler: Callable[[], None]) -> None:
		if self._uia.isModernImeProcess(obj):
			try:
				if isinstance(obj, CandidateItem):
					firstChild = obj.firstChild
					lastChild = obj.lastChild
					if firstChild and lastChild:
						candidateNumber = int(firstChild.name)
						if candidateNumber < 1:
							log.debug(
								f"IME_EXP: Ignoring invalid modern IME candidate number: {candidateNumber}",
							)
						else:
							candidateText = lastChild.name or ""
							if candidateText:
								self._uia.isMicrosoftPinyinFromUia = True
								self._state.isMicrosoftPinyin = True
								self.handleInputCandidateListUpdate(candidateText, candidateNumber - 1, "ms")
								self._setNavigatorObject(obj)
								return
			except (TypeError, ValueError):
				log.debugWarning("IME_EXP: Failed to parse modern IME selected candidate", exc_info=True)
			except Exception:
				log.debugWarning("IME_EXP: Error processing modern IME selected candidate", exc_info=True)
		try:
			nextHandler()
		except TypeError:
			log.debugWarning(
				"IME_EXP: Suppressed TypeError in elementSelected (UIA element not ready)",
				exc_info=True,
			)

	def event_nameChange(self, obj: NVDAObject, nextHandler: Callable[[], None]) -> None:
		try:
			if (
				self._state.isMicrosoftPinyin
				and obj.role == controlTypes.Role.STATICTEXT
				and obj.windowClassName == "Windows.UI.Core.CoreWindow"
				and isinstance(obj.parent, CandidateItem)
			):
				previous = obj.previous
				if previous and previous.name:
					candidateName = obj.name or ""
					if candidateName:
						self._state.recordCandidateSelection(int(previous.name), candidateName)
						return
		except (TypeError, ValueError):
			log.debugWarning("IME_EXP: Failed to parse modern IME candidate name change", exc_info=True)
		except Exception:
			log.debugWarning("IME_EXP: Error recording modern IME candidate name change", exc_info=True)
		try:
			nextHandler()
		except TypeError:
			log.debugWarning(
				"IME_EXP: Suppressed TypeError in nameChange (UIA element not ready)",
				exc_info=True,
			)

	@property
	def _inputConversionModeMessages(self) -> dict[int, tuple[str, str]]:
		return {
			1: (
				# Translators: The message spoken when IME switches to Chinese input mode.
				_("Chinese"),
				# Translators: The message spoken when IME switches to English input mode.
				_("English"),
			),
			8: (
				# Translators: The message spoken when IME switches to full-width character mode.
				_("Full shape"),
				# Translators: The message spoken when IME switches to half-width character mode.
				_("Half shape"),
			),
			1024: (
				# Translators: The message spoken when IME switches to Chinese punctuation mode.
				_("Chinese punctuation"),
				# Translators: The message spoken when IME switches to English punctuation mode.
				_("English punctuation"),
			),
		}

	def handleInputConversionModeUpdate(self, oldFlags: int, newFlags: int, lcid: int) -> None:
		self._clearIme()
		for flag, msgs in self._inputConversionModeMessages.items():
			newOn = bool(newFlags & flag)
			oldOn = bool(oldFlags & flag)
			if newOn != oldOn:
				self._speakCharacter(msgs[0] if newOn else msgs[1], cancelFirst=False)
				break

	def _resetSogou(self) -> None:
		self._sogouFocus = None
		self._pendingPreviousPage = None

	def _activeSogouProfile(self) -> bool:
		# Import lazily so a TSF failure cannot disable the rest of the add-on.
		try:
			from . import sogouProfile

			return sogouProfile.isActive()
		except Exception:
			if not self._reportedProfileError:
				self._reportedProfileError = True
				log.debugWarning("IME_EXP: Sogou profile lookup failed", exc_info=True)
			return False

	def _useSogouNavigation(self, inputMethod: str) -> bool:
		if not (settings.useSogouArrows() or settings.useSogouPreviousPageEnd()):
			return False
		if self._state.isMicrosoftPinyin:
			return False
		if inputMethod:
			# An explicit IME (including "ms") takes precedence over a cached layout.
			method = inputMethod.replace("\\", "/").rsplit("/", 1)[-1].casefold()
			return method in ("sogoupy.ime", "sogoutsf.ime")
		layout = (NVDAHelper.lastLayoutString or "").casefold().replace(" ", "")
		if not layout or all(ch in "0123456789abcdef" for ch in layout.removeprefix("0x")):
			# At startup a numeric keyboard layout can be shared by multiple IMEs.
			# Only a positive TSF profile match can identify Sogou in that case.
			return self._activeSogouProfile()
		return "搜狗拼音" in layout or "sogoupinyin" in layout or "sogoupy" in layout

	def _navigateSogou(self, key: int) -> bool:
		"""Handle candidate gestures only in the edit control that reported the list."""
		if (
			self._sogouFocus is None
			or self._sogouFocus is not api.getFocusObject()
			or self._state.isImeSessionFinished
			or not self._state.lastCandidatesString
			or self._state.lastLayoutString != NVDAHelper.lastLayoutString
		):
			return False
		self._pendingPreviousPage = None
		if key in (VK_UP, VK_DOWN) and not settings.useSogouArrows():
			return False
		if key == VK_DOWN:
			KeyboardInputGesture.fromName("rightArrow").send()
		elif (
			key in (VK_LEFT, VK_UP)
			and settings.useSogouPreviousPageEnd()
			and self._state.selectedCandidateIndex == 0
		):
			# PageUp leaves the composition caret alone at the beginning of page one.
			# Wait for confirmation of a page change before sending End.
			self._pendingPreviousPage = (self._lastInputToken, self._state.lastCandidatesString, monotonic())
			KeyboardInputGesture.fromName("pageUp").send()
		elif key == VK_UP:
			KeyboardInputGesture.fromName("leftArrow").send()
		else:
			return False
		return True

	def _finishSogouPageChange(self, candidates: str, index: int) -> bool:
		"""Skip speech only for the intermediate first item of a confirmed reverse page turn."""
		focus = api.getFocusObject()
		if self._sogouFocus is not focus:
			self._pendingPreviousPage = None
			self._sogouFocus = focus
		if self._pendingPreviousPage is None:
			return False
		token, oldPage, started = self._pendingPreviousPage
		if focus is None or token != self._lastInputToken or monotonic() - started > self._SOGOU_PAGE_TIMEOUT:
			self._pendingPreviousPage = None
			return False
		if candidates == oldPage:
			if index != 0:
				self._pendingPreviousPage = None
			return False
		self._pendingPreviousPage = None
		if index != 0 or "\n" not in candidates.rstrip("\n"):
			return False
		KeyboardInputGesture.fromName("end").send()
		return True

	def handleInputCandidateListUpdate(
		self,
		candidatesString: str,
		selectionIndex: int,
		inputMethod: str,
	) -> None:
		self._describer.descriptionMode = settings.getDescriptionMode()
		self._describer.reportThreshold = settings.getReportThreshold()
		if NVDAHelper.lastLayoutString != self._state.lastLayoutString:
			if self._sogouFocus is not None:
				# A new layout can report an identical page and index.
				self._state.lastCandidatesString = ""
			self._resetSogou()
			self._state.lastLayoutString = NVDAHelper.lastLayoutString
		self._refreshNonTrackedDedupBoundary()
		update = self._state.processCandidateUpdate(
			candidatesString,
			selectionIndex,
			self._currentCompositionString,
			inputMethod,
		)
		# Even a duplicate or closing notification can invalidate the previous IME.
		if update is None:
			if self._sogouFocus is not None and (
				not candidatesString
				or selectionIndex < 0
				or (inputMethod and not self._useSogouNavigation(inputMethod))
			):
				self._resetSogou()
			return

		candidate = update.candidate
		pageChanged = candidatesString != self._lastAutoReportCandidatesString
		self._lastAutoReportCandidatesString = candidatesString
		if selectionIndex < 0 or not self._useSogouNavigation(inputMethod):
			self._resetSogou()
		elif self._finishSogouPageChange(candidatesString, selectionIndex):
			return
		if settings.isAutoReportAllCandidates() and update.isMultiCandidate and pageChanged:
			self.bindGestures(self._entryGestures)
			msg = self._describer.formatAllCandidates(candidatesString, selectionIndex)
			self._speakCharacter(msg, passthrough=False)
			return
		# Normal mode — use describer
		prefixText, descriptionText, cancelBeforeDescription = self._describer.buildSpeechParts(candidate)
		if prefixText is not None:
			self.bindGestures(self._entryGestures)
			self._speakCharacter(prefixText)  # cancelFirst=True by default
		if descriptionText is not None:
			self.bindGestures(self._entryGestures)
			self._speakCharacter(descriptionText, cancelFirst=cancelBeforeDescription)

	def handleInputCompositionStart(
		self,
		compositionString: str,
		selectionStart: int,
		selectionEnd: int,
		isReading: bool,
	) -> None:
		self._currentCompositionString = compositionString.strip()
		self._state.startSession()
		speech.clearTypedWordBuffer()
		try:
			result = self._uia.findCandidateTarget()
			if result:
				target, candidateText = result
				self._uia.isMicrosoftPinyinFromUia = True
				self._state.isMicrosoftPinyin = True
				self.handleInputCandidateListUpdate(candidateText, 0, "ms")
				self._setNavigatorObject(target)
		except Exception:
			log.debugWarning("IME_EXP: Error processing modern IME composition start", exc_info=True)

	def handleInputCompositionEnd(self, result: str) -> None:
		if settings.isReportCompositionStringChanges():
			action = self._state.resolveCompositionEnd(
				result,
				inputEventToken=self._lastInputToken,
			)
			if action.awaitMoreResults:
				self._clearIme()
				return
			if action.fallbackToPunc:
				self._scheduleSpeakPunc()
			elif action.textToSpeak is not None:
				self._speakCharacter(action.textToSpeak)
				# Let NVDA drop the immediate typed-character echo emitted by some IMEs
				# after the committed text has already been spoken.
				speech._suppressSpeakTypedCharacters(len(action.textToSpeak))
		wasMicrosoftPinyin = self._state.isMicrosoftPinyin
		if wasMicrosoftPinyin:
			self._beginMuteTransition()
		self._clearIme()

	def _speakCharacter(self, character: str, cancelFirst: bool = True, passthrough: bool = True) -> None:
		"""Speak a character/string with appropriate method.

		:param cancelFirst: if True, cancel current speech before speaking
		:param passthrough: if True, use speakText with symbolLevel=ALL; otherwise speakMessage
		"""
		if cancelFirst:
			speech.cancelSpeech()
		if len(character) == 1 and character.isupper():
			speech.speakTypedCharacters(character)
		else:
			if passthrough:
				speech.speakText(character, symbolLevel=characterProcessing.SymbolLevel.ALL)
			else:
				speech.speakMessage(character)

	def _scheduleSpeakPunc(self) -> None:
		if self._speakPuncTimer is not None:
			self._speakPuncTimer.Stop()
		self._speakPuncTimer = wx.CallLater(40, self._speakPunc)

	def _speakPunc(self) -> None:
		self._speakPuncTimer = None
		charInfo = api.getReviewPosition().copy()
		charInfo.expand(textInfos.UNIT_CHARACTER)
		charInfo.collapse()
		charInfo.move(textInfos.UNIT_CHARACTER, -1)
		api.setReviewPosition(charInfo)
		charInfo.expand(textInfos.UNIT_CHARACTER)
		t = charInfo.text
		if t and len(t) == 1:
			if unicodedata.category(t)[0] in "PS":
				self._speakCharacter(t)
		charInfo.collapse()
		charInfo.move(textInfos.UNIT_CHARACTER, 1)
		api.setReviewPosition(charInfo)

	def _beginMuteTransition(self) -> None:
		"""Start mute transition to suppress redundant focus/foreground events when IME closes."""
		self._shouldMuteReturnTransition = True
		if self._muteTransitionTimer is not None:
			self._muteTransitionTimer.Stop()
		self._muteTransitionTimer = wx.CallLater(
			self._MUTE_TRANSITION_TIMEOUT_MS,
			self._endMuteTransition,
		)

	def _endMuteTransition(self) -> None:
		self._shouldMuteReturnTransition = False
		self._muteTransitionTimer = None

	def _stopTimers(self) -> None:
		if self._muteTransitionTimer is not None:
			self._muteTransitionTimer.Stop()
			self._muteTransitionTimer = None
		if self._speakPuncTimer is not None:
			self._speakPuncTimer.Stop()
			self._speakPuncTimer = None

	def _clearIme(self) -> None:
		"""Reset all IME state, navigator object, and gesture bindings."""
		self._resetSogou()
		self._state.clear()
		self._currentCompositionString = ""
		self._lastAutoReportCandidatesString = ""
		self._lastNonTrackedInputTime = None
		speech.clearTypedWordBuffer()
		navObj = api.getNavigatorObject()
		if navObj and self._uia.isModernImeProcess(navObj):
			try:
				shouldRestoreNavigator = not navObj.isFocusable
			except COMError:
				log.debugWarning(
					"IME_EXP: Navigator object became unavailable while clearing IME state",
					exc_info=True,
				)
				shouldRestoreNavigator = True
			if shouldRestoreNavigator:
				self._setNavigatorObject(api.getFocusObject())
		self._uia.invalidateCache()
		self.clearGestureBindings()

	def _setNavigatorObject(self, obj: NVDAObject) -> None:
		if config.conf["reviewCursor"]["followFocus"]:
			api.setNavigatorObject(obj)

	def script_pressKey(self, gesture: KeyboardInputGesture) -> None:
		keyCode = gesture.vkCode
		if VK_1 <= keyCode <= VK_9:
			self._state.selectCandidateByIndex(int(chr(keyCode)))
		elif keyCode == VK_ESCAPE:
			self._clearIme()
		if NVDAHelper.lastLayoutString != self._state.lastLayoutString:
			self._state.lastLayoutString = NVDAHelper.lastLayoutString
			self._clearIme()
			wx.CallAfter(winUser.keybd_event, keyCode, 0, 1, 0)
			wx.CallAfter(winUser.keybd_event, keyCode, 0, 3, 0)
			return
		if keyCode in (VK_UP, VK_DOWN, VK_LEFT) and self._navigateSogou(keyCode):
			return
		if NVDAHelper.lastLanguageID == LCID_CHINESE_SIMPLIFIED:
			gesture.send()
		else:
			self._clearIme()
			wx.CallAfter(winUser.keybd_event, keyCode, 0, 1, 0)
			wx.CallAfter(winUser.keybd_event, keyCode, 0, 3, 0)

	def script_pressKeyUp(self, gesture: KeyboardInputGesture) -> None:
		if not self._navigateSogou(VK_UP):
			KeyboardInputGesture.fromName("uparrow").send()

	def script_pressKeyDown(self, gesture: KeyboardInputGesture) -> None:
		if not self._navigateSogou(VK_DOWN):
			KeyboardInputGesture.fromName("downarrow").send()

	def script_selectLeft(self, gesture: KeyboardInputGesture) -> None:
		if self._state.selectedCandidate and len(self._state.selectedCandidate) > 1:
			KeyboardInputGesture.fromName("escape").send()
			queueHandler.queueFunction(queueHandler.eventQueue, speech.cancelSpeech)
			wx.CallAfter(brailleInput.handler.sendChars, self._state.selectedCandidate[0])
			self.clearGestureBindings()

	def script_selectRight(self, gesture: KeyboardInputGesture) -> None:
		length = len(self._state.selectedCandidate)
		if self._state.selectedCandidate and length > 1:
			KeyboardInputGesture.fromName("escape").send()
			for ch in reversed(self._state.selectedCandidate):
				if unicodedata.category(ch) == "Lo":
					queueHandler.queueFunction(queueHandler.eventQueue, speech.cancelSpeech)
					wx.CallAfter(brailleInput.handler.sendChars, ch)
					break
			self.clearGestureBindings()
