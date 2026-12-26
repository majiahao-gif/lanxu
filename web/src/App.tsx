import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import MainLayout from './layouts/MainLayout'
import LoginPage from './pages/LoginPage'
import RequireAuth from './components/RequireAuth'
import ErrorBoundary from './components/ErrorBoundary'

const HomePage = lazy(() => import('./pages/HomePage'))
const ModelConfigPage = lazy(() => import('./pages/ModelConfigPage'))
const KnowledgeBasePage = lazy(() => import('./pages/KnowledgeBasePage'))
const KnowledgeDetailPage = lazy(() => import('./pages/KnowledgeDetailPage'))
const ImagePage = lazy(() => import('./pages/ImagePage'))
const ChatPage = lazy(() => import('./pages/ChatPage'))
const GroupChatPage = lazy(() => import('./pages/GroupChatPage'))
const AgentTaskPage = lazy(() => import('./pages/AgentTaskPage'))
const NotifyChannelPage = lazy(() => import('./pages/NotifyChannelPage'))
const AgentConfigPage = lazy(() => import('./pages/AgentConfigPage'))
const SkillPage = lazy(() => import('./pages/SkillPage'))
const ToolConfigPage = lazy(() => import('./pages/ToolConfigPage'))
const SearchPage = lazy(() => import('./pages/SearchPage'))
const FavoritesPage = lazy(() => import('./pages/FavoritesPage'))
const ProfilePage = lazy(() => import('./pages/ProfilePage'))
const SharePage = lazy(() => import('./pages/SharePage'))
const ReportSharePage = lazy(() => import('./pages/ReportSharePage'))
const JoinGroupPage = lazy(() => import('./pages/JoinGroupPage'))
const LifePage = lazy(() => import("./pages/LifePage"))
const GraphPage = lazy(() => import('./pages/GraphPage'))
const MemoryPage = lazy(() => import('./pages/MemoryPage'))
const ResearchPage = lazy(() => import('./pages/ResearchPage'))
const TracesPage = lazy(() => import('./pages/TracesPage'))

// 阶段1：登录页 + 路由守卫；主布局需登录后访问
export default function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/s/:token" element={<Suspense fallback={<div role="status">加载中…</div>}><SharePage /></Suspense>} />
          <Route path="/r/:token" element={<Suspense fallback={<div role="status">加载中…</div>}><ReportSharePage /></Suspense>} />
          <Route path="/groups/join/:code" element={<Suspense fallback={<div role="status">加载中…</div>}><JoinGroupPage /></Suspense>} />
          <Route
            path="/"
            element={
              <RequireAuth>
                <MainLayout />
              </RequireAuth>
            }
          >
            <Route index element={<Navigate to="/life" replace />} />
            <Route path="overview" element={<Suspense fallback={<div role="status">加载中…</div>}><HomePage /></Suspense>} />
            <Route path="life" element={<Suspense fallback={<div>正在加载工作台…</div>}><LifePage /></Suspense>} />
            <Route path="chat" element={<Suspense fallback={<div role="status">加载中…</div>}><ChatPage /></Suspense>} />
            <Route path="group-chat" element={<Suspense fallback={<div role="status">加载中…</div>}><GroupChatPage /></Suspense>} />
            <Route path="research" element={<Suspense fallback={<div role="status">加载中…</div>}><ResearchPage /></Suspense>} />
            <Route path="agent-tasks" element={<Suspense fallback={<div role="status">加载中…</div>}><AgentTaskPage /></Suspense>} />
            <Route path="knowledge" element={<Suspense fallback={<div role="status">加载中…</div>}><KnowledgeBasePage /></Suspense>} />
            <Route path="knowledge-bases/:kbId" element={<Suspense fallback={<div role="status">加载中…</div>}><KnowledgeDetailPage /></Suspense>} />
            <Route path="images" element={<Suspense fallback={<div role="status">加载中…</div>}><ImagePage /></Suspense>} />
            <Route path="memory" element={<Suspense fallback={<div role="status">加载中…</div>}><MemoryPage /></Suspense>} />
            <Route path="graph" element={<Suspense fallback={<div role="status">加载中…</div>}><GraphPage /></Suspense>} />
            <Route path="search" element={<Suspense fallback={<div role="status">加载中…</div>}><SearchPage /></Suspense>} />
            <Route path="favorites" element={<Suspense fallback={<div role="status">加载中…</div>}><FavoritesPage /></Suspense>} />
            <Route path="traces" element={<Suspense fallback={<div role="status">加载中…</div>}><TracesPage /></Suspense>} />
            <Route path="profile" element={<Suspense fallback={<div role="status">加载中…</div>}><ProfilePage /></Suspense>} />
            <Route path="settings/models" element={<Suspense fallback={<div role="status">加载中…</div>}><ModelConfigPage /></Suspense>} />
            <Route path="settings/agent" element={<Suspense fallback={<div role="status">加载中…</div>}><AgentConfigPage /></Suspense>} />
            <Route path="settings/skills" element={<Suspense fallback={<div role="status">加载中…</div>}><SkillPage /></Suspense>} />
            <Route path="settings/tools" element={<Suspense fallback={<div role="status">加载中…</div>}><ToolConfigPage /></Suspense>} />
            <Route path="settings/notify" element={<Suspense fallback={<div role="status">加载中…</div>}><NotifyChannelPage /></Suspense>} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </ErrorBoundary>
  )
}
