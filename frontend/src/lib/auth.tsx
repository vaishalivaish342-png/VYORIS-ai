import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { apiRequest, clearStoredTokens, getStoredToken, setStoredTokens } from './api'
import type { UserProfile } from '../types'

interface AuthContextValue {
  user: UserProfile | null
  loading: boolean
  login: (email: string, password: string, mfaCode?: string) => Promise<UserProfile>
  register: (payload: {
    full_name: string
    email: string
    password: string
    workspace_name: string
  }) => Promise<UserProfile>
  logout: () => Promise<void>
  refreshUser: () => Promise<void>
  hasRole: (...roles: Array<UserProfile['role']>) => boolean
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null)
  const [loading, setLoading] = useState<boolean>(true)

  const refreshUser = useCallback(async () => {
    const token = getStoredToken()
    if (!token) {
      setUser(null)
      setLoading(false)
      return
    }
    try {
      const me = await apiRequest<UserProfile>('/auth/me')
      setUser(me)
    } catch {
      clearStoredTokens()
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refreshUser()
  }, [refreshUser])

  const login = useCallback(async (email: string, password: string, mfaCode?: string) => {
    const res = await apiRequest<{
      access_token: string
      refresh_token: string
      user: UserProfile
    }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password, mfa_code: mfaCode || undefined }),
    })
    setStoredTokens(res.access_token, res.refresh_token)
    setUser(res.user)
    return res.user
  }, [])

  const register = useCallback(
    async (payload: { full_name: string; email: string; password: string; workspace_name: string }) => {
      const res = await apiRequest<{
        access_token: string
        refresh_token: string
        user: UserProfile
      }>('/auth/register', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      setStoredTokens(res.access_token, res.refresh_token)
      setUser(res.user)
      return res.user
    },
    [],
  )

  const logout = useCallback(async () => {
    try {
      await apiRequest('/auth/logout', { method: 'POST' })
    } catch {
      // proceed clearing local state regardless
    }
    clearStoredTokens()
    setUser(null)
  }, [])

  const hasRole = useCallback(
    (...roles: Array<UserProfile['role']>) => {
      if (!user) return false
      if (user.role === 'admin') return true
      return roles.includes(user.role)
    },
    [user],
  )

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser, hasRole }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider')
  }
  return ctx
}
