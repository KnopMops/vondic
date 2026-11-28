import { apiClient } from './client'

export interface LoginPayload {
  email?: string
  username?: string
  password?: string
  device_type?: string
  device_name?: string
  code?: string
  two_factor_code?: string
}

export interface RegisterPayload {
  email: string
  username: string
  password: string
  device_type?: string
  device_name?: string
}

export interface UserSessionData {
  id: string
  username: string
  email: string
  role?: string
  avatar_url?: string
  banner_url?: string
  bio?: string
  is_verified?: number
  is_blocked?: number
  status?: string
}

export interface AuthResponse {
  message?: string
  access_token: string
  refresh_token: string
  user: UserSessionData
}

export type DeviceType = 'web' | 'mobile' | 'desktop'

/** Сессия = одно устройство, где выполнен вход. Количество не ограничено. */
export interface DeviceSession {
  id: string
  device_type: DeviceType
  device_name: string | null
  browser: string
  os: string
  user_agent: string | null
  ip_address: string | null
  created_at: string | null
  last_active: string | null
  expires_at: string | null
  is_current: boolean
}

export interface DeviceSessionsResponse {
  sessions: DeviceSession[]
  current_session_id: string | null
  total: number
}

export const authService = {
  async getDeviceSessions(): Promise<DeviceSessionsResponse> {
    return apiClient.get<DeviceSessionsResponse>('/auth/device-sessions')
  },

  async terminateDeviceSession(sessionId: string): Promise<{ ok: boolean }> {
    return apiClient.delete<{ ok: boolean }>(`/auth/device-sessions/${encodeURIComponent(sessionId)}`)
  },

  async terminateOtherDeviceSessions(): Promise<{ ok: boolean; terminated: number }> {
    return apiClient.post<{ ok: boolean; terminated: number }>('/auth/device-sessions/terminate-others')
  },

  async login(payload: LoginPayload): Promise<AuthResponse> {
    return apiClient.post<AuthResponse>('/auth/login', payload)
  },

  async register(payload: RegisterPayload): Promise<AuthResponse> {
    return apiClient.post<AuthResponse>('/auth/register', payload)
  },

  async logout(): Promise<{ ok: boolean }> {
    try {
      return await apiClient.post<{ ok: boolean }>('/auth/logout')
    } catch {
      return { ok: true }
    }
  },

  async getMe(): Promise<UserSessionData> {
    const res = await apiClient.get<{ user: UserSessionData }>('/auth/me')
    return res.user || (res as unknown as UserSessionData)
  },

  async refreshToken(refreshToken: string): Promise<{ access_token: string; refresh_token: string }> {
    return apiClient.post<{ access_token: string; refresh_token: string }>('/auth/refresh', {
      refresh_token: refreshToken,
    })
  },

  async checkEmail(email: string): Promise<{ exists: boolean }> {
    return apiClient.post<{ exists: boolean }>('/auth/check-email', { email })
  },

  async checkUsername(username: string): Promise<{ exists: boolean }> {
    return apiClient.post<{ exists: boolean }>('/auth/check-username', { username })
  },

  async forgotPassword(email: string): Promise<{ ok: boolean; message: string }> {
    return apiClient.post<{ ok: boolean; message: string }>('/auth/forgot-password', { email })
  },

  async resetPassword(token: string, newPassword: string): Promise<{ ok: boolean; message: string }> {
    return apiClient.post<{ ok: boolean; message: string }>('/auth/reset-password', {
      token,
      new_password: newPassword,
    })
  },

  async verifyEmail(token: string): Promise<{ ok: boolean; message: string }> {
    return apiClient.post<{ ok: boolean; message: string }>('/auth/verify-email', { token })
  },
}
