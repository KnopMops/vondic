import { apiClient } from './client'

export interface UserProfile {
  id: string
  username: string
  email?: string
  avatar_url?: string
  banner_url?: string
  bio?: string
  status?: string
  role?: string
  is_verified?: number
  is_blocked?: number
  created_at?: string
}

export const userService = {
  async getProfile(userId: string): Promise<UserProfile> {
    const res = await apiClient.get<{ user: UserProfile }>(`/users/${userId}`)
    return res.user || (res as unknown as UserProfile)
  },

  async updateProfile(payload: Partial<UserProfile>): Promise<UserProfile> {
    const res = await apiClient.patch<{ user: UserProfile }>('/users/update', payload)
    return res.user || (res as unknown as UserProfile)
  },

  async updateStatus(status: 'online' | 'offline' | 'idle' | 'dnd'): Promise<{ ok: boolean }> {
    return apiClient.post<{ ok: boolean }>('/users/status', { status })
  },

  async searchUsers(query: string, limit = 20): Promise<UserProfile[]> {
    const res = await apiClient.get<{ users: UserProfile[] }>('/users/search', {
      params: { q: query, limit },
    })
    return res.users || []
  },

  async getFriends(): Promise<UserProfile[]> {
    const res = await apiClient.get<{ friends: UserProfile[] }>('/friends')
    return res.friends || []
  },

  async addFriend(userId: string): Promise<{ ok: boolean }> {
    return apiClient.post<{ ok: boolean }>(`/friends/${userId}`)
  },

  async removeFriend(userId: string): Promise<{ ok: boolean }> {
    return apiClient.delete<{ ok: boolean }>(`/friends/${userId}`)
  },

  async blockUser(userId: string): Promise<{ ok: boolean }> {
    return apiClient.post<{ ok: boolean }>(`/users/${userId}/block`)
  },

  async unblockUser(userId: string): Promise<{ ok: boolean }> {
    return apiClient.post<{ ok: boolean }>(`/users/${userId}/unblock`)
  },
}
