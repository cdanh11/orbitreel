import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import './index.css'
import App from './App.tsx'
import { StealthProvider } from './components/StealthContext'
import { ToastProvider } from './components/ToastProvider'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <StealthProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </StealthProvider>
    </BrowserRouter>
  </StrictMode>,
)
