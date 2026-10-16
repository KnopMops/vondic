import { apiClient } from './client'

export interface Group {
  id: string
  name: string
  description?: string
  avatar_url?: string
  banner_url?: string
  owner_id?: string
  members_count?: number
  created_at?: string
}

export const groupService = {
  async getMyGroups(): Promise<Group[]> {
    const res = await apiClient.get<{ groups: Group[] }>('/groups/my')
    return res.groups || (res as unknown as Group[]) || []
  },

  async getGroup(groupId: string): Promise<Group> {
    const res = await apiClient.get<{ group: Group }>(`/groups/${groupId}`)
    return res.group || (res as unknown as Group)
  },

  async createGroup(payload: { name: string; description?: string }): Promise<Group> {
    const res = await apiClient.post<{ group: Group }>('/groups', payload)
    return res.group || (res as unknown as Group)
  },

  async joinGroup(groupId: string): Promise<{ ok: boolean }> {
    return apiClient.post<{ ok: boolean }>('/groups/join', { group_id: groupId })
  },
}
