'use client'

import { authService, type DeviceSession } from '@/lib/api/auth.service'
import { useAuth } from '@/lib/AuthContext'
import { useToast } from '@/lib/ToastContext'
import { AnimatePresence, motion } from 'framer-motion'
import { useCallback, useEffect, useState } from 'react'
import { FiGlobe, FiMonitor, FiRefreshCw, FiSmartphone } from 'react-icons/fi'

const DEVICE_TYPE_LABELS: Record<string, string> = {
	web: 'Браузер',
	mobile: 'Мобильное приложение',
	desktop: 'Приложение для компьютера',
}

function DeviceIcon({ type }: { type: string }) {
	const className = 'h-5 w-5'
	if (type === 'mobile') return <FiSmartphone className={className} />
	if (type === 'desktop') return <FiMonitor className={className} />
	return <FiGlobe className={className} />
}

function sessionTitle(session: DeviceSession): string {
	if (session.device_name) return session.device_name
	const parts = [session.browser, session.os].filter(Boolean)
	if (parts.length) return parts.join(' · ')
	return DEVICE_TYPE_LABELS[session.device_type] || 'Устройство'
}

// Бэкенд отдаёт UTC без суффикса зоны.
function parseUtc(value: string | null): Date | null {
	if (!value) return null
	const date = new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : `${value}Z`)
	return Number.isNaN(date.getTime()) ? null : date
}

function formatActivity(value: string | null): string {
	const date = parseUtc(value)
	if (!date) return '—'
	const diffSec = Math.round((Date.now() - date.getTime()) / 1000)
	if (diffSec < 120) return 'в сети'
	if (diffSec < 3600) return `${Math.floor(diffSec / 60)} мин назад`
	if (diffSec < 86400) return `${Math.floor(diffSec / 3600)} ч назад`
	return date.toLocaleString('ru-RU', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })
}

function formatDate(value: string | null): string {
	const date = parseUtc(value)
	return date ? date.toLocaleString('ru-RU') : '—'
}

