import { useEffect, useState } from 'react'

/** 回傳目前視窗是否符合指定的 CSS media query，視窗大小改變時自動更新。 */
export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches)
  useEffect(() => {
    const mql = window.matchMedia(query)
    /** media query 結果改變時同步狀態。 */
    const onChange = () => setMatches(mql.matches)
    onChange()
    mql.addEventListener('change', onChange)
    return () => mql.removeEventListener('change', onChange)
  }, [query])
  return matches
}
