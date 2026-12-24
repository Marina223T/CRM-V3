import { useCallback, useEffect, useRef, useState, type DependencyList } from 'react'
import { onDataChanged, showErrorToast, type DataDomain } from '@/lib/feedback/mutation-feedback'

export interface UseLiveResourceOptions<T> {
  initialData?: T | null
  enabled?: boolean
  errorFallback?: string
  silentError?: boolean
}

export function useLiveResource<T>(
  fetcher: () => Promise<T>,
  domains: DataDomain[],
  deps: DependencyList = [],
  options: UseLiveResourceOptions<T> = {},
) {
  const { initialData = null, enabled = true, errorFallback = 'Failed to load data', silentError = false } = options
  const [data, setData] = useState<T | null>(initialData)
  const [loading, setLoading] = useState<boolean>(enabled)
  const [error, setError] = useState<string | null>(null)
  const fetcherRef = useRef(fetcher)
  const dataRef = useRef<T | null>(initialData)
  const domainsKey = domains.join('|')
  const depsKey = JSON.stringify(deps)

  useEffect(() => {
    fetcherRef.current = fetcher
  })

  useEffect(() => {
    dataRef.current = data
  }, [data])

  const reload = useCallback(async () => {
    if (!enabled) return
    if (dataRef.current === null) {
      setLoading(true)
    }
    setError(null)
    try {
      const result = await fetcherRef.current()
      setData(result)
    } catch (err) {
      const msg = err instanceof Error ? err.message : errorFallback
      setError(msg)
      if (!silentError) {
        showErrorToast(err, errorFallback)
      }
    } finally {
      setLoading(false)
    }
  }, [enabled, errorFallback, silentError])

  useEffect(() => {
    if (!enabled) return
    let active = true
    fetcherRef
      .current()
      .then((result) => {
        if (!active) return
        setData(result)
        setError(null)
      })
      .catch((err) => {
        if (!active) return
        const msg = err instanceof Error ? err.message : errorFallback
        setError(msg)
        if (!silentError) {
          showErrorToast(err, errorFallback)
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    const domainList = (domainsKey ? domainsKey.split('|') : []) as DataDomain[]
    const unsub = onDataChanged(domainList, () => {
      void reload()
    })

    let lastFocusRefresh = 0
    const refreshOnResume = () => {
      const now = Date.now()
      if (now - lastFocusRefresh < 1000) return
      lastFocusRefresh = now
      void reload()
    }
    const handleVisible = () => {
      if (document.visibilityState === 'visible') {
        refreshOnResume()
      }
    }
    const handleFocus = () => {
      refreshOnResume()
    }
    document.addEventListener('visibilitychange', handleVisible)
    window.addEventListener('focus', handleFocus)

    return () => {
      active = false
      unsub()
      document.removeEventListener('visibilitychange', handleVisible)
      window.removeEventListener('focus', handleFocus)
    }
  }, [enabled, domainsKey, depsKey, reload, errorFallback, silentError])

  return { data, loading, error, reload, setData }
}

export function useLiveRefresh(
  domains: DataDomain[],
  onRefresh: () => void | Promise<void>,
): void {
  const refreshRef = useRef(onRefresh)
  const domainsKey = domains.join('|')

  useEffect(() => {
    refreshRef.current = onRefresh
  })

  useEffect(() => {
    const domainList = (domainsKey ? domainsKey.split('|') : []) as DataDomain[]
    const unsub = onDataChanged(domainList, () => {
      void refreshRef.current()
    })
    let lastFocusRefresh = 0
    const refreshOnResume = () => {
      const now = Date.now()
      if (now - lastFocusRefresh < 1000) return
      lastFocusRefresh = now
      void refreshRef.current()
    }
    const handleVisible = () => {
      if (document.visibilityState === 'visible') {
        refreshOnResume()
      }
    }
    const handleFocus = () => {
      refreshOnResume()
    }
    document.addEventListener('visibilitychange', handleVisible)
    window.addEventListener('focus', handleFocus)
    return () => {
      unsub()
      document.removeEventListener('visibilitychange', handleVisible)
      window.removeEventListener('focus', handleFocus)
    }
  }, [domainsKey])
}
