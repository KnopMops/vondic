import { useAppSelector } from '@/lib/hooks'
import { Message } from '@/lib/types'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Socket } from 'socket.io-client'
import {
	backupKeyToServer,
	restoreKeyFromServer,
	beginServerKeysRestore,
	ensureBackupMaterial,
	getDeviceInfo,
	getE2eKeyIdVariants,
	lookupCachedServerKey,
	normalizeE2eKeyId,
	persistKeyLocally,
	resetE2eRestoreCache,
	resetServerKeyRestoreResults,
} from '@/lib/e2eKeySync'
import { e2ePairs } from '@/lib/e2eGlobalExchange'
import { getEncProxyClient, isEncProxyEnabled } from '@/lib/encproxy'
import {
	getCachedMessagesForChat,
	saveCachedMessages,
	saveCachedMessage,
} from '@/lib/cache/indexedDbStorage'
import {
	enforceMediaRetentionPolicy,
	networkBatcher,
} from '@/lib/traffic/trafficManager'

const hasCryptoSubtle = () =>
	typeof crypto !== 'undefined' && typeof crypto.subtle !== 'undefined'
const HISTORY_PAGE_SIZE = 30

const base64FromBytes = (bytes: Uint8Array) => {
	let binary = ''
	for (let i = 0; i < bytes.length; i++) {
		binary += String.fromCharCode(bytes[i])
	}
	return btoa(binary)
}

const bytesFromBase64 = (base64: string) => {
	const binary = atob(base64)
	const bytes = new Uint8Array(binary.length)
	for (let i = 0; i < binary.length; i++) {
		bytes[i] = binary.charCodeAt(i)
	}
	return bytes
}

const xorBlock = (a: Uint8Array, b: Uint8Array) => {
	const out = new Uint8Array(16)
	for (let i = 0; i < 16; i++) {
		out[i] = a[i] ^ b[i]
	}
	return out
}

const sBox = new Uint8Array([
	99, 124, 119, 123, 242, 107, 111, 197, 48, 1, 103, 43, 254, 215, 171, 118,
	202, 130, 201, 125, 250, 89, 71, 240, 173, 212, 162, 175, 156, 164, 114, 192,
	183, 253, 147, 38, 54, 63, 247, 204, 52, 165, 229, 241, 113, 216, 49, 21, 4,
	199, 35, 195, 24, 150, 5, 154, 7, 18, 128, 226, 235, 39, 178, 117, 9, 131, 44,
	26, 27, 110, 90, 160, 82, 59, 214, 179, 41, 227, 47, 132, 83, 209, 0, 237, 32,
	252, 177, 91, 106, 203, 190, 57, 74, 76, 88, 207, 208, 239, 170, 251, 67, 77,
	51, 133, 69, 249, 2, 127, 80, 60, 159, 168, 81, 163, 64, 143, 146, 157, 56,
	245, 188, 182, 218, 33, 16, 255, 243, 210, 205, 12, 19, 236, 95, 151, 68, 23,
	196, 167, 126, 61, 100, 93, 25, 115, 96, 129, 79, 220, 34, 42, 144, 136, 70,
	238, 184, 20, 222, 94, 11, 219, 224, 50, 58, 10, 73, 6, 36, 92, 194, 211, 172,
	98, 145, 149, 228, 121, 231, 200, 55, 109, 141, 213, 78, 169, 108, 86, 244,
	234, 101, 122, 174, 8, 186, 120, 37, 46, 28, 166, 180, 198, 232, 221, 116, 31,
	75, 189, 139, 138, 112, 62, 181, 102, 72, 3, 246, 14, 97, 53, 87, 185, 134,
	193, 29, 158, 225, 248, 152, 17, 105, 217, 142, 148, 155, 30, 135, 233, 206,
	85, 40, 223, 140, 161, 137, 13, 191, 230, 66, 104, 65, 153, 45, 15, 176, 84,
	187, 22,
])

const invSBox = new Uint8Array([
	82, 9, 106, 213, 48, 54, 165, 56, 191, 64, 163, 158, 129, 243, 215, 251, 124,
	227, 57, 130, 155, 47, 255, 135, 52, 142, 67, 68, 196, 222, 233, 203, 84, 123,
	148, 50, 166, 194, 35, 61, 238, 76, 149, 11, 66, 250, 195, 78, 8, 46, 161,
	102, 40, 217, 36, 178, 118, 91, 162, 73, 109, 139, 209, 37, 114, 248, 246,
	100, 134, 104, 152, 22, 212, 164, 92, 204, 93, 101, 182, 146, 108, 112, 72,
	80, 253, 237, 185, 218, 94, 21, 70, 87, 167, 141, 157, 132, 144, 216, 171, 0,
	140, 188, 211, 10, 247, 228, 88, 5, 184, 179, 69, 6, 208, 44, 30, 143, 202,
	63, 15, 2, 193, 175, 189, 3, 1, 19, 138, 107, 58, 145, 17, 65, 79, 103, 220,
	234, 151, 242, 207, 206, 240, 180, 230, 115, 150, 172, 116, 34, 231, 173, 53,
	133, 226, 249, 55, 232, 28, 117, 223, 110, 71, 241, 26, 113, 29, 41, 197, 137,
	111, 183, 98, 14, 170, 24, 190, 27, 252, 86, 62, 75, 198, 210, 121, 32, 154,
	219, 192, 254, 120, 205, 90, 244, 31, 221, 168, 51, 136, 7, 199, 49, 177, 18,
	16, 89, 39, 128, 236, 95, 96, 81, 127, 169, 25, 181, 74, 13, 45, 229, 122,
	159, 147, 201, 156, 239, 160, 224, 59, 77, 174, 42, 245, 176, 200, 235, 187,
	60, 131, 83, 153, 97, 23, 43, 4, 126, 186, 119, 214, 38, 225, 105, 20, 99, 85,
	33, 12, 125,
])

const rcon = new Uint8Array([
	0, 1, 2, 4, 8, 16, 32, 64, 128, 27, 54, 108, 216, 171, 77, 154,
])

const subWord = (word: Uint8Array) => {
	const out = new Uint8Array(4)
	for (let i = 0; i < 4; i++) {
		out[i] = sBox[word[i]]
	}
	return out
}

const rotWord = (word: Uint8Array) => {
	return new Uint8Array([word[1], word[2], word[3], word[0]])
}

const keyExpansion = (key: Uint8Array) => {
	const Nk = 8
	const Nb = 4
	const Nr = 14
	const w = new Uint8Array(Nb * (Nr + 1) * 4)
	for (let i = 0; i < 32; i++) {
		w[i] = key[i]
	}
	let temp = new Uint8Array(4)
	for (let i = Nk; i < Nb * (Nr + 1); i++) {
		temp = w.slice((i - 1) * 4, i * 4)
		if (i % Nk === 0) {
			temp = subWord(rotWord(temp))
			temp[0] ^= rcon[i / Nk]
		} else if (i % Nk === 4) {
			temp = subWord(temp)
		}
		for (let j = 0; j < 4; j++) {
			w[i * 4 + j] = w[(i - Nk) * 4 + j] ^ temp[j]
		}
	}
	return w
}

const addRoundKey = (state: Uint8Array, roundKey: Uint8Array) => {
	for (let i = 0; i < 16; i++) {
		state[i] ^= roundKey[i]
	}
}

const subBytes = (state: Uint8Array) => {
	for (let i = 0; i < 16; i++) {
		state[i] = sBox[state[i]]
	}
}

