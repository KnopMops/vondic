'use client'

/**
 * Системные уведомления браузера для событий, пришедших по сокету.
 *
 * Пока вкладка открыта, пользователь «онлайн» и сервер push не шлёт — поэтому,
 * когда вкладка свёрнута или не в фокусе, уведомление показывает сама страница.
 * Показ идёт через service worker: так работает и в мобильных браузерах/PWA,
 * и клик обрабатывается тем же notificationclick, что и у push.
 */

export const NOTIFICATION_PERMISSION_GRANTED_EVENT = 'vondic-notification-permission-granted'

export interface SystemNotificationData {
	url?: string
	sender_id?: string
	chat_id?: string
	type?: string
	[key: string]: unknown
}

export function isPageInBackground(): boolean {
	if (typeof document === 'undefined') return false
	return document.visibilityState === 'hidden' || !document.hasFocus()
}

export function canShowSystemNotifications(): boolean {
	return (
		typeof window !== 'undefined' &&
		'Notification' in window &&
		Notification.permission === 'granted'
	)
}

export async function requestNotificationPermission(): Promise<NotificationPermission | 'unsupported'> {
	if (typeof window === 'undefined' || !('Notification' in window)) return 'unsupported'
	if (Notification.permission !== 'default') return Notification.permission
	let result: NotificationPermission
	try {
		result = await Notification.requestPermission()
	} catch {
		result = Notification.permission
	}
	if (result === 'granted') {
		// PushRegistrar сразу оформит push-подписку браузера.
		window.dispatchEvent(new CustomEvent(NOTIFICATION_PERMISSION_GRANTED_EVENT))
	}
	return result
}

export async function showSystemNotification(
	title: string,
	body: string,
	data: SystemNotificationData = {},
	tag?: string,
): Promise<void> {
	if (!canShowSystemNotifications()) return
	const options: NotificationOptions = {
		body,
		icon: '/logo.png',
		badge: '/logo.png',
		data,
		tag,
	}
	try {
		const reg = 'serviceWorker' in navigator ? await navigator.serviceWorker.getRegistration() : undefined
		if (reg) {
			await reg.showNotification(title, options)
			return
		}
		const n = new Notification(title, options)
		n.onclick = () => {
			window.focus()
			if (data.url) window.location.href = data.url
			n.close()
		}
	} catch {
		void 0
	}
}
