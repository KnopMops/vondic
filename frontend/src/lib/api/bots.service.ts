/** Публичная информация о ботах (без авторизации). */

export interface BotCommand {
  command: string
  description: string
}

export const botsService = {
  /** Меню команд, которое бот задал через setMyCommands. */
  async getCommands(botId: string): Promise<BotCommand[]> {
    try {
      const res = await fetch(`/api/public/v1/bots/${encodeURIComponent(botId)}/commands`)
      if (!res.ok) return []
      const data = await res.json()
      return Array.isArray(data?.commands) ? data.commands : []
    } catch {
      return []
    }
  },
}