const invSubBytes = (state: Uint8Array) => {
	for (let i = 0; i < 16; i++) {
		state[i] = invSBox[state[i]]
	}
}

const shiftRows = (state: Uint8Array) => {
	const t = state.slice()
	state[1] = t[5]
	state[5] = t[9]
	state[9] = t[13]
	state[13] = t[1]
	state[2] = t[10]
	state[6] = t[14]
	state[10] = t[2]
	state[14] = t[6]
	state[3] = t[15]
	state[7] = t[3]
	state[11] = t[7]
	state[15] = t[11]
}

const invShiftRows = (state: Uint8Array) => {
	const t = state.slice()
	state[1] = t[13]
	state[5] = t[1]
	state[9] = t[5]
	state[13] = t[9]
	state[2] = t[10]
	state[6] = t[14]
	state[10] = t[2]
	state[14] = t[6]
	state[3] = t[7]
	state[7] = t[11]
	state[11] = t[15]
	state[15] = t[3]
}

const xtime = (x: number) => ((x << 1) ^ (x & 0x80 ? 0x1b : 0)) & 0xff

const mixColumns = (state: Uint8Array) => {
	for (let c = 0; c < 4; c++) {
		const i = c * 4
		const a0 = state[i]
		const a1 = state[i + 1]
		const a2 = state[i + 2]
		const a3 = state[i + 3]
		const t = a0 ^ a1 ^ a2 ^ a3
		const u = a0
		state[i] ^= t ^ xtime(a0 ^ a1)
		state[i + 1] ^= t ^ xtime(a1 ^ a2)
		state[i + 2] ^= t ^ xtime(a2 ^ a3)
		state[i + 3] ^= t ^ xtime(a3 ^ u)
	}
}

const mul = (a: number, b: number) => {
	let res = 0
	let aa = a
	let bb = b
	for (let i = 0; i < 8; i++) {
		if (bb & 1) res ^= aa
		const hi = aa & 0x80
		aa = (aa << 1) & 0xff
		if (hi) aa ^= 0x1b
		bb >>= 1
	}
	return res
}

const invMixColumns = (state: Uint8Array) => {
	for (let c = 0; c < 4; c++) {
		const i = c * 4
		const a0 = state[i]
		const a1 = state[i + 1]
		const a2 = state[i + 2]
		const a3 = state[i + 3]
		state[i] = mul(a0, 14) ^ mul(a1, 11) ^ mul(a2, 13) ^ mul(a3, 9)
		state[i + 1] = mul(a0, 9) ^ mul(a1, 14) ^ mul(a2, 11) ^ mul(a3, 13)
		state[i + 2] = mul(a0, 13) ^ mul(a1, 9) ^ mul(a2, 14) ^ mul(a3, 11)
		state[i + 3] = mul(a0, 11) ^ mul(a1, 13) ^ mul(a2, 9) ^ mul(a3, 14)
	}
}

const aesEncryptBlock = (block: Uint8Array, expandedKey: Uint8Array) => {
	const state = block.slice()
	addRoundKey(state, expandedKey.slice(0, 16))
	for (let round = 1; round < 14; round++) {
		subBytes(state)
		shiftRows(state)
		mixColumns(state)
		addRoundKey(state, expandedKey.slice(round * 16, round * 16 + 16))
	}
	subBytes(state)
	shiftRows(state)
	addRoundKey(state, expandedKey.slice(224, 240))
	return state
}

const aesDecryptBlock = (block: Uint8Array, expandedKey: Uint8Array) => {
	const state = block.slice()
	addRoundKey(state, expandedKey.slice(224, 240))
	for (let round = 13; round > 0; round--) {
		invShiftRows(state)
		invSubBytes(state)
		addRoundKey(state, expandedKey.slice(round * 16, round * 16 + 16))
		invMixColumns(state)
	}
	invShiftRows(state)
	invSubBytes(state)
	addRoundKey(state, expandedKey.slice(0, 16))
	return state
}

const aesIgeEncrypt = (data: Uint8Array, key: Uint8Array, iv: Uint8Array) => {
	const expanded = keyExpansion(key)
	let prevC = iv.slice(0, 16)
	let prevP = iv.slice(16, 32)
	const out = new Uint8Array(data.length)
	for (let i = 0; i < data.length; i += 16) {
		const block = data.slice(i, i + 16)
		const xored = xorBlock(block, prevC)
		const enc = aesEncryptBlock(xored, expanded)
		const cBlock = xorBlock(enc, prevP)
		out.set(cBlock, i)
		prevC = cBlock
		prevP = block
	}
	return out
}

const aesIgeDecrypt = (data: Uint8Array, key: Uint8Array, iv: Uint8Array) => {
	const expanded = keyExpansion(key)
	let prevC = iv.slice(0, 16)
	let prevP = iv.slice(16, 32)
	const out = new Uint8Array(data.length)
	for (let i = 0; i < data.length; i += 16) {
		const cBlock = data.slice(i, i + 16)
		const xored = xorBlock(cBlock, prevP)
		const dec = aesDecryptBlock(xored, expanded)
		const pBlock = xorBlock(dec, prevC)
		out.set(pBlock, i)
		prevC = cBlock
		prevP = pBlock
	}
	return out
}

const mtEncrypt = (plain: string, key: Uint8Array) => {
	const encoder = new TextEncoder()
	const bytes = encoder.encode(plain)
	const lengthBytes = new Uint8Array(4)
	const view = new DataView(lengthBytes.buffer)
	view.setUint32(0, bytes.length, false)
	const payload = new Uint8Array(4 + bytes.length)
	payload.set(lengthBytes, 0)
	payload.set(bytes, 4)
	let padLen = (16 - (payload.length % 16)) % 16
	if (padLen === 0) padLen = 16
	const padding = new Uint8Array(padLen)
	crypto.getRandomValues(padding)
	const full = new Uint8Array(payload.length + padLen)
	full.set(payload, 0)
	full.set(padding, payload.length)
	const iv = new Uint8Array(32)
	crypto.getRandomValues(iv)
	const encrypted = aesIgeEncrypt(full, key, iv)
	const out = new Uint8Array(iv.length + encrypted.length)
	out.set(iv, 0)
	out.set(encrypted, iv.length)
	return `e2e:${base64FromBytes(out)}`
}

const mtDecrypt = (ciphertext: string, key: Uint8Array): string | null => {
	if (!ciphertext.startsWith('e2e:')) return ciphertext
	const raw = bytesFromBase64(ciphertext.slice(4))
	if (raw.length < 48) return null
	const iv = raw.slice(0, 32)
	const data = raw.slice(32)
	const decrypted = aesIgeDecrypt(data, key, iv)
	if (decrypted.length < 4) return null
	const view = new DataView(
		decrypted.buffer,
		decrypted.byteOffset,
		decrypted.byteLength,
	)
	const len = view.getUint32(0, false)
	if (len <= 0 || len > 1_000_000 || 4 + len > decrypted.length) return null
	const body = decrypted.slice(4, 4 + len)
	try {
		const text = new TextDecoder('utf-8', { fatal: true }).decode(body)
		if (!text || text.startsWith('e2e:') || text.startsWith('mt:')) return null
		return text
	} catch {
		return null
	}
}

