/**
 * Centralized Typed API Client for Vondic Frontend.
 * Automatically injects authorization tokens, client/proxy secret headers,
 * handles JSON serialization, unwrapping, and centralized error handling.
 */

export class ApiError extends Error {
  status: number
  details?: unknown

  constructor(status: number, message: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.details = details
  }
}

export interface RequestOptions extends Omit<RequestInit, 'body'> {
  params?: Record<string, string | number | boolean | undefined | null>
  token?: string
  body?: unknown
}

function getClientToken(): string | undefined {
  if (typeof document === 'undefined') return undefined
  const match = document.cookie.match(new RegExp('(^|;\\s*)access_token=([^;]*)'))
  if (match && match[2]) {
    return decodeURIComponent(match[2])
  }
  return undefined
}

export function getClientSecretHeader(): Record<string, string> {
  const secret =
    process.env.NEXT_PUBLIC_VONDIC_CLIENT_SECRET ||
    process.env.VONDIC_PROXY_SECRET ||
    'vondic-dev-proxy-secret'
  if (!secret) return {}
  return {
    'X-Vondic-Proxy-Secret': secret,
    'X-Vondic-Client-Key': secret,
  }
}

class ApiClient {
  private getBaseUrl(): string {
    // If in browser, calling relative /api/v1 goes through Next.js proxy rewrite
    if (typeof window !== 'undefined') {
      return '/api/v1'
    }
    // Server-side call
    const internal = process.env.NEXT_PUBLIC_INTERNAL_BACKEND_URL || process.env.NEXT_PUBLIC_BACKEND_URL
    return internal ? `${internal.replace(/\/$/, '')}/api/v1` : 'http://backend:5050/api/v1'
  }

  private buildUrl(endpoint: string, params?: Record<string, string | number | boolean | undefined | null>): string {
    let cleanEndpoint = endpoint.startsWith('/') ? endpoint : `/${endpoint}`
    // If endpoint already starts with /api/v1, don't duplicate
    if (cleanEndpoint.startsWith('/api/v1/')) {
      cleanEndpoint = cleanEndpoint.replace('/api/v1', '')
    } else if (cleanEndpoint.startsWith('/api/')) {
      cleanEndpoint = cleanEndpoint.replace('/api', '')
    }

    const base = this.getBaseUrl()
    const url = new URL(`${base}${cleanEndpoint}`, typeof window !== 'undefined' ? window.location.origin : 'http://localhost:3000')

    if (params) {
      Object.entries(params).forEach(([key, val]) => {
        if (val !== undefined && val !== null) {
          url.searchParams.set(key, String(val))
        }
      })
    }
    return url.toString()
  }

  async request<T>(endpoint: string, options: RequestOptions = {}): Promise<T> {
    const { params, token, body, headers: customHeaders, ...customInit } = options

    const url = this.buildUrl(endpoint, params)
    const headers = new Headers(customHeaders)

    // Set JSON content type for object bodies
    if (body !== undefined && !(body instanceof FormData) && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json')
    }

    // Attach secret headers
    const secretHeaders = getClientSecretHeader()
    for (const [k, v] of Object.entries(secretHeaders)) {
      if (!headers.has(k)) {
        headers.set(k, v)
      }
    }

    // Attach access token
    const effectiveToken = token || getClientToken()
    if (effectiveToken && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${effectiveToken}`)
    }

    const serializedBody =
      body !== undefined
        ? body instanceof FormData
          ? body
          : typeof body === 'string'
          ? body
          : JSON.stringify(body)
        : undefined

    try {
      const response = await fetch(url, {
        ...customInit,
        headers,
        body: serializedBody,
      })

      // Handle 204 No Content
      if (response.status === 204) {
        return {} as T
      }

      const text = await response.text()
      let data: any
      try {
        data = text ? JSON.parse(text) : {}
      } catch {
        data = text
      }

      if (!response.ok) {
        const errorMsg =
          (data && typeof data === 'object' && (data.error || data.detail || data.message)) ||
          `Request failed with status ${response.status}`
        throw new ApiError(response.status, String(errorMsg), data)
      }

      return data as T
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        throw err
      }
      throw new ApiError(500, err instanceof Error ? err.message : 'Network error occurred', err)
    }
  }

  get<T>(endpoint: string, options?: RequestOptions): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: 'GET' })
  }

  post<T>(endpoint: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: 'POST', body })
  }

  put<T>(endpoint: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: 'PUT', body })
  }

  patch<T>(endpoint: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: 'PATCH', body })
  }

  delete<T>(endpoint: string, options?: RequestOptions): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: 'DELETE' })
  }
}

export const apiClient = new ApiClient()
