# -*- coding: UTF-8 -*-
# This file is covered by the GNU General Public License.
# See the file COPYING for more details.

"""Identify Sogou Pinyin when NVDA has only a numeric keyboard layout name."""

from ctypes import POINTER, HRESULT, byref, c_ulong, c_ushort, c_void_p, c_wchar_p

from comtypes import GUID, IUnknown, STDMETHOD, CoCreateInstance


_PROFILES = GUID("{33C53A50-F456-4884-B049-85FD643ECFED}")
_SOGOU_TIP = GUID("{E7EA138E-69F8-11D7-A6EA-00065B844310}")
_SOGOU_PINYIN = GUID("{E7EA138F-69F8-11D7-A6EA-00065B844311}")
_REFGUID = POINTER(GUID)


class _InputProcessorProfiles(IUnknown):
	"""ITfInputProcessorProfiles in msctf.h, through GetActiveLanguageProfile."""

	_iid_ = GUID("{1F02B6C5-7842-4EE6-8A0B-9A24183A95CA}")
	_methods_ = [
		STDMETHOD(HRESULT, "Register", [_REFGUID]),
		STDMETHOD(HRESULT, "Unregister", [_REFGUID]),
		STDMETHOD(
			HRESULT,
			"AddLanguageProfile",
			[
				_REFGUID,
				c_ushort,
				_REFGUID,
				c_wchar_p,
				c_ulong,
				c_wchar_p,
				c_ulong,
				c_ulong,
			],
		),
		STDMETHOD(HRESULT, "RemoveLanguageProfile", [_REFGUID, c_ushort, _REFGUID]),
		STDMETHOD(HRESULT, "EnumInputProcessorInfo", [POINTER(c_void_p)]),
		STDMETHOD(HRESULT, "GetDefaultLanguageProfile", [c_ushort, _REFGUID, _REFGUID, _REFGUID]),
		STDMETHOD(HRESULT, "SetDefaultLanguageProfile", [c_ushort, _REFGUID, _REFGUID]),
		STDMETHOD(HRESULT, "ActivateLanguageProfile", [_REFGUID, c_ushort, _REFGUID]),
		STDMETHOD(HRESULT, "GetActiveLanguageProfile", [_REFGUID, POINTER(c_ushort), _REFGUID]),
	]


def isActive() -> bool:
	"""Only Sogou Pinyin's active profile qualifies. S_FALSE leaves a null GUID."""
	profiles = CoCreateInstance(_PROFILES, interface=_InputProcessorProfiles)
	language = c_ushort()
	profile = GUID()
	profiles.GetActiveLanguageProfile(byref(_SOGOU_TIP), byref(language), byref(profile))
	return language.value == 0x0804 and profile == _SOGOU_PINYIN
