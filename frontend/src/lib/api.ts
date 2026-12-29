const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api/v1'

const TOKEN_KEY = 'eg_access_token'
const REFRESH_KEY = 'eg_refresh_token'

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setStoredTokens(accessToken: string, refreshToken?: string): void {
  try {
    localStorage.setItem(TOKEN_KEY, accessToken)
    if (refreshToken) {
      localStorage.setItem(REFRESH_KEY, refreshToken)
    }
  } catch {
    // ignore storage errors
  }
}

export function clearStoredTokens(): void {
  try {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(REFRESH_KEY)
  } catch {
    // ignore
  }
}

export class ApiError extends Error {
  status: number
  detail: string

  constructor(status: number, detail: string) {
    super(detail)
    this.status = status
    this.detail = detail
  }
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = getStoredToken()
  const headers = new Headers(options.headers || {})

  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
      credentials: 'include',
    })
  } catch (err) {
    throw new ApiError(0, `Backend service is unreachable: ${err instanceof Error ? err.message : String(err)}`)
  }

  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`
    try {
      const json = await response.json()
      if (typeof json?.detail === 'string') {
        detail = json.detail
      } else if (Array.isArray(json?.detail)) {
        detail = json.detail.map((e: { msg?: string }) => e.msg || JSON.stringify(e)).join('; ')
      }
    } catch {
      // keep fallback detail
    }
    throw new ApiError(response.status, detail)
  }

  if (response.status === 204) {
    return undefined as T
  }
  const contentType = response.headers.get('content-type') || ''
  if (contentType.includes('application/json')) {
    return (await response.json()) as T
  }
  return (await response.text()) as unknown as T
}

export function getApiBase(): string {
  return API_BASE
}
