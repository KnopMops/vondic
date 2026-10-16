import { getAccessToken, getRefreshToken } from '@/lib/auth.utils'
import { NextRequest, NextResponse } from 'next/server'

const PUBLIC_ROUTES = [
  '/login',
  '/register',
  '/verify',
  '/forgot-password',
  '/reset-password',
  '/download',
]
const ROOT_ROUTE = '/'
const FEED_ROUTE = '/feed'

const CSP_HEADER = [
  "default-src 'self' https://vondic.ru https://*.vondic.ru https://*.yandex.ru https://*.yandex.net",
  "connect-src 'self' https://vondic.ru https://*.vondic.ru wss://vondic.ru wss://*.vondic.ru https://*.yandex.ru https://vondic.knopusmedia.ru ws://localhost:* http://localhost:*",
  "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://smartcaptcha.yandexcloud.net",
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
  "font-src 'self' data: https://fonts.gstatic.com",
  "img-src 'self' data: blob: https:",
  "media-src 'self' blob: data: https:",
  "frame-src https://smartcaptcha.yandexcloud.net",
  "object-src 'none'",
  "base-uri 'self'",
].join('; ')

function applySecurityHeaders(res: NextResponse): NextResponse {
  res.headers.set('Content-Security-Policy', CSP_HEADER)
  res.headers.set('X-Content-Type-Options', 'nosniff')
  res.headers.set('X-Frame-Options', 'SAMEORIGIN')
  res.headers.set('Referrer-Policy', 'strict-origin-when-cross-origin')
  res.headers.set('Permissions-Policy', 'camera=(self), microphone=(self), display-capture=(self)')
  return res
}

export async function proxy(req: NextRequest) {
  const { pathname } = req.nextUrl

  if (pathname.startsWith('/video')) {
    return applySecurityHeaders(new NextResponse('Not Found', { status: 404 }))
  }

  // Bypass static, next internals, and direct oauth
  if (
    pathname.startsWith('/_next') ||
    pathname.startsWith('/api') ||
    pathname.startsWith('/oauth') ||
    pathname.startsWith('/static') ||
    pathname.includes('.')
  ) {
    const res = NextResponse.next()
    return applySecurityHeaders(res)
  }

  const accessToken = await getAccessToken(req)
  const refreshToken = await getRefreshToken(req)

  const isPublicRoute =
    PUBLIC_ROUTES.includes(pathname) ||
    pathname.startsWith('/download') ||
    pathname.startsWith('/login') ||
    pathname.startsWith('/feed/messages/anon') ||
    pathname.startsWith('/reset-verify')
  const isRootRoute = pathname === ROOT_ROUTE
  const isPublicProfile = pathname.startsWith('/feed/profile')

  // Unauthenticated user attempting to access private route
  if (!accessToken && !refreshToken) {
    if (isPublicRoute || isRootRoute || isPublicProfile) {
      const res = NextResponse.next()
      return applySecurityHeaders(res)
    }

    const url = req.nextUrl.clone()
    url.pathname = '/login'
    url.searchParams.set('returnTo', pathname + req.nextUrl.search)
    return applySecurityHeaders(NextResponse.redirect(url))
  }

  // Authenticated user attempting to access login/register routes -> send to feed
  if (
    isPublicRoute &&
    pathname !== '/verify' &&
    pathname !== '/login' &&
    !pathname.startsWith('/login') &&
    !pathname.startsWith('/download') &&
    !pathname.startsWith('/feed/messages/anon') &&
    !pathname.startsWith('/reset-verify') &&
    !isPublicProfile
  ) {
    const url = req.nextUrl.clone()
    url.pathname = FEED_ROUTE
    return applySecurityHeaders(NextResponse.redirect(url))
  }

  const res = NextResponse.next()
  return applySecurityHeaders(res)
}

export const config = {
  matcher: ['/((?!api|oauth|_next/static|_next/image|favicon.ico).*)'],
}
