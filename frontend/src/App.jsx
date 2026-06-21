import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { ToastProvider } from './context/ToastContext'
import Layout from './components/layout/Layout'
import Dashboard from './pages/Dashboard'
import Upload from './pages/Upload'
import GraphList from './pages/GraphList'
import GraphDetail from './pages/GraphDetail'
import Chat from './pages/Chat'
import History from './pages/History'
import RAGInspector from './pages/RAGInspector'

export default function App() {
  return (
    <ToastProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<Dashboard />} />
            <Route path="upload" element={<Upload />} />
            <Route path="graphs" element={<GraphList />} />
            <Route path="graphs/:kgId" element={<GraphDetail />} />
            <Route path="chat" element={<Chat />} />
            <Route path="rag-inspector" element={<RAGInspector />} />
            <Route path="history" element={<History />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </ToastProvider>
  )
}
