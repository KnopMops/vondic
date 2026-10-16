import { apiClient } from './client'

export interface Channel {
  id: string
  name: string
  description?: string
  avatar_url?: string
  banner_url?: string
  is_private?: boolean
  members_count?: number
  owner_id?: string
  created_at?: string
  community_id?: string
}

export interface Participant {
  id: string
  user_id: string
  username: string
  avatar_url?: string
  role?: string
  status?: string
}

export const channelService = {
  async getMyChannels(): Promise<Channel[]> {
    const res = await apiClient.get<{ channels: Channel[] }>('/channels/my')
    return res.channels || (res as unknown as Channel[]) || []
  },

  async getChannel(id: string): Promise<Channel> {
    const res = await apiClient.get<{ channel: Channel }>(`/channels/${id}`)
    return res.channel || (res as unknown as Channel)
  },

  async createChannel(payload: { name: string; description?: string; is_private?: boolean }): Promise<Channel> {
    const res = await apiClient.post<{ channel: Channel }>('/channels', payload)
    return res.channel || (res as unknown as Channel)
  },

  async joinChannel(channelId: string): Promise<{ ok: boolean }> {
    return apiClient.post<{ ok: boolean }>('/channels/join', { channel_id: channelId })
  },

  async getParticipants(channelId: string): Promise<Participant[]> {
    const res = await apiClient.get<{ participants: Participant[] }>(`/channels/${channelId}/participants`)
    return res.participants || (res as unknown as Participant[]) || []
  },
}
