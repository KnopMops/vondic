'use client'

import { useEffect, useState } from 'react'

/** Настройки уведомлений на этом устройстве (Настройки → Уведомления). */
export interface NotificationPrefs {
	/** Системные уведомления браузера, когда вкладка не активна */
	alerts: boolean
	/** Звук уведомлений и новых сообщений */
	sounds: boolean
	/** Уведомление о входящем звонке */
	incomingCall: boolean
	/** Громкость звука сообщений, 0–100 */
	messageVolume: number
	/** Громкость рингтона, 0–100 */
	ringtoneVolume: number
}

const STORAGE_KEY = 'vondic_notification_prefs'
const CHANGE_EVENT = 'vondic-notification-prefs'

export const DEFAULT_NOTIFICATION_PREFS: NotificationPrefs = {
	alerts: true,
	sounds: true,
	incomingCall: true,
	messageVolume: 50,
	ringtoneVolume: 70,
}

export function getNotificationPrefs(): NotificationPrefs {
	if (typeof window === 'undefined') return DEFAULT_NOTIFICATION_PREFS
	try {
		const raw = localStorage.getItem(STORAGE_KEY)
		return raw ? { ...DEFAULT_NOTIFICATION_PREFS, ...JSON.parse(raw) } : DEFAULT_NOTIFICATION_PREFS
	} catch {
		return DEFAULT_NOTIFICATION_PREFS
	}
}

export function setNotificationPrefs(patch: Partial<NotificationPrefs>): NotificationPrefs {
	const next = { ...getNotificationPrefs(), ...patch }
	try {
		localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
	} catch {
		void 0
	}
	window.dispatchEvent(new CustomEvent(CHANGE_EVENT))
	return next
}

export function useNotificationPrefs(): [NotificationPrefs, (patch: Partial<NotificationPrefs>) => void] {
	const [prefs, setPrefs] = useState<NotificationPrefs>(DEFAULT_NOTIFICATION_PREFS)

	useEffect(() => {
		const sync = () => setPrefs(getNotificationPrefs())
		sync()
		window.addEventListener(CHANGE_EVENT, sync)
		window.addEventListener('storage', sync)
		return () => {
			window.removeEventListener(CHANGE_EVENT, sync)
			window.removeEventListener('storage', sync)
		}
	}, [])

	return [prefs, patch => setPrefs(setNotificationPrefs(patch))]
}