/** Превью E2E в списке чатов (несколько вариантов key_id). */
export function tryDecryptE2EPreviewWithKeyIds(
	ciphertext: string,
	keyIds: string[],
): string | null {
	if (!ciphertext || typeof ciphertext !== 'string') return null
	if (!ciphertext.startsWith('e2e:')) return ciphertext
	for (const keyId of keyIds) {
		const normalized = String(keyId || '').trim()
		if (!normalized) continue
		const stored =
			localStorage.getItem(`e2e_key_${normalized}`) ||
			sessionStorage.getItem(`e2e_key_${normalized}`)
		if (!stored) continue
		try {
			const key = bytesFromBase64(stored)
			const decrypted = mtDecrypt(ciphertext, key)
			if (decrypted !== null && decrypted.trim() !== '') return decrypted
		} catch {
			continue
		}
	}
	return null
}

/** Превью E2E в списке чатов без открытия переписки (ключ из localStorage). */
export function decryptDmPreviewText(
	selfId: string,
	peerId: string,
	text: string,
): string {
	if (!text || !text.startsWith('e2e:')) return text
	if (!selfId || !peerId) return '🔒 Зашифрованное сообщение'
	const keyIds = [
		[selfId, peerId].sort().join(':'),
		`${selfId}:${peerId}`,
		`${peerId}:${selfId}`,
	]
	const decrypted = tryDecryptE2EPreviewWithKeyIds(text, keyIds)
	return decrypted || '🔒 Зашифрованное сообщение'
}

/** Hide raw ciphertext in the UI when decryption is pending. */
export function formatE2eMessageContent(content: string | undefined | null): string {
	if (!content || typeof content !== 'string') return ''
	if (!content.startsWith('e2e:')) return content
	return '🔒 Зашифрованное сообщение'
}

