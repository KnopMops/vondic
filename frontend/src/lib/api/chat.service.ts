import { apiClient } from './client'

export interface ChatMessage {
  id: string
  sender_id: string
  target_id?: string
  channel_id?: string
  group_id?: string
  content?: string
  file_url?: string
  voice_url?: string
  created_at: string
  updated_at?: string
  reply_to_id?: string
  is_pinned?: boolean
  reactions?: Record<string, string[]>
}

export interface SendMessagePayload {
  target_id?: string
  channel_id?: string
  group_id?: string
  content?: string
  file_url?: string
  voice_url?: string
  reply_to_id?: string
}

export interface RecentChat {
  id: string
  target_id: string
  target_type: 'dm' | 'channel' | 'group'
  name: string
  avatar_url?: string
  last_message?: string
  last_message_at?: string
  unread_count?: number
  is_pinned?: boolean
}

export const chatService = {
  async getMessages(targetId: string, limit = 50, offset = 0): Promise<ChatMessage[]> {
    const res = await apiClient.post<ChatMessage[]>('/messages/history', {
      target_id: targetId,
      limit,
      offset,
    })
    return Array.isArray(res) ? res : []
  },

  async sendMessage(payload: SendMessagePayload): Promise<ChatMessage> {
    return apiClient.post<ChatMessage>('/messages', payload)
  },

  async editMessage(messageId: string, content: string): Promise<ChatMessage> {
    return apiClient.put<ChatMessage>(`/messages/${messageId}`, { content })
  },

  async deleteMessage(messageId: string): Promise<{ ok: boolean }> {
    return apiClient.delete<{ ok: boolean }>(`/messages/${messageId}`)
  },

  async clearChatHistory(targetId: string): Promise<{ ok: boolean }> {
    return apiClient.delete<{ ok: boolean }>('/messages/history', {
      body: { target_id: targetId },
    })
  },

  async getRecentChats(): Promise<RecentChat[]> {
    const res = await apiClient.get<{ chats: RecentChat[] }>('/dm/recent')
    return res.chats || (res as unknown as RecentChat[]) || []
  },

  async pinChat(chatId: string): Promise<{ ok: boolean }> {
    return apiClient.post<{ ok: boolean }>('/users/pinned-chats', { chat_id: chatId })
  },

  async unpinChat(chatId: string): Promise<{ ok: boolean }> {
    return apiClient.delete<{ ok: boolean }>(`/users/pinned-chats/${chatId}`)
  },

  async searchMessages(query: string, targetId?: string): Promise<ChatMessage[]> {
    const res = await apiClient.post<{ messages: ChatMessage[] }>('/messages/search', {
      query,
      target_id: targetId,
    })
    return res.messages || []
  },
}
