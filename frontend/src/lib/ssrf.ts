/**
 * SSRF (Server-Side Request Forgery) protection utility for Vondic frontend.
 * Blocks private IP subnets, loopback addresses, cloud metadata (169.254.169.254),
 * and local service names from being fetched via server-side Next.js routes.
 */

const BLOCKED_HOSTNAMES = new Set([
  'localhost',
  'localhost.localdomain',
  'ip6-localhost',
  'ip6-loopback',
  'metadata.google.internal',
  'metadata.internal',
  'redis',
  'rabbitmq',
  'postgres',
  'pgbouncer',
  'minio',
  'backend',
  'webrtc',
])

function isPrivateIp(ip: string): boolean {
  // IPv4 checks
  const parts = ip.split('.').map((p) => parseInt(p, 10))
  if (parts.length === 4 && parts.every((p) => !isNaN(p) && p >= 0 && p <= 255)) {
    // 0.0.0.0/8
    if (parts[0] === 0) return true
    // 10.0.0.0/8
    if (parts[0] === 10) return true
    // 127.0.0.0/8
    if (parts[0] === 127) return true
    // 169.254.0.0/16
    if (parts[0] === 169 && parts[1] === 254) return true
    // 172.16.0.0/12
    if (parts[0] === 172 && parts[1] >= 16 && parts[1] <= 31) return true
    // 192.168.0.0/16
    if (parts[0] === 192 && parts[1] === 168) return true
    // 224.0.0.0/4 (multicast)
    if (parts[0] >= 224 && parts[0] <= 239) return true
    // 240.0.0.0/4
    if (parts[0] >= 240) return true
    return false
  }

  // IPv6 checks
  const lower = ip.toLowerCase()
  if (lower === '::1' || lower === '::' || lower.startsWith('fc') || lower.startsWith('fd') || lower.startsWith('fe80')) {
    return true
  }

  return false
}

export function isSafeUrl(rawUrl: string): { safe: boolean; error?: string } {
  if (!rawUrl || typeof rawUrl !== 'string') {
    return { safe: false, error: 'URL is required' }
  }

  try {
    const parsed = new URL(rawUrl.trim())
    const protocol = parsed.protocol.toLowerCase()
    if (protocol !== 'http:' && protocol !== 'https:') {
      return { safe: false, error: 'Only http and https protocols are permitted' }
    }

    const host = parsed.hostname.toLowerCase().replace(/^\.+|\.+$/g, '')
    if (BLOCKED_HOSTNAMES.has(host) || host.endsWith('.local') || host.endsWith('.internal')) {
      return { safe: false, error: `Access to internal host '${host}' is blocked` }
    }

    if (isPrivateIp(host)) {
      return { safe: false, error: `Access to private IP '${host}' is blocked` }
    }

    return { safe: true }
  } catch {
    return { safe: false, error: 'Malformed URL' }
  }
}
