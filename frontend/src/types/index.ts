export interface UserProfile {
  id: string
  email: string
  full_name: string
  role: 'viewer' | 'analyst' | 'engineer' | 'approver' | 'admin'
  tenant_id: string
  tenant_name: string
  mfa_enabled: boolean
  is_active: boolean
  last_login_at?: string | null
  created_at?: string | null
}

export interface NotificationItem {
  id: string
  title: string
  message: string
  level: 'info' | 'warning' | 'critical' | 'success'
  link_path?: string | null
  is_read: boolean
  created_at: string
}

export interface OverviewResponse {
  has_data: boolean
  execution_allowed: boolean
  kpis: {
    total_incidents: number
    critical_incidents: number
    active_alerts: number
    investigations_total: number
    investigations_completed: number
    pending_approvals: number
    data_sources_total: number
    services_total: number
    logs_ingested: number
    telemetry_points: number
    trained_models: number
    unread_notifications: number
  }
  distributions: {
    incident_by_status: Record<string, number>
    incident_by_severity: Record<string, number>
    investigation_by_status: Record<string, number>
    service_health: Record<string, number>
    data_source_status: Record<string, number>
  }
  incident_trend: Array<{ date: string; count: number }>
  services: Array<{
    id: string
    name: string
    health_status: string
    health_score: number | null
    last_signal_at: string | null
  }>
  recent_activity: Array<{
    id: string
    action: string
    resource_type: string
    summary: string
    actor_email: string | null
    created_at: string
  }>
}

export interface DataSourceItem {
  id: string
  name: string
  source_type: string
  status: string
  endpoint_url?: string | null
  has_auth_configured: boolean
  schema_metadata?: Record<string, unknown> | null
  total_records: number
  last_ingested_at?: string | null
  last_error?: string | null
  created_at: string
}

export interface UploadedFileItem {
  id: string
  data_source_id?: string | null
  filename: string
  file_type: string
  data_category: string
  size_bytes: number
  sha256_checksum: string
  validation_status: string
  row_count: number
  ingested_count: number
  rejected_count: number
  pii_redactions: number
  missing_fields: string[]
  quality_report?: Record<string, unknown> | null
  preview_rows: Array<Record<string, unknown>>
  error_details?: string | null
  created_at: string
}

export interface EvidenceItem {
  id: string
  evidence_code: string
  source_type: string
  source_name?: string
  service_name?: string | null
  observed_at?: string | null
  content?: string
  observation_summary: string
  fact_type?: string
  relevance_score?: number | null
}

export interface IncidentItem {
  id: string
  incident_code: string
  title: string
  description: string
  source: string
  severity: string
  classification: string
  status: string
  affected_services: string[]
  supporting_signals: Record<string, unknown>
  detection_explanation?: string | null
  detection_method?: string | null
  confidence_score?: number | null
  is_false_positive: boolean
  false_positive_reason?: string | null
  occurred_at?: string | null
  resolved_at?: string | null
  execution_allowed: boolean
  created_at: string
  updated_at: string
  evidence?: EvidenceItem[]
  events?: Array<{
    id: string
    from_status?: string | null
    to_status: string
    actor_name?: string | null
    note?: string | null
    created_at: string
  }>
  alerts?: Array<{
    id: string
    title: string
    severity: string
    alert_type: string
    service_name: string
    detected_at: string
  }>
}

export interface HypothesisItem {
  id: string
  rank: number
  title: string
  description: string
  category?: string | null
  suspected_service?: string | null
  status: string
  confidence_score: number
  uncertainty_level: string
  supporting_evidence_ids: string[]
  supporting_evidence: EvidenceItem[]
  contradicting_evidence_ids: string[]
  contradicting_evidence: EvidenceItem[]
  counterfactual_assessment?: string | null
  missing_evidence: string[]
  reasoning?: string | null
  is_verified_fact: boolean
}

export interface InvestigationItem {
  id: string
  incident_id: string
  incident_code?: string | null
  incident_title?: string | null
  status: string
  llm_mode: string
  llm_model_used?: string | null
  llm_status?: string | null
  incident_understanding?: Record<string, unknown> | null
  log_analysis?: Record<string, unknown> | null
  metric_analysis?: Record<string, unknown> | null
  dependency_analysis?: Record<string, unknown> | null
  blast_radius?: {
    has_dependency_data?: boolean
    root_services?: string[]
    impacted_downstream?: Array<{ service: string; hop_distance: number; relationship: string }>
    upstream_dependencies?: Array<{ service: string; relationship: string }>
    total_impacted_count?: number
    impact_band?: string
    note?: string
  } | null
  timeline: Array<{
    timestamp: string
    source_type: string
    evidence_code: string
    service?: string | null
    summary: string
  }>
  missing_information: string[]
  facts: string[]
  assumptions: string[]
  summary?: string | null
  abstained: boolean
  abstain_reason?: string | null
  overall_confidence?: number | null
  uncertainty_note?: string | null
  error_message?: string | null
  started_at?: string | null
  completed_at?: string | null
  evidence: EvidenceItem[]
  hypotheses: HypothesisItem[]
  agent_executions: Array<{
    id: string
    agent_name: string
    execution_order: number
    status: string
    duration_ms?: number | null
    error_message?: string | null
    started_at: string
    completed_at?: string | null
  }>
}