export default function DeviceSessions() {
	const { logout } = useAuth()
	const { showToast } = useToast()
	const [sessions, setSessions] = useState<DeviceSession[]>([])
	const [loading, setLoading] = useState(true)
	const [terminatingIds, setTerminatingIds] = useState<string[]>([])
	const [terminatingOthers, setTerminatingOthers] = useState(false)
	const [confirmOthers, setConfirmOthers] = useState(false)

	const load = useCallback(async () => {
		setLoading(true)
		try {
			const data = await authService.getDeviceSessions()
			setSessions(Array.isArray(data.sessions) ? data.sessions : [])
		} catch (e: any) {
			showToast(e?.message || 'Не удалось получить список устройств', 'error')
		} finally {
			setLoading(false)
		}
	}, [showToast])

	useEffect(() => {
		load()
	}, [load])

	const terminate = async (session: DeviceSession) => {
		if (session.is_current) {
			logout()
			return
		}
		setTerminatingIds(prev => [...prev, session.id])
		try {
			await authService.terminateDeviceSession(session.id)
			setSessions(prev => prev.filter(item => item.id !== session.id))
			showToast('Сеанс завершён', 'success')
		} catch (e: any) {
			showToast(e?.message || 'Не удалось завершить сеанс', 'error')
		} finally {
			setTerminatingIds(prev => prev.filter(id => id !== session.id))
		}
	}

	const terminateOthers = async () => {
		setConfirmOthers(false)
		setTerminatingOthers(true)
		try {
			const res = await authService.terminateOtherDeviceSessions()
			setSessions(prev => prev.filter(item => item.is_current))
			showToast(
				res.terminated ? `Завершено сеансов: ${res.terminated}` : 'Других сеансов нет',
				'success',
			)
		} catch (e: any) {
			showToast(e?.message || 'Не удалось завершить другие сеансы', 'error')
		} finally {
			setTerminatingOthers(false)
		}
	}

	const otherCount = sessions.filter(s => !s.is_current).length

	return (
		<div className='mt-4 rounded-xl border border-[#30363d] bg-[#0e1117] p-4'>
			<div className='mb-3 flex flex-wrap items-center justify-between gap-2'>
				<div>
					<p className='text-sm font-medium text-white'>
						Устройства{sessions.length ? ` · ${sessions.length}` : ''}
					</p>
					<p className='text-xs text-gray-400'>
						Все устройства, где выполнен вход в аккаунт
					</p>
				</div>
				<div className='flex items-center gap-2'>
					{confirmOthers ? (
						<>
							<span className='text-xs text-gray-300'>Выйти на {otherCount} устр.?</span>
							<button
								onClick={terminateOthers}
								className='rounded-lg border border-rose-500/40 bg-rose-500/20 px-3 py-1 text-xs text-rose-200 transition hover:bg-rose-500/30'
							>
								Да
							</button>
							<button
								onClick={() => setConfirmOthers(false)}
								className='rounded-lg border border-white/10 bg-white/5 px-3 py-1 text-xs text-gray-300 transition hover:bg-white/10'
							>
								Отмена
							</button>
						</>
					) : (
						<button
							onClick={() => setConfirmOthers(true)}
							disabled={loading || terminatingOthers || otherCount === 0}
							className='rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-1 text-xs text-rose-300 transition hover:bg-rose-500/20 disabled:opacity-40'
						>
							{terminatingOthers ? 'Завершаю...' : 'Завершить другие сеансы'}
						</button>
					)}
					<button
						onClick={load}
						disabled={loading}
						aria-label='Обновить список устройств'
						className='rounded-lg border border-white/10 bg-white/5 p-1.5 text-gray-300 transition hover:bg-white/10 disabled:opacity-60'
					>
						<FiRefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
					</button>
				</div>
			</div>

			{loading && sessions.length === 0 ? (
				<div className='text-sm text-gray-400'>Загрузка...</div>
			) : sessions.length === 0 ? (
				<div className='text-sm text-gray-400'>Активных сеансов нет</div>
			) : (
				<div className='space-y-2'>
					<AnimatePresence initial={false}>
						{sessions.map(session => {
							const isTerminating = terminatingIds.includes(session.id)
							const activity = formatActivity(session.last_active)
							return (
								<motion.div
									layout
									key={session.id}
									initial={{ opacity: 0, y: 8 }}
									animate={{ opacity: 1, y: 0 }}
									exit={{ opacity: 0, x: -16 }}
									transition={{ duration: 0.18 }}
									className={`flex items-start gap-3 rounded-lg border p-3 ${
										session.is_current
											? 'border-emerald-500/30 bg-emerald-500/5'
											: 'border-[#30363d] bg-[#0e1117]'
									}`}
								>
									<div
										className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${
											session.is_current ? 'bg-emerald-500/15 text-emerald-300' : 'bg-white/5 text-gray-300'
										}`}
									>
										<DeviceIcon type={session.device_type} />
									</div>
									<div className='min-w-0 flex-1 space-y-1'>
										<div className='flex flex-wrap items-center gap-2'>
											<p className='truncate text-sm text-white'>{sessionTitle(session)}</p>
											{session.is_current ? (
												<span className='rounded-full bg-emerald-500/20 px-2 py-0.5 text-[11px] text-emerald-300'>
													Это устройство
												</span>
											) : (
												<span className='rounded-full bg-[#0077FF]/15 px-2 py-0.5 text-[11px] text-[#4da3ff]'>
													{DEVICE_TYPE_LABELS[session.device_type] || session.device_type}
												</span>
											)}
										</div>
										<div className='flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-gray-400'>
											<span>IP: {session.ip_address || '—'}</span>
											<span className={activity === 'в сети' ? 'text-emerald-400' : undefined}>
												{activity}
											</span>
										</div>
										<p className='text-[11px] text-gray-500'>Вход: {formatDate(session.created_at)}</p>
									</div>
									<button
										onClick={() => terminate(session)}
										disabled={isTerminating}
										className='shrink-0 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1 text-xs text-rose-200 transition hover:bg-rose-500/20 disabled:opacity-60'
									>
										{isTerminating ? 'Завершаю...' : session.is_current ? 'Выйти' : 'Завершить'}
									</button>
								</motion.div>
							)
						})}
					</AnimatePresence>
				</div>
			)}
		</div>
	)
}
