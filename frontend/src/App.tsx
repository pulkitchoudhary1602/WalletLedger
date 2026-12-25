import { createBrowserRouter, RouterProvider } from 'react-router'
import { MotionConfig } from 'motion/react'
import { Layout } from './components/Layout'
import { ToastProvider } from './components/Toast'
import { WalletsPage } from './pages/WalletsPage'
import { WalletPage } from './pages/WalletPage'
import { AuditPage } from './pages/AuditPage'
import { NotFoundPage } from './pages/NotFoundPage'

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: '/', element: <WalletsPage /> },
      { path: '/wallets/:id', element: <WalletPage /> },
      { path: '/audit', element: <AuditPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])

export function App() {
  return (
    // reducedMotion="user": Motion skips movement when the system asks for it.
    <MotionConfig reducedMotion="user">
      <ToastProvider>
        <RouterProvider router={router} />
      </ToastProvider>
    </MotionConfig>
  )
}