export interface GraphNode {
  id: string
  type: 'incident' | 'service' | 'evidence' | 'hypothesis' | 'root_cause' | 'remediation' | string
  label: string
  metadata: Record<string, unknown>
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  label: string
  type: string
}

export interface GraphResponse {
  nodes: GraphNode[]
  edges: GraphEdge[]
  node_count: number
  edge_count: number
  blast_radius?: {
    has_dependency_data: boolean
    root_services: string[]
    impacted_downstream: Array<{ service: string; hop_distance: number; relationship: string }>
    upstream_dependencies: Array<{ service: string; relationship: string }>
    total_impacted_count: number
    propagation_paths: string[][]
    note: string
  } | null
}

export interface RemediationStrategyItem {
  id: string
  incident_id: string
  incident_code?: string | null
  incident_title?: string | null
  investigation_id: string
  hypothesis_id?: string | null
  title: string
  strategy_type: string
  description: string
  action_steps: string[]
  linked_evidence_ids: string[]
  linked_evidence: EvidenceItem[]
  is_recommended: boolean
  recommendation_reasoning: string
  uncertainty_note?: string | null
  inherent_risk_score: number
  residual_risk_score: number
  feasibility_score: number
  reversibility_score: number
  business_impact_level: string
  estimated_effort: string
  what_if_analysis: Record<string, unknown>
  execution_allowed: boolean
  risk_assessment?: {
    inherent_risk: string
    residual_risk: string
    blast_radius_impact: string
    risk_factors: Array<{ factor: string; score: number; note: string }>
    mitigations: string[]
    methodology: string
  } | null
  validation_plan?: {
    pre_checks: string[]
    post_checks: string[]
    success_criteria: string[]
    observation_window: string
  } | null
  rollback_plan?: {
    trigger_conditions: string[]
    rollback_steps: string[]
    recovery_verification: string[]
    estimated_rollback_time: string
    reversibility_notes: string
  } | null
  created_at: string
}

export interface ApprovalPackageItem {
  id: string
  incident_id: string
  incident_code?: string | null
  incident_title?: string | null
  incident_severity?: string | null
  investigation_id: string
  strategy_id: string
  strategy_title?: string | null
  strategy_type?: string | null
  status: string
  summary: string
  root_cause_summary: string
  evidence_refs: EvidenceItem[]
  risk_summary: string
  validation_summary: string
  rollback_summary: string
  execution_allowed: boolean
  created_at: string
  decisions: Array<{
    id: string
    decision: string
    reasoning: string
    decided_by_name: string
    decided_by_role: string
    execution_allowed: boolean
    decided_at: string
  }>
}

export interface MLModelItem {
  id: string
  dataset_id: string
  model_key: string
  display_name: string
  version: number
  status: string
  is_active: boolean
  target_column?: string | null
  text_column?: string | null
  feature_columns: string[]
  hyperparameters: Record<string, unknown>
  preprocessing_info: Record<string, unknown>
  train_rows: number
  test_rows: number
  error_message?: string | null
  trained_at?: string | null
  created_at: string
  latest_evaluation?: {
    id: string
    task_type: string
    metrics: Record<string, unknown>
    confusion_matrix?: { labels: string[]; matrix: number[][] } | null
    feature_importance?: Array<{ feature: string; importance: number }> | null
    class_distribution?: Record<string, number> | null
    prediction_distribution?: Record<string, unknown> | null
    evaluated_at: string
  } | null
}

export interface MLDatasetItem {
  id: string
  name: string
  filename: string
  file_type: string
  row_count: number
  column_count: number
  columns_schema: Array<{
    name: string
    dtype: string
    is_numeric: boolean
    missing_count: number
    unique_count: number
  }>
  profile_summary: Record<string, unknown>
  missing_values: Record<string, number>
  validation_status: string
  created_at: string
}

export interface AgentRunItem {
  id: string
  investigation_id: string
  investigation_status?: string | null
  llm_mode?: string | null
  incident_id: string
  incident_code?: string | null
  agent_name: string
  responsibility: string
  execution_order: number
  status: string
  input_payload?: Record<string, unknown> | null
  output_payload?: Record<string, unknown> | null
  error_message?: string | null
  retry_count: number
  duration_ms?: number | null
  started_at: string
  completed_at?: string | null
}
