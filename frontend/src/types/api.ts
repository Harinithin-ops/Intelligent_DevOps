export type User = {
  id: string;
  email: string;
  role: string;
  csrf_token?: string;
  github_connected?: boolean;
};

export type Repository = {
  verified: boolean;
  id: string;
  project_id: string;
  provider: string;
  full_name: string;
  html_url: string;
  default_branch: string;
  created_at: string;
};

export type Project = {
  id: string;
  docker_image?: string | null;
  vercel_project_id?: string | null;
  vercel_repository?: string | null;
  name: string;
  description: string | null;
  health_url: string | null;
  environment: string;
  created_at: string;
  updated_at?: string | null;
  repositories: Repository[];
};

export type PaginatedProjects = {
  items: Project[];
  total: number;
  limit: number;
  offset: number;
};

export type WebhookEvent = {
  id: string;
  delivery_id: string;
  event_type: string;
  repository: string | null;
  project_id: string | null;
  action: string | null;
  actor: string | null;
  branch: string | null;
  commit_sha: string | null;
  summary: string | null;
  status: string;
  error_message: string | null;
  received_at: string;
  processed_at: string | null;
};

export type PaginatedWebhookEvents = {
  items: WebhookEvent[];
  total: number;
  limit: number;
  offset: number;
};

export type ActivityItem = {
  project_id?: string | null;
  id: string;
  kind: string;
  title: string;
  detail: string;
  actor: string | null;
  branch: string | null;
  status: string;
  timestamp: string;
};

export type ReadinessItem = {
  project_id: string;
  name: string;
  environment: string;
  repositories: number;
  health_url: string | null;
  last_probe?: string | null;
  latency_ms?: number | null;
  ready: boolean;
  checks: Array<{
    label: string;
    status: "ready" | "pending" | "failed" | "sample";
    detail: string;
  }>;
};

export type MetricPoint = {
  timestamp: string;
  value: number;
};

export type DashboardOverview = {
  environment: string;
  services: { api: string; database: string; monitoring: string };
  metrics: Record<string, number>;
  series: {
    cpu: MetricPoint[];
    memory: MetricPoint[];
    network: MetricPoint[];
    deployments: MetricPoint[];
    response_time: MetricPoint[];
  };
  attention?: { project_id: string; title: string; severity: string; kind: string; time: string }[];
  recent_activity: ActivityItem[];
  readiness: ReadinessItem[];
  demo_data: boolean;
};

export type Pipeline = {
  repository_id: string | null;
  id: string;
  project_id: string;
  name: string;
  workflow_file: string;
  branch: string;
  status: string;
  created_at: string;
};

export type PipelineRun = {
  github_url: string | null;
  id: string;
  pipeline_id: string;
  project_id: string;
  commit_sha: string | null;
  branch: string;
  trigger_source: string;
  status: string;
  test_status: string;
  security_status: string;
  duration_seconds: number | null;
  logs: string | null;
  started_at: string;
  finished_at: string | null;
};

export type DeploymentRecord = {
  id: string;
  project_id: string;
  version: string;
  commit_sha: string | null;
  strategy: string;
  traffic_percent: number;
  status: string;
  health_status: string;
  deployed_by: string | null;
  created_at: string;
};

export type MetricRecord = {
  id: string;
  project_id: string;
  source: string;
  cpu_percent: number | null;
  memory_percent: number | null;
  disk_percent: number | null;
  network_kbps: number | null;
  response_time_ms: number | null;
  error_rate: number | null;
  restart_count: number;
  http_status: number | null;
  recorded_at: string;
};

export type AlertRecord = {
  id: string;
  project_id: string;
  metric_name: string;
  threshold: number;
  observed_value: number;
  severity: string;
  status: string;
  message: string;
  triggered_at: string;
  resolved_at: string | null;
};

export type AnomalyRecord = {
  id: string;
  project_id: string;
  status: string;
  anomaly_score: number;
  explanation: string;
  metrics_snapshot: Record<string, unknown>;
  detected_at: string;
};

export type PredictionRecord = {
  id: string;
  project_id: string;
  metric_name: string;
  risk_level: string;
  forecast_window: string;
  prediction_summary: string;
  recommended_action: string;
  confidence: number;
  created_at: string;
};

export type RecoveryPolicyRecord = {
  id: string;
  project_id: string;
  name: string;
  trigger_condition: string;
  action_type: string;
  cooldown_seconds: number;
  max_retries: number;
  requires_approval: boolean;
  enabled: boolean;
};

export type RecoveryActionRecord = {
  id: string;
  project_id: string;
  action_type: string;
  status: string;
  reason: string;
  requires_approval: boolean;
  approved_by: string | null;
  result_message: string | null;
  created_at: string;
  executed_at: string | null;
};

export type SecurityScanRecord = {
  id: string;
  project_id: string;
  scanner: string;
  target: string;
  status: string;
  policy_passed: boolean;
  critical_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  summary: string | null;
  scanned_at: string;
  vulnerabilities: Array<{
    id: string;
    package_name: string;
    installed_version: string;
    fixed_version: string | null;
    cve_id: string | null;
    severity: string;
    title: string;
  }>;
};

export type IncidentRecord = {
  id: string;
  project_id: string;
  title: string;
  severity: string;
  status: string;
  root_cause: string | null;
  resolution_notes: string | null;
  detected_at: string;
  resolved_at: string | null;
};

export type CostReportRecord = {
  id: string;
  project_id: string;
  environment: string;
  is_estimate: boolean;
  estimated_monthly_usd: number;
  potential_savings_usd: number;
  cpu_avg_percent: number | null;
  memory_avg_percent: number | null;
  recommendations: string[];
  generated_at: string;
};

export type AuditLogRecord = {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  detail: string | null;
  created_at: string;
};