export const useChat = (
	socket: Socket | null,
	currentUserId: string | undefined,
	targetUserId: string | undefined,
	channelId?: string | undefined,
	groupId?: string | undefined,
	secretChatEnabled = false,
) => {
	const { user } = useAppSelector(state => state.auth)
	const accessToken =
		user?.access_token ||
		(typeof window !== 'undefined'
			? localStorage.getItem('access_token') || undefined
			: undefined)
	const [messages, setMessages] = useState<Message[]>([])
	const activeChatKeyRef = useRef<string | null>(null)
	const [deletingMessageIds, setDeletingMessageIds] = useState<Set<string>>(
		new Set(),
	)
	const [offset, setOffset] = useState(0)
	const [hasMore, setHasMore] = useState(true)
	const [isLoading, setIsLoading] = useState(false)
	const [isTyping, setIsTyping] = useState(false)
	const typingTimeoutRef = useRef<NodeJS.Timeout | null>(null)
	const e2eKeysRef = useRef<Map<string, Uint8Array>>(new Map())
	const loadStoredKeyAttemptedRef = useRef<Set<string>>(new Set())
	const keyExchangeStartedRef = useRef<Set<string>>(new Set())
	const e2ePendingRef = useRef<
		Map<
			string,
			Array<{
				content: string
				type: 'text' | 'voice'
				attachments?: any[]
				replyToId?: string
			}>
		>
	>(new Map())
	const e2eKeyId =
		targetUserId && currentUserId
			? [currentUserId, targetUserId].sort().join(':')
			: null

	const hydrateKeysFromLocalStorage = useCallback(() => {
		if (typeof window === 'undefined') return
		for (let i = 0; i < localStorage.length; i++) {
			const storageKey = localStorage.key(i)
			if (!storageKey?.startsWith('e2e_key_')) continue
			const keyId = storageKey.slice('e2e_key_'.length)
			try {
				const stored = localStorage.getItem(storageKey)
				if (stored) {
					e2eKeysRef.current.set(keyId, bytesFromBase64(stored))
				}
			} catch {
				// ignore corrupt entries
			}
		}
	}, [])

	const aliasKeyToChat = useCallback(
		(keyBytes: Uint8Array) => {
			if (!e2eKeyId || !currentUserId || !targetUserId) return
			for (const variant of getE2eKeyIdVariants(
				currentUserId,
				targetUserId,
			)) {
				e2eKeysRef.current.set(variant, keyBytes)
			}
		},
		[e2eKeyId, currentUserId, targetUserId],
	)

	const loadStoredKey = useCallback(async () => {
		if (!e2eKeyId) return
		if (e2eKeysRef.current.has(e2eKeyId)) return

		hydrateKeysFromLocalStorage()

		if (currentUserId && targetUserId) {
			for (const variant of getE2eKeyIdVariants(
				currentUserId,
				targetUserId,
			)) {
				const fromRef = e2eKeysRef.current.get(variant)
				if (fromRef) {
					aliasKeyToChat(fromRef)
					return
				}
				const stored =
					localStorage.getItem(`e2e_key_${variant}`) ||
					sessionStorage.getItem(`e2e_key_${variant}`)
				if (stored) {
					const bytes = bytesFromBase64(stored)
					aliasKeyToChat(bytes)
					return
				}
			}
		}

		const cached = lookupCachedServerKey(e2eKeyId)
		if (cached) {
			aliasKeyToChat(cached)
			persistKeyLocally(e2eKeyId, cached)
			return
		}

		if (!accessToken || loadStoredKeyAttemptedRef.current.has(e2eKeyId)) {
			return
		}
		loadStoredKeyAttemptedRef.current.add(e2eKeyId)

		const restoredKey = await restoreKeyFromServer(
			accessToken,
			e2eKeyId,
			currentUserId,
		)
		if (restoredKey) {
			aliasKeyToChat(restoredKey)
			persistKeyLocally(e2eKeyId, restoredKey)
		}
	}, [
		e2eKeyId,
		currentUserId,
		targetUserId,
		accessToken,
		aliasKeyToChat,
		hydrateKeysFromLocalStorage,
	])

	const storeKey = useCallback(
		async (keyId: string, keyBytes: Uint8Array) => {
			if (currentUserId && targetUserId) {
				for (const variant of getE2eKeyIdVariants(
					currentUserId,
					targetUserId,
				)) {
					e2eKeysRef.current.set(variant, keyBytes)
				}
				persistKeyLocally(keyId, keyBytes)
			} else {
				e2eKeysRef.current.set(keyId, keyBytes)
				persistKeyLocally(keyId, keyBytes)
			}

			if (accessToken && currentUserId) {
				await ensureBackupMaterial(accessToken, currentUserId)
				const { deviceId, deviceName } = getDeviceInfo()
				await backupKeyToServer(
					accessToken,
					normalizeE2eKeyId(keyId),
					keyBytes,
					deviceId,
					deviceName,
					currentUserId,
					{ allowOverwrite: true },
				)
			}
		},
		[accessToken, currentUserId, targetUserId],
	)

	const deriveKey = useCallback(async (shared: ArrayBuffer, keyId: string) => {
		const encoder = new TextEncoder()
		const salt = encoder.encode(normalizeE2eKeyId(keyId))
		const combined = new Uint8Array(shared.byteLength + salt.length)
		combined.set(new Uint8Array(shared), 0)
		combined.set(salt, shared.byteLength)
		const hash = await crypto.subtle.digest('SHA-256', combined)
		return new Uint8Array(hash)
	}, [])

	const ensureKeyExchange = useCallback(async () => {
		if (!secretChatEnabled) return
		if (!socket || !targetUserId || !currentUserId || !e2eKeyId) {
			return
		}
		if (!hasCryptoSubtle()) {
			return
		}
		hydrateKeysFromLocalStorage()
		await loadStoredKey()

		let pair = e2ePairs.get(e2eKeyId)
		if (!pair) {
			pair = await crypto.subtle.generateKey(
				{ name: 'ECDH', namedCurve: 'P-256' },
				true,
				['deriveBits'],
			)
			e2ePairs.set(e2eKeyId, pair)
		}
		const publicKeyRaw = await crypto.subtle.exportKey('raw', pair.publicKey)
		socket.emit('e2e_key_exchange', {
			target_user_id: targetUserId,
			public_key: base64FromBytes(new Uint8Array(publicKeyRaw)),
			key_id: e2eKeyId,
			type: 'offer',
		})
	}, [
		socket,
		targetUserId,
		currentUserId,
		e2eKeyId,
		accessToken,
		loadStoredKey,
		hydrateKeysFromLocalStorage,
		secretChatEnabled,
	])

	const resolveMessageKeyCandidates = useCallback(
		(msg: any): string[] => {
			const candidates = new Set<string>()
			if (e2eKeyId) candidates.add(e2eKeyId)

			const senderId = msg?.sender_id ? String(msg.sender_id) : null
			const targetId = msg?.target_id
				? String(msg.target_id)
				: msg?.target_user_id
					? String(msg.target_user_id)
					: null
			const localCurrentId = currentUserId ? String(currentUserId) : null
			const localTargetId = targetUserId ? String(targetUserId) : null

			if (senderId && targetId) {
				candidates.add([senderId, targetId].sort().join(':'))
				candidates.add(`${senderId}:${targetId}`)
				candidates.add(`${targetId}:${senderId}`)
			}
			if (senderId && localCurrentId) {
				candidates.add([senderId, localCurrentId].sort().join(':'))
				candidates.add(`${senderId}:${localCurrentId}`)
				candidates.add(`${localCurrentId}:${senderId}`)
			}
			if (localCurrentId && localTargetId) {
				candidates.add([localCurrentId, localTargetId].sort().join(':'))
				candidates.add(`${localCurrentId}:${localTargetId}`)
				candidates.add(`${localTargetId}:${localCurrentId}`)
			}

			return Array.from(candidates)
		},
		[e2eKeyId, currentUserId, targetUserId],
	)

	const resolveKeyBytes = useCallback((candidateKeyId: string): Uint8Array | null => {
		const fromRef = e2eKeysRef.current.get(candidateKeyId)
		if (fromRef?.length) return fromRef
		if (typeof window === 'undefined') return null
		const stored =
			localStorage.getItem(`e2e_key_${candidateKeyId}`) ||
			sessionStorage.getItem(`e2e_key_${candidateKeyId}`)
		if (!stored) return null
		try {
			const bytes = bytesFromBase64(stored)
			e2eKeysRef.current.set(candidateKeyId, bytes)
			return bytes
		} catch {
			return null
		}
	}, [])

	const decryptMessage = useCallback(
		(msg: any) => {
			const next = { ...msg }

			// Try to decrypt content if it looks encrypted
			if (
				next.content &&
				typeof next.content === 'string' &&
				next.content.startsWith('e2e:')
			) {
				const candidates = resolveMessageKeyCandidates(next)
				let decryptedContent = false
				for (const candidateKeyId of candidates) {
					const key = resolveKeyBytes(candidateKeyId)
					if (!key) continue
					const decrypted = mtDecrypt(next.content, key)
					if (decrypted !== null) {
						next.content = decrypted
						decryptedContent = true
						break
					}
				}
				if (!decryptedContent) {
					// Keep ciphertext — UI masks it until key arrives
				}
			}

			// Try to decrypt attachments if they look encrypted
			if (
				typeof next.attachments === 'string' &&
				next.attachments.startsWith('e2e:')
			) {
				const candidates = resolveMessageKeyCandidates(next)
				let decryptedAttachments = false
				for (const candidateKeyId of candidates) {
					const key = resolveKeyBytes(candidateKeyId)
					if (!key) continue
					const decrypted = mtDecrypt(next.attachments, key)
					if (decrypted === null) continue
					try {
						next.attachments = JSON.parse(decrypted)
						decryptedAttachments = true
						break
					} catch {
						continue
					}
				}
				if (!decryptedAttachments) {
					next.attachments = undefined
				}
			}

			return next
		},
		[resolveMessageKeyCandidates, resolveKeyBytes],
	)

	useEffect(() => {
		if (!accessToken || !currentUserId) return
		let cancelled = false
		resetE2eRestoreCache()
		loadStoredKeyAttemptedRef.current.clear()
		keyExchangeStartedRef.current.clear()
		hydrateKeysFromLocalStorage()
		;(async () => {
			try {
				await ensureBackupMaterial(accessToken, currentUserId)
				const keys = await beginServerKeysRestore(
					accessToken,
					currentUserId,
				)
				if (cancelled) return
				for (const [keyId, keyBytes] of keys.entries()) {
					const normalized = normalizeE2eKeyId(keyId)
					const hasLocal =
						typeof window !== 'undefined' &&
						!!localStorage.getItem(`e2e_key_${normalized}`)
					if (!hasLocal) {
						e2eKeysRef.current.set(normalized, keyBytes)
						try {
							localStorage.setItem(
								`e2e_key_${normalized}`,
								base64FromBytes(keyBytes),
							)
						} catch {
							// ignore quota errors
						}
					}
				}
				setMessages(prev => prev.map(m => decryptMessage(m)))
			} catch {
				// ignore restore errors
			}
		})()
		return () => {
			cancelled = true
		}
	}, [
		accessToken,
		currentUserId,
		hydrateKeysFromLocalStorage,
		decryptMessage,
	])

	useEffect(() => {
		if (typeof window === 'undefined') return
		const onKeysUpdated = () => {
			setMessages(prev => prev.map(m => decryptMessage(m)))
		}
		window.addEventListener('e2e-keys-updated', onKeysUpdated)
		return () => window.removeEventListener('e2e-keys-updated', onKeysUpdated)
	}, [decryptMessage])

	useEffect(() => {
		enforceMediaRetentionPolicy()
	}, [])

	useEffect(() => {
		if (!secretChatEnabled) return
		if (!socket || !e2eKeyId || !currentUserId || !targetUserId) {
			console.log('[E2E] Skipping key exchange - missing params:', {
				hasSocket: !!socket,
				hasE2eKeyId: !!e2eKeyId,
				hasCurrentUserId: !!currentUserId,
				hasTargetUserId: !!targetUserId,
			})
			return
		}
		if (!hasCryptoSubtle()) {
			console.log('[E2E] Skipping - insecure context (no crypto.subtle)')
			return
		}
		console.log('[E2E] Starting key exchange for:', e2eKeyId)
		;(async () => {
			hydrateKeysFromLocalStorage()
			await loadStoredKey()
		})()
		const handleKeyExchange = async (data: any) => {
			console.log('[E2E] Received key exchange:', data)
			if (!data?.key_id || !data?.public_key) return
			const acceptedKeyIds = new Set(
				getE2eKeyIdVariants(currentUserId, targetUserId).map(
					normalizeE2eKeyId,
				),
			)
			if (!acceptedKeyIds.has(normalizeE2eKeyId(String(data.key_id)))) return
			if (data.from_user_id !== targetUserId) return

			await loadStoredKey()

			let pair = e2ePairs.get(e2eKeyId)
			if (!pair) {
				console.log('[E2E] Generating new key pair')
				pair = await crypto.subtle.generateKey(
					{ name: 'ECDH', namedCurve: 'P-256' },
					true,
					['deriveBits'],
				)
				e2ePairs.set(e2eKeyId, pair)
			}

			if (data.type !== 'answer') {
				console.log('[E2E] Sending answer with public key')
				const myPublic = await crypto.subtle.exportKey('raw', pair.publicKey)
				socket.emit('e2e_key_exchange', {
					target_user_id: targetUserId,
					public_key: base64FromBytes(new Uint8Array(myPublic)),
					key_id: e2eKeyId,
					type: 'answer',
				})
			}
			const peerRaw = bytesFromBase64(data.public_key)
			const peerKey = await crypto.subtle.importKey(
				'raw',
				peerRaw,
				{ name: 'ECDH', namedCurve: 'P-256' },
				true,
				[],
			)
			const shared = await crypto.subtle.deriveBits(
				{ name: 'ECDH', public: peerKey },
				pair.privateKey,
				256,
			)
			const derived = await deriveKey(shared, e2eKeyId)
			console.log('[E2E] Derived key, storing for:', e2eKeyId)
			await storeKey(e2eKeyId, derived)

			// Re-decrypt ALL messages with the new key
			console.log('[E2E] Re-decrypting all messages with new key')
			setMessages(prev => {
				console.log('[E2E] Decrypting', prev.length, 'messages')
				return prev.map(m => {
					const decrypted = decryptMessage(m)
					// Log if content changed
					if (decrypted.content !== m.content) {
						console.log(
							'[E2E] Decrypted message:',
							m.content.substring(0, 30) + '...',
							'->',
							decrypted.content.substring(0, 30) + '...',
						)
					}
					return decrypted
				})
			})

			const pending = e2ePendingRef.current.get(e2eKeyId)
			if (pending && pending.length) {
				console.log('[E2E] Sending pending messages:', pending.length)
				const queue = [...pending]
				e2ePendingRef.current.delete(e2eKeyId)
				queue.forEach(item => {
					const encContent = mtEncrypt(item.content, derived)
					const encAttachments = item.attachments
						? mtEncrypt(JSON.stringify(item.attachments), derived)
						: undefined
					const payload: any = {
						content: encContent,
						type: item.type,
						attachments: encAttachments,
						target_user_id: targetUserId,
					}
					socket.emit('send_message', payload)
				})
			}
		}
		socket.on('e2e_key_exchange', handleKeyExchange)
		ensureKeyExchange()
		return () => {
			socket.off('e2e_key_exchange', handleKeyExchange)
		}
	}, [
		socket,
		e2eKeyId,
		currentUserId,
		targetUserId,
		accessToken,
		loadStoredKey,
		hydrateKeysFromLocalStorage,
		deriveKey,
		storeKey,
		ensureKeyExchange,
		decryptMessage,
		secretChatEnabled,
	])

	useEffect(() => {
		if (!secretChatEnabled || !e2eKeyId) return
		;(async () => {
			hydrateKeysFromLocalStorage()
			await loadStoredKey()
			if (e2eKeysRef.current.has(e2eKeyId)) {
				setMessages(prev => prev.map(m => decryptMessage(m)))
			}
		})()
	}, [e2eKeyId, loadStoredKey, hydrateKeysFromLocalStorage, decryptMessage, secretChatEnabled])

	const decryptMessageRef = useRef(decryptMessage)
	decryptMessageRef.current = decryptMessage
	const loadStoredKeyRef = useRef(loadStoredKey)
	loadStoredKeyRef.current = loadStoredKey
	const ensureKeyExchangeRef = useRef(ensureKeyExchange)
	ensureKeyExchangeRef.current = ensureKeyExchange
	const hydrateKeysRef = useRef(hydrateKeysFromLocalStorage)
	hydrateKeysRef.current = hydrateKeysFromLocalStorage

	// 1. Load history when chat opens
	useEffect(() => {
		const activeChatId = groupId
			? `group_${groupId}`
			: channelId
				? `channel_${channelId}`
				: targetUserId
					? (currentUserId ? `dm_${[currentUserId, targetUserId].sort().join('_')}` : `dm_${targetUserId}`)
					: null

		activeChatKeyRef.current = activeChatId

		// Reset messages immediately so previous chat does not persist on screen
		setMessages([])
		setOffset(0)
		setHasMore(true)

		if (!targetUserId && !channelId && !groupId) {
			return
		}

		// Telegram-like instant 0ms render from IndexedDB cache for this specific chat
		if (activeChatId) {
			void getCachedMessagesForChat(activeChatId, 50).then(cached => {
				if (activeChatKeyRef.current === activeChatId && cached && cached.length > 0) {
					setMessages(cached)
					setIsLoading(false)
				}
			})
		}

		const fetchHistory = async () => {
			if (!currentUserId || (!targetUserId && !channelId && !groupId)) return

			setIsLoading(true)
			try {
				// Handle Group History via Socket
				if (groupId && socket) {
					socket.emit('get_group_history', {
						group_id: groupId,
						limit: HISTORY_PAGE_SIZE,
						offset: 0,
					})

					const handleHistory = (data: any) => {
						if (activeChatKeyRef.current !== `group_${groupId}`) return
						if (data.group_id === groupId) {
							const history: Message[] = Array.isArray(data.messages)
								? data.messages.map((msg: any) => ({
										id: msg.id || Math.random().toString(),
										sender_id: msg.sender_id,
										content: msg.content,
										timestamp:
											msg.timestamp ||
											msg.created_at ||
											new Date().toISOString(),
										isOwn: msg.sender_id === currentUserId,
										is_read: msg.is_read,
										is_deleted: !!msg.is_deleted,
										group_id: msg.group_id,
										reply_to: msg.reply_to,
										type: msg.type || 'text',
										attachments: msg.is_deleted ? undefined : msg.attachments,
										is_encproxy: !!msg.is_encproxy,
										extra: msg.extra,
									}))
								: []
							const decryptedHistory = history.map(msg => decryptMessageRef.current(msg))

							decryptedHistory.sort(
								(a, b) =>
									new Date(a.timestamp).getTime() -
									new Date(b.timestamp).getTime(),
							)
							if (activeChatKeyRef.current !== `group_${groupId}`) return
							setMessages(decryptedHistory as Message[])
							void saveCachedMessages(decryptedHistory as Message[], `group_${groupId}`)
							setOffset(HISTORY_PAGE_SIZE)
							setHasMore(decryptedHistory.length >= HISTORY_PAGE_SIZE)
							setIsLoading(false)
							socket.off('group_history', handleHistory)
						}
					}

					// Remove any previous listeners to avoid duplicates if rapid switching
					socket.off('group_history')
					socket.on('group_history', handleHistory)
					return
				}

				// Handle REST API History (Direct & Channels)
				const endpoint = channelId
					? '/api/channels/history'
					: '/api/messages/history'
				const body: any = {
					limit: HISTORY_PAGE_SIZE,
					offset: 0,
				}
				if (channelId) {
					body.channel_id = channelId
				} else if (targetUserId) {
					body.target_id = targetUserId
				}

				const response = await fetch(endpoint, {
					method: 'POST',
					headers: { 'Content-Type': 'application/json' },
					body: JSON.stringify({
						...body,
						access_token: accessToken,
					}),
				})

				if (activeChatKeyRef.current !== activeChatId) return

				if (response.ok) {
					const data = await response.json()
					const history: Message[] = Array.isArray(data)
						? data.map((msg: any) => ({
								id: msg.id || Math.random().toString(),
								sender_id: msg.sender_id,
								content: msg.content,
								timestamp:
									msg.timestamp || msg.created_at || new Date().toISOString(),
								isOwn: msg.sender_id === currentUserId,
								is_read: msg.is_read,
								is_deleted: !!msg.is_deleted,
								channel_id: msg.channel_id,
								reply_to: msg.reply_to,
								type: msg.type || 'text',
								pinned_by: msg.pinned_by,
								attachments: msg.is_deleted ? undefined : msg.attachments,
								forwarded_from: msg.forwarded_from || undefined,
								is_encproxy: !!msg.is_encproxy,
								extra: msg.extra,
							}))
						: []
					hydrateKeysRef.current()
					if (
						accessToken &&
						currentUserId &&
						targetUserId &&
						e2eKeyId &&
						!getE2eKeyIdVariants(currentUserId, targetUserId).some(
							v => localStorage.getItem(`e2e_key_${v}`),
						)
					) {
						await beginServerKeysRestore(accessToken, currentUserId)
					}
					await loadStoredKeyRef.current()
					let decryptedHistory = history.map(msg => decryptMessageRef.current(msg))
					const stillEncrypted = decryptedHistory.some(
						m =>
							typeof m.content === 'string' &&
							m.content.startsWith('e2e:'),
					)
					if (stillEncrypted && e2eKeyId && currentUserId && targetUserId) {
						for (const variant of getE2eKeyIdVariants(
							currentUserId,
							targetUserId,
						)) {
							e2eKeysRef.current.delete(variant)
							try {
								localStorage.removeItem(`e2e_key_${variant}`)
							} catch {
								// ignore
							}
						}
						decryptedHistory = history.map(msg => decryptMessageRef.current(msg))
						ensureKeyExchangeRef.current()
					}

					decryptedHistory.sort(
						(a, b) =>
							new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime(),
					)

					if (activeChatKeyRef.current !== activeChatId) return

					setMessages(decryptedHistory as Message[])
					if (activeChatId) {
						void saveCachedMessages(decryptedHistory as Message[], activeChatId)
					}
					setOffset(HISTORY_PAGE_SIZE)
					setHasMore(decryptedHistory.length >= HISTORY_PAGE_SIZE)
				}
			} catch (err) {
				console.error('Error loading history:', err)
			} finally {
				if (activeChatKeyRef.current === activeChatId && !groupId) {
					setIsLoading(false)
				}
			}
		}

		fetchHistory()
	}, [
		targetUserId,
		currentUserId,
		channelId,
		groupId,
		socket,
		accessToken,
		e2eKeyId,
	])

	const loadMoreMessages = useCallback(async () => {
		if (
			(!targetUserId && !channelId && !groupId) ||
			!currentUserId ||
			isLoading ||
			!hasMore
		)
			return

		const activeChatId = groupId
			? `group_${groupId}`
			: channelId
				? `channel_${channelId}`
				: targetUserId
					? `dm_${[currentUserId, targetUserId].sort().join('_')}`
					: null

		setIsLoading(true)
		try {
			// Handle Group Load More via Socket
			if (groupId && socket) {
				socket.emit('get_group_history', {
					group_id: groupId,
					limit: HISTORY_PAGE_SIZE,
					offset: offset,
				})

				const handleMoreHistory = (data: any) => {
					if (activeChatKeyRef.current !== `group_${groupId}`) return
					if (data.group_id === groupId) {
						const newOldMessages: Message[] = Array.isArray(data.messages)
							? data.messages.map((msg: any) => ({
									id: msg.id || Math.random().toString(),
									sender_id: msg.sender_id,
									content: msg.content,
									timestamp:
										msg.timestamp || msg.created_at || new Date().toISOString(),
									isOwn: msg.sender_id === currentUserId,
									is_read: msg.is_read,
									is_deleted: !!msg.is_deleted,
									group_id: msg.group_id,
									reply_to: msg.reply_to,
									type: msg.type || 'text',
									attachments: msg.is_deleted ? undefined : msg.attachments,
								}))
							: []
						const decryptedHistory = newOldMessages.map(msg =>
							decryptMessage(msg),
						)

						if (decryptedHistory.length < HISTORY_PAGE_SIZE) {
							setHasMore(false)
						}

						decryptedHistory.sort(
							(a, b) =>
								new Date(a.timestamp).getTime() -
								new Date(b.timestamp).getTime(),
						)

						if (activeChatKeyRef.current !== `group_${groupId}`) return
						setMessages(prev => {
							const existingIds = new Set(prev.map(m => m.id))
							const fresh = (decryptedHistory as Message[]).filter(m => !existingIds.has(m.id))
							return [...fresh, ...prev]
						})
						setOffset(prev => prev + HISTORY_PAGE_SIZE)
						setIsLoading(false)
						socket.off('group_history', handleMoreHistory)
					}
				}

				socket.once('group_history', handleMoreHistory)
				return
			}

			// Handle REST Load More
			const endpoint = channelId
				? '/api/channels/history'
				: '/api/messages/history'
			const body: any = {
				limit: HISTORY_PAGE_SIZE,
				offset: offset,
			}
			if (channelId) {
				body.channel_id = channelId
			} else if (targetUserId) {
				body.target_id = targetUserId
			}

			const response = await fetch(endpoint, {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({
					...body,
					access_token: accessToken,
				}),
			})

			if (response.ok) {
				if (activeChatKeyRef.current !== activeChatId) return
				const data = await response.json()
				const newOldMessages: Message[] = Array.isArray(data)
					? data.map((msg: any) => ({
							id: msg.id || Math.random().toString(),
							sender_id: msg.sender_id,
							content: msg.content,
							timestamp:
								msg.timestamp || msg.created_at || new Date().toISOString(),
							isOwn: msg.sender_id === currentUserId,
							is_read: msg.is_read,
							is_deleted: !!msg.is_deleted,
							channel_id: msg.channel_id,
							reply_to: msg.reply_to,
							type: msg.type || 'text',
							pinned_by: msg.pinned_by,
							attachments: msg.is_deleted
								? undefined
								: Array.isArray(msg.attachments)
									? msg.attachments
									: undefined,
							is_encproxy: !!msg.is_encproxy,
							extra: msg.extra,
						}))
					: []
				hydrateKeysFromLocalStorage()
				await loadStoredKey()
				const decryptedHistory = newOldMessages.map(msg => decryptMessage(msg))

				if (decryptedHistory.length < HISTORY_PAGE_SIZE) {
					setHasMore(false)
				}

				decryptedHistory.sort(
					(a, b) =>
						new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime(),
				)

				if (activeChatKeyRef.current !== activeChatId) return
				setMessages(prev => {
					const existingIds = new Set(prev.map(m => m.id))
					const fresh = (decryptedHistory as Message[]).filter(m => !existingIds.has(m.id))
					return [...fresh, ...prev]
				})
				setOffset(prev => prev + HISTORY_PAGE_SIZE)
			}
		} catch (err) {
			console.error('Error loading more messages:', err)
		} finally {
			if (!groupId) setIsLoading(false)
		}
	}, [
		targetUserId,
		channelId,
		groupId,
		currentUserId,
		offset,
		isLoading,
		hasMore,
		socket,
		accessToken,
		loadStoredKey,
		decryptMessage,
		hydrateKeysFromLocalStorage,
	])

	// 2. Listen for incoming messages
	useEffect(() => {
		if (!socket || (!targetUserId && !channelId && !groupId)) return

		const addOrUpdateMessage = (prev: Message[], msg: Message): Message[] => {
			const idx = prev.findIndex(m => m.id === msg.id)
			if (idx !== -1) {
				const copy = [...prev]
				copy[idx] = { ...copy[idx], ...msg }
				return copy
			}
			return [...prev, msg]
		}

		const handleReceiveMessage = (data: any) => {
			console.log('handleReceiveMessage raw:', data)
			// Handle Channel Message
			if (channelId && data.channel_id === channelId) {
				const newMessage: Message = {
					id: data.id || Date.now().toString() + Math.random().toString(),
					sender_id: data.sender_id,
					content: data.content,
					timestamp: data.timestamp || new Date().toISOString(),
					isOwn: data.sender_id === currentUserId,
					is_read: false,
					is_deleted: !!data.is_deleted,
					channel_id: data.channel_id,
					reply_to: data.reply_to,
					type: data.type || 'text',
					pinned_by: data.pinned_by,
					attachments: data.attachments,
				}
				const decrypted = decryptMessage(newMessage)
				setMessages(prevMessages => addOrUpdateMessage(prevMessages, decrypted as Message))
				void saveCachedMessage(decrypted as Message, `channel_${channelId}`)
				return
			}

			// Handle Group Message
			if (groupId && data.group_id === groupId) {
				const newMessage: Message = {
					id: data.id || Date.now().toString() + Math.random().toString(),
					sender_id: data.sender_id,
					content: data.content,
					timestamp: data.timestamp || new Date().toISOString(),
					isOwn: data.sender_id === currentUserId,
					is_read: false,
					is_deleted: !!data.is_deleted,
					group_id: data.group_id,
					reply_to: data.reply_to,
					type: data.type || 'text',
					pinned_by: data.pinned_by,
					attachments: data.attachments,
				}
				const decrypted = decryptMessage(newMessage)
				setMessages(prevMessages => addOrUpdateMessage(prevMessages, decrypted as Message))
				void saveCachedMessage(decrypted as Message, `group_${groupId}`)
				return
			}

			// Handle Direct Message
			// Check if this message belongs to current DM conversation (either direction)
			if (
				!channelId &&
				!groupId &&
				targetUserId &&
				!data.channel_id &&
				!data.group_id &&
				(data.sender_id === targetUserId ||
					data.target_id === targetUserId ||
					data.target_user_id === targetUserId)
			) {
				const newMessage: Message = {
					id: data.id || Date.now().toString() + Math.random().toString(),
					sender_id: data.sender_id,
					content: data.content,
					timestamp: data.timestamp || new Date().toISOString(),
					isOwn: data.sender_id === currentUserId,
					is_read: false,
					is_deleted: !!data.is_deleted,
					reply_to: data.reply_to,
					type: data.type || 'text',
					pinned_by: data.pinned_by,
					attachments: data.attachments,
					is_encproxy: !!data.is_encproxy,
					extra: data.extra,
				}
				const decrypted = decryptMessage(newMessage)
				setMessages(prevMessages => addOrUpdateMessage(prevMessages, decrypted as Message))
				if (currentUserId && targetUserId) {
					void saveCachedMessage(decrypted as Message, `dm_${[currentUserId, targetUserId].sort().join('_')}`)
				}
			}
		}

		const handleSentMessage = (data: any) => {
			const msg = data.message || data

			// Handle Channel Message Confirmation
			if (channelId && msg.channel_id === channelId) {
				const newMessage: Message = {
					id: msg.id || Date.now().toString() + Math.random().toString(),
					sender_id: msg.sender_id,
					content: msg.content,
					timestamp: msg.timestamp || new Date().toISOString(),
					isOwn: true,
					is_read: false,
					is_deleted: !!msg.is_deleted,
					channel_id: msg.channel_id,
					reply_to: msg.reply_to,
					type: msg.type || 'text',
					pinned_by: msg.pinned_by,
					attachments: msg.attachments,
					is_encproxy: !!msg.is_encproxy,
					extra: msg.extra,
				}
				const decrypted = decryptMessage(newMessage)
				setMessages(prevMessages => addOrUpdateMessage(prevMessages, decrypted as Message))
				void saveCachedMessage(decrypted as Message, `channel_${channelId}`)
				return
			}

			// Handle Group Message Confirmation
			if (groupId && msg.group_id === groupId) {
				const newMessage: Message = {
					id: msg.id || Date.now().toString() + Math.random().toString(),
					sender_id: msg.sender_id,
					content: msg.content,
					timestamp: msg.timestamp || new Date().toISOString(),
					isOwn: true,
					is_read: false,
					is_deleted: !!msg.is_deleted,
					group_id: msg.group_id,
					reply_to: msg.reply_to,
					type: msg.type || 'text',
					attachments: msg.attachments,
					is_encproxy: !!msg.is_encproxy,
					extra: msg.extra,
				}
				const decrypted = decryptMessage(newMessage)
				setMessages(prevMessages => addOrUpdateMessage(prevMessages, decrypted as Message))
				void saveCachedMessage(decrypted as Message, `group_${groupId}`)
				return
			}

			// Handle Direct Message Confirmation
			// Check if this message belongs to current DM conversation (either direction)
			if (
				!channelId &&
				!groupId &&
				targetUserId &&
				!msg.channel_id &&
				!msg.group_id &&
				(msg.target_id === targetUserId ||
					msg.target_user_id === targetUserId ||
					msg.sender_id === targetUserId)
			) {
				const newMessage: Message = {
					id: msg.id || Date.now().toString() + Math.random().toString(),
					sender_id: msg.sender_id,
					content: msg.content,
					timestamp: msg.timestamp || new Date().toISOString(),
					isOwn: msg.sender_id === currentUserId,
					is_read: false,
					is_deleted: !!msg.is_deleted,
					reply_to: msg.reply_to,
					type: msg.type || 'text',
					attachments: msg.attachments,
					is_encproxy: !!msg.is_encproxy,
					extra: msg.extra,
				}
				const decrypted = decryptMessage(newMessage)
				setMessages(prevMessages => addOrUpdateMessage(prevMessages, decrypted as Message))
				if (currentUserId && targetUserId) {
					void saveCachedMessage(decrypted as Message, `dm_${[currentUserId, targetUserId].sort().join('_')}`)
				}
			}
		}

		const handleTyping = (data: any) => {
			// Only for Direct Messages for now
			// Check if typing event is from the other participant in current DM
			if (
				!channelId &&
				!groupId &&
				targetUserId &&
				!data.channel_id &&
				!data.group_id &&
				data.sender_id === targetUserId
			) {
				setIsTyping(true)
				if (typingTimeoutRef.current) clearTimeout(typingTimeoutRef.current)
				typingTimeoutRef.current = setTimeout(() => {
					setIsTyping(false)
				}, 5000)
			}
		}

		const handleStopTyping = (data: any) => {
			// Check if stop typing event is from the other participant in current DM
			if (
				!channelId &&
				!groupId &&
				targetUserId &&
				!data.channel_id &&
				!data.group_id &&
				data.sender_id === targetUserId
			) {
				setIsTyping(false)
				if (typingTimeoutRef.current) clearTimeout(typingTimeoutRef.current)
			}
		}

		const handleMessagesReadUpdate = (data: any) => {
			// Handle read receipts for DM
			if (
				!channelId &&
				!groupId &&
				targetUserId &&
				!data.channel_id &&
				!data.group_id &&
				(data.reader_id === targetUserId || data.reader_id === currentUserId) &&
				Array.isArray(data.message_ids)
			) {
				setMessages(prevMessages =>
					prevMessages.map(msg =>
						data.message_ids.includes(msg.id) ? { ...msg, is_read: true } : msg,
					),
				)
			}
		}

		const handleMessageDeleted = (data: any) => {
			if (!data?.id) return
			// Start deletion animation
			setDeletingMessageIds(prev => new Set(prev).add(data.id))
			// Wait for animation to complete before actually removing
			setTimeout(() => {
				setMessages(prevMessages =>
					prevMessages.filter(msg => msg.id !== data.id)
				)
				// Clean up from deleting set
				setDeletingMessageIds(prev => {
					const next = new Set(prev)
					next.delete(data.id)
					return next
				})
			}, 400) // Match animation duration
		}

		const handleMessageEdited = (data: any) => {
			if (!data?.id) return
			setMessages(prev =>
				prev.map(msg =>
					msg.id === data.id
						? { ...msg, content: data.content, is_edited: true }
						: msg,
				),
			)
		}

		socket.on('receive_message', handleReceiveMessage)
		socket.on('message_sent', handleSentMessage)
		socket.on('typing', handleTyping)
		socket.on('stop_typing', handleStopTyping)
		socket.on('messages_read_update', handleMessagesReadUpdate)
		socket.on('message_deleted', handleMessageDeleted)
		socket.on('message_edited', handleMessageEdited)

		const handleError = (err: any) => {
			console.error('Socket error raw:', err)
			if (typeof err === 'object') {
				console.error('Socket error JSON:', JSON.stringify(err, null, 2))
			}
			const message = err?.message
			if (typeof message === 'string') {
				if (/attachments must be a list/i.test(message)) return
			}
			// Optional: Trigger a UI notification here if you have a toast system
			// alert("Error: " + (err.message || "Unknown error"))
		}
		socket.on('error', handleError)

		return () => {
			socket.off('receive_message', handleReceiveMessage)
			socket.off('message_sent', handleSentMessage)
			socket.off('typing', handleTyping)
			socket.off('stop_typing', handleStopTyping)
			socket.off('messages_read_update', handleMessagesReadUpdate)
			socket.off('message_deleted', handleMessageDeleted)
			socket.off('message_edited', handleMessageEdited)
			socket.off('error', handleError)
		}
	}, [socket, targetUserId, channelId, groupId, currentUserId, decryptMessage])

	// 3. Send function
	const sendMessage = useCallback(
		async (
			content: string,
			type: 'text' | 'voice' = 'text',
			attachments?: any[],
			replyToId?: string,
			disappearAfter?: number | null,
		) => {
			if (
				!socket ||
				(!targetUserId && !channelId && !groupId) ||
				!currentUserId
			)
				return
			const normalizedAttachments = Array.isArray(attachments)
				? attachments
				: []

			if (!channelId && !groupId && targetUserId && e2eKeyId && secretChatEnabled) {
				await loadStoredKey()
				const key = e2eKeysRef.current.get(e2eKeyId)
				if (!key) {
					const pending = e2ePendingRef.current.get(e2eKeyId) || []
					pending.push({
						content,
						type,
						attachments: normalizedAttachments,
						replyToId,
					})
					e2ePendingRef.current.set(e2eKeyId, pending)
					ensureKeyExchange()
					return
				}
				const encryptedContent = mtEncrypt(content, key)
				const encryptedAttachments =
					normalizedAttachments.length > 0
						? mtEncrypt(JSON.stringify(normalizedAttachments), key)
						: undefined

				if (isEncProxyEnabled()) {
					const encProxyClient = getEncProxyClient()
					if (encProxyClient.isConnected) {
						encProxyClient.sendEncrypted(
							targetUserId,
							encryptedContent,
							encryptedAttachments || '',
							type,
							replyToId ? { reply_to: replyToId } : undefined,
						)
						return
					}
				}

				const messagePayload: any = {
					content: encryptedContent,
					type: type,
					attachments: encryptedAttachments,
					target_user_id: targetUserId,
				}
				if (replyToId) {
					messagePayload.reply_to = replyToId
				}
				if (disappearAfter && disappearAfter > 0) {
					messagePayload.disappear_after = disappearAfter
				}
				console.log('Emitting E2E send_message:', messagePayload)
				socket.emit('send_message', messagePayload)
				return
			}

			const messagePayload: any = {
				content: content,
				type: type,
				attachments: normalizedAttachments,
			}
			if (replyToId) {
				messagePayload.reply_to = replyToId
			}
			if (disappearAfter && disappearAfter > 0) {
				messagePayload.disappear_after = disappearAfter
			}

			if (channelId) {
				messagePayload.channel_id = channelId
			} else if (groupId) {
				messagePayload.group_id = groupId
			} else if (targetUserId) {
				messagePayload.target_user_id = targetUserId
			}

			console.log('Emitting normal send_message:', messagePayload)
			socket.emit('send_message', messagePayload)
		},
		[
			socket,
			targetUserId,
			channelId,
			groupId,
			currentUserId,
			e2eKeyId,
			loadStoredKey,
			ensureKeyExchange,
			secretChatEnabled,
		],
	)

	const deleteMessage = useCallback(
		(messageId: string) => {
			if (!socket || !messageId) return
			socket.emit('delete_message', { message_id: messageId })
		},
		[socket],
	)

	const sendTyping = useCallback(() => {
		if (!socket || !targetUserId || channelId || groupId) return // No typing for channels/groups yet

		socket.emit('typing', { target_user_id: targetUserId })
	}, [socket, targetUserId, channelId, groupId])

	const sendStopTyping = useCallback(() => {
		if (!socket || !targetUserId || channelId || groupId) return

		socket.emit('stop_typing', { target_user_id: targetUserId })
	}, [socket, targetUserId, channelId, groupId])

	const markMessagesAsRead = useCallback(
		(messageIds: string[]) => {
			if (!socket || !targetUserId || channelId || groupId) return // Only for DMs

			socket.emit('message_read', {
				target_sender_id: targetUserId,
				message_ids: messageIds,
			})
		},
		[socket, targetUserId, channelId, groupId],
	)

	const updateMessage = useCallback(
		(id: string, updater: Partial<Message>) => {
			setMessages(prev =>
				prev.map(msg => (msg.id === id ? { ...msg, ...updater } : msg)),
			)
			if (updater.content && socket) {
				socket.emit('edit_message', {
					message_id: id,
					content: updater.content,
				})
			}
		},
		[socket],
	)

	const markMessageDeleted = useCallback((id: string) => {
		// Remove the message from the list entirely
		setMessages(prev =>
			prev.filter(msg => msg.id !== id)
		)
	}, [])

	const clearHistory = useCallback(() => {
		setMessages([])
		setOffset(0)
		setHasMore(false)
	}, [])

	const searchMusicMessages = useCallback(async () => {
		return []
	}, [])

	return {
		messages,
		deletingMessageIds,
		sendMessage,
		loadMoreMessages,
		searchMessages: async () => [], // TODO: Implement search for groups
		searchMusicMessages,
		isLoading,
		isTyping,
		sendTyping,
		sendStopTyping,
		deleteMessage,
		markMessagesAsRead,
		updateMessage,
		markMessageDeleted,
		clearHistory,
	}
}
