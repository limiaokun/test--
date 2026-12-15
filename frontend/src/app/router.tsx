import { Navigate, Route, Routes } from 'react-router-dom'
import { AuthGate } from '../components/common/AuthGate'
import { ConsoleLayout } from '../layouts/ConsoleLayout'
import { AdvancedPage } from '../pages/Advanced'
import { AgentsPage } from '../pages/Agents'
import { AuditPage } from '../pages/Audit'
import { ContextPage } from '../pages/Context'
import { CostsPage } from '../pages/Costs'
import { DashboardPage } from '../pages/Dashboard'
import { DecisionsPage } from '../pages/Decisions'
import { FleetPage } from '../pages/Fleet'
import { HomePage } from '../pages/Home'
import { InboxPage } from '../pages/Inbox'
import { IntegrationsPage } from '../pages/Integrations'
import { LoginPage } from '../pages/Login'
import { MonitoringPage } from '../pages/Monitoring'
import { OnboardingPage } from '../pages/Onboarding'
import { OrchestrationsPage } from '../pages/Orchestrations'
import { PlansPage } from '../pages/Plans'
import { SkillsPage } from '../pages/Skills'
import { WorkflowsPage } from '../pages/Workflows'
import { ProjectsPage } from '../pages/Projects'
import { QueuePage } from '../pages/Queue'
import { RequirementsPage } from '../pages/Requirements'
import { SimpleRepositoriesPage } from '../pages/SimpleRepositories'
import { SimpleSettingsPage } from '../pages/SimpleSettings'
import { SimpleTasksPage } from '../pages/SimpleTasks'
import { TaskDetailPage } from '../pages/TaskDetail'
import { TasksPage } from '../pages/Tasks'
import { TeamPage } from '../pages/Team'
import { TeamDetailPage } from '../pages/TeamDetail'
import { UsagePage } from '../pages/Usage'
import { TestCasesPage } from '../pages/validation/TestCases'
import { TestRunsPage } from '../pages/validation/TestRuns'
import { TestSuitesPage } from '../pages/validation/TestSuites'
import { ValidationOverviewPage } from '../pages/validation/ValidationOverview'

export function AppRouter() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/onboarding" element={<OnboardingPage />} />
      <Route
        element={
          <AuthGate>
            <ConsoleLayout />
          </AuthGate>
        }
      >
        <Route index element={<HomePage />} />
        <Route path="/inbox" element={<InboxPage />} />
        <Route path="/tasks" element={<SimpleTasksPage />} />
        <Route path="/tasks/technical" element={<TasksPage />} />
        <Route path="/tasks/:taskId" element={<TaskDetailPage />} />
        <Route path="/team" element={<TeamPage />} />
        <Route path="/team/:templateId" element={<TeamDetailPage />} />
        <Route path="/usage" element={<UsagePage />} />
        <Route path="/repositories" element={<SimpleRepositoriesPage />} />
        <Route path="/settings" element={<SimpleSettingsPage />} />
        <Route path="/advanced" element={<AdvancedPage />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/requirements" element={<RequirementsPage />} />
        <Route path="/context" element={<ContextPage />} />
        <Route path="/plans" element={<PlansPage />} />
        <Route path="/decisions" element={<DecisionsPage />} />
        <Route path="/agents" element={<AgentsPage />} />
        <Route path="/skills" element={<SkillsPage />} />
        <Route path="/orchestrations" element={<OrchestrationsPage />} />
        <Route path="/workflows" element={<WorkflowsPage />} />
        <Route path="/integrations" element={<IntegrationsPage />} />
        <Route path="/fleet" element={<FleetPage />} />
        <Route path="/validation" element={<ValidationOverviewPage />} />
        <Route path="/validation/suites" element={<TestSuitesPage />} />
        <Route path="/validation/suites/:suiteId" element={<TestSuitesPage />} />
        <Route path="/validation/cases" element={<TestCasesPage />} />
        <Route path="/validation/cases/:caseId" element={<TestCasesPage />} />
        <Route path="/validation/runs" element={<TestRunsPage />} />
        <Route path="/validation/runs/:runId" element={<TestRunsPage />} />
        <Route path="/queue" element={<QueuePage />} />
        <Route path="/monitoring" element={<MonitoringPage />} />
        <Route path="/costs" element={<CostsPage />} />
        <Route path="/audit" element={<AuditPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
