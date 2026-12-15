import { createContext, useCallback, useContext, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { NewTaskDialog } from './NewTaskDialog'

interface NewTaskOptions {
  repository?: string
}

interface NewTaskContextValue {
  openNewTask: (options?: NewTaskOptions) => void
}

const NewTaskContext = createContext<NewTaskContextValue | null>(null)

export function NewTaskProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const [prefill, setPrefill] = useState<NewTaskOptions>({})

  const openNewTask = useCallback((options?: NewTaskOptions) => {
    setPrefill(options || {})
    setOpen(true)
  }, [])

  const closeNewTask = useCallback(() => setOpen(false), [])

  const value = useMemo<NewTaskContextValue>(() => ({ openNewTask }), [openNewTask])

  return (
    <NewTaskContext.Provider value={value}>
      {children}
      <NewTaskDialog open={open} onClose={closeNewTask} prefill={prefill} />
    </NewTaskContext.Provider>
  )
}

export function useNewTask(): NewTaskContextValue {
  const context = useContext(NewTaskContext)
  if (!context) throw new Error('useNewTask 必须在 NewTaskProvider 内使用')
  return context
}
