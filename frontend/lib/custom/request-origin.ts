import type { NextRequest } from 'next/server';

// With AUTH_TRUST_HOST and no NEXTAUTH_URL the app answers on several addresses (the home network
// and a VPN, say), so the logout must return to the address the browser used. The standalone
// server reports its bind address (0.0.0.0) as nextUrl.origin, so the Host header is read instead.
export function requestOrigin(request: NextRequest): string {
  if (process.env.AUTH_TRUST_HOST) {
    const host = request.headers.get('x-forwarded-host') ?? request.headers.get('host');
    if (host) {
      const proto =
        request.headers.get('x-forwarded-proto') ?? request.nextUrl.protocol.replace(/:$/, '');
      return `${proto === 'https' ? 'https' : 'http'}://${host}`;
    }
  }
  return request.nextUrl.origin;
}
