import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { fetchVisibility, getMe, logout, type Me, type VisibilityMap } from './api'

type AuthContextType = {
  user: Me | null
  setUser: (u: Me | null) => void
  loginVisible: boolean
  setLoginVisible: (v: boolean) => void
  signOut: () => Promise<void>
  visibility: VisibilityMap | null
  refreshVisibility: () => Promise<void>
}

const AuthContext = createContext<AuthContextType | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<Me | null>(null)
  const [loginVisible, setLoginVisible] = useState(false)
  const [visibility, setVisibility] = useState<VisibilityMap | null>(null)
  const readyRef = useRef(false)

  useEffect(() => {
    const onAuthRequired = () => {
      if (!readyRef.current) return
      setUser(null)
      setLoginVisible(true)
    }
    window.addEventListener('auth:required', onAuthRequired as EventListener)
    return () => window.removeEventListener('auth:required', onAuthRequired as EventListener)
  }, [])

  useEffect(() => {
    // Try fetch current user on mount
    getMe()
      .then(async (u) => {
        setUser(u)
        try {
          const vis = await fetchVisibility()
          setVisibility(vis)
        } catch {
          setVisibility(null)
        }
      })
      .catch(() => {
        setUser(null)
        setVisibility(null)
        // 保持欢迎页默认收起登录区，由“开始使用”按钮触发展开
        setLoginVisible(false)
      })
      .finally(() => {
        readyRef.current = true
      })
  }, [])

  const refreshVisibility = useCallback(async () => {
    if (!user) {
      setVisibility(null)
      return
    }
    try {
      const vis = await fetchVisibility()
      setVisibility(vis)
    } catch {
      setVisibility(null)
    }
  }, [user])

  useEffect(() => {
    if (!user) {
      setVisibility(null)
      return
    }
    refreshVisibility()
  }, [user, refreshVisibility])

  const signOut = async () => {
    try {
      await logout()
    } finally {
      setUser(null)
      setVisibility(null)
      setLoginVisible(true)
    }
  }

  const value = useMemo<AuthContextType>(
    () => ({ user, setUser, loginVisible, setLoginVisible, signOut, visibility, refreshVisibility }),
    [user, loginVisible, visibility, refreshVisibility]
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextType {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within <AuthProvider>')
  return ctx
}
