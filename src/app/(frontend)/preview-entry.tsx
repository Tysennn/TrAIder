'use client'

import { useState } from 'react'
import AuthScreen from './auth-screen'
import Dashboard from './dashboard'

export default function PreviewEntry() {
  const [open, setOpen] = useState(false)
  return open
    ? <Dashboard onExitPreview={() => { setOpen(false); window.scrollTo(0, 0) }} />
    : <AuthScreen onPreviewLogin={() => { setOpen(true); window.scrollTo(0, 0) }} />
}
