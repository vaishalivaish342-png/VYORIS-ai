import React, { useEffect, useRef, useState } from 'react'
import { BrainCircuit, CheckCircle2, Play, Upload } from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorBanner,
  PageHeader,
  PageSkeleton,
  StatusBadge,
  Tabs,
} from '../components/ui/Primitives'
import { apiRequest } from '../lib/api'
import { formatDateTime } from '../lib/utils'
import type { MLDatasetItem, MLModelItem } from '../types'

interface RegistryResponse {
  catalog: Array<{
    model_key: string
    display_name: string
    purpose: string
    task_type: string
    requires_target: boolean
    workflow_status: string
    active_version: number | null
    active_model_id: string | null
    total_runs: number
  }>
  datasets: MLDatasetItem[]
  models: MLModelItem[]
}

export default function MLTrainingCenterPage() {
  const [tab, setTab] = useState('models')
  const [registry, setRegistry] = useState<RegistryResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  // Upload dataset
  const fileRef = useRef<HTMLInputElement>(null)
  const [dsFile, setDsFile] = useState<File | null>(null)
  const [dsName, setDsName] = useState('')
  const [uploading, setUploading] = useState(false)

  // Train form
  const [modelKey, setModelKey] = useState('isolation_forest')
  const [datasetId, setDatasetId] = useState('')
  const [targetCol, setTargetCol] = useState('')
  const [textCol, setTextCol] = useState('')
  const [featureCols, setFeatureCols] = useState<string[]>([])
  const [testSize, setTestSize] = useState(0.2)
  const [training, setTraining] = useState(false)

  // Inference
  const [inferModelId, setInferModelId] = useState('')
  const [inferJson, setInferJson] = useState('{}')
  const [inferResult, setInferResult] = useState<Record<string, unknown> | null>(null)
  const [inferring, setInferring] = useState(false)

  const autoSelectDefaults = (ds: MLDatasetItem | null, mk: string) => {
    if (!ds) {
      setFeatureCols([])
      setTargetCol('')
      setTextCol('')
      return
    }
    const targetCandidates = ['incident_category', 'category', 'label', 'severity_label', 'severity', 'target']
    const regCandidates = ['risk_score', 'score', 'target']
    const textCandidates = ['log_message', 'message', 'text', 'log_text', 'description']
    const excludeFromFeatures = new Set(['is_anomaly', 'risk_score', 'incident_category', 'category', 'label', 'severity_label', 'id'])

    const numCols = ds.columns_schema.filter((c) => c.is_numeric && !excludeFromFeatures.has(c.name)).map((c) => c.name)
    const allNumCols = ds.columns_schema.filter((c) => c.is_numeric).map((c) => c.name)

    if (mk === 'isolation_forest') {
      setTargetCol('')
      setTextCol('')
      setFeatureCols(numCols.length > 0 ? numCols : allNumCols)
    } else if (mk === 'random_forest_classifier') {
      const tgt = ds.columns_schema.find((c) => targetCandidates.includes(c.name))?.name || ''
      setTargetCol(tgt)
      setTextCol('')
      setFeatureCols(numCols.filter((c) => c !== tgt))
    } else if (mk === 'tfidf_logistic_regression') {
      const tgt = ds.columns_schema.find((c) => targetCandidates.includes(c.name))?.name || ''
      const txt = ds.columns_schema.find((c) => textCandidates.includes(c.name))?.name || ''
      setTargetCol(tgt)
      setTextCol(txt)
      setFeatureCols([])
    } else if (mk === 'random_forest_regressor') {
      const tgt = ds.columns_schema.find((c) => c.is_numeric && regCandidates.includes(c.name))?.name
        || ds.columns_schema.find((c) => c.is_numeric)?.name
        || ''
      setTargetCol(tgt)
      setTextCol('')
      setFeatureCols(numCols.filter((c) => c !== tgt))
    }
  }

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await apiRequest<RegistryResponse>('/ml/registry')
      setRegistry(res)
      if (res.datasets.length > 0 && !datasetId) {
        const bestDs = res.datasets.find((d) => d.row_count >= 10) || res.datasets[0]
        setDatasetId(bestDs.id)
        autoSelectDefaults(bestDs, modelKey)
      }
      const firstTrained = res.models.find((m) => m.status === 'trained')
      if (firstTrained && !inferModelId) setInferModelId(firstTrained.id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load ML registry.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  const selectedDataset = registry?.datasets.find((d) => d.id === datasetId) || null

  const handleUploadDataset = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!dsFile) {
      setError('Select a CSV or XLSX dataset file.')
      return
    }
    setUploading(true)
    setError(null)
    setNotice(null)
    try {
      const form = new FormData()
      form.append('file', dsFile)
      if (dsName.trim()) form.append('dataset_name', dsName.trim())
      const ds = await apiRequest<MLDatasetItem>('/ml/datasets/upload', { method: 'POST', body: form })
      setNotice(`Dataset '${ds.name}' uploaded and profiled (${ds.row_count} rows × ${ds.column_count} columns).`)
      setDsFile(null)
      setDsName('')
      setDatasetId(ds.id)
      autoSelectDefaults(ds, modelKey)
      if (fileRef.current) fileRef.current.value = ''
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Dataset upload failed.')
    } finally {
      setUploading(false)
    }
  }

  const toggleFeature = (col: string) => {
    setFeatureCols((prev) => (prev.includes(col) ? prev.filter((c) => c !== col) : [...prev, col]))
  }

  const handleTrain = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!datasetId || !selectedDataset) {
      setError('Upload and select a valid training dataset first.')
      return
    }
    if (selectedDataset.row_count < 10) {
      setError(`Selected dataset '${selectedDataset.name}' only has ${selectedDataset.row_count} rows (minimum 10 required). Choose a larger dataset like ml_01_isolation_forest_telemetry or 06_ml_training_dataset.`)
      return
    }
    if (modelKey !== 'tfidf_logistic_regression' && featureCols.length === 0) {
      setError('Select at least one feature column below (highlighted in purple), or click "Select all numeric".')
      return
    }
    if (modelKey === 'tfidf_logistic_regression' && (!textCol || !targetCol)) {
      setError('Select both a Text Column and a distinct Target Column for TF-IDF + Logistic Regression.')
      return
    }
    if ((modelKey === 'random_forest_classifier' || modelKey === 'random_forest_regressor') && !targetCol) {
      setError('Select a Target Column before training.')
      return
    }
    setTraining(true)
    setError(null)
    setNotice(null)
    try {
      const m = await apiRequest<MLModelItem>('/ml/train', {
        method: 'POST',
        body: JSON.stringify({
          dataset_id: datasetId,
          model_key: modelKey,
          feature_columns: featureCols,
          target_column: targetCol || null,
          text_column: textCol || null,
          test_size: testSize,
        }),
      })
      setNotice(`Trained ${m.display_name} v${m.version} on genuine dataset split (${m.train_rows} train / ${m.test_rows} test).`)
      setInferModelId(m.id)
      await load()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Model training failed.')
    } finally {
      setTraining(false)
    }
  }

  const handlePredict = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!inferModelId) return
    let parsed: Record<string, unknown>
    try {
      parsed = JSON.parse(inferJson)
    } catch (err) {
      setError(`Invalid inference JSON: ${err instanceof Error ? err.message : String(err)}`)
      return
    }
    setInferring(true)
    setError(null)
    try {
      const res = await apiRequest<Record<string, unknown>>(`/ml/models/${inferModelId}/predict`, {
        method: 'POST',
        body: JSON.stringify({ inputs: parsed }),
      })
      setInferResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Inference failed.')
    } finally {
      setInferring(false)
    }
  }

  if (loading) return <PageSkeleton />

  const trainedModels = (registry?.models || []).filter((m) => m.status === 'trained')

  return (
    <div>
      <PageHeader
        title="ML Training Center"
        description="Genuine scikit-learn training, leakage-safe train/test evaluation, persistence, versioning, and inference. Models without data remain NOT TRAINED."
      />

      {error && <ErrorBanner message={error} onRetry={load} />}
      {notice && (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
          <span>{notice}</span>
        </div>
      )}

      {/* 4 Model Catalog Cards */}
      <div className="mb-5 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {(registry?.catalog || []).map((c) => (
          <Card key={c.model_key} className="p-4">
            <div className="flex items-start justify-between gap-2">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-50 text-brand-600">
                <BrainCircuit className="h-4.5 w-4.5" />
              </div>
              <StatusBadge status={c.workflow_status} />
            </div>
            <h4 className="mt-3 text-sm font-semibold text-navy-900">{c.display_name}</h4>
            <p className="mt-1 text-[11px] text-navy-400">{c.purpose}</p>
            <p className="mt-2 text-[11px] text-navy-500">
              {c.active_version ? `Active: v${c.active_version}` : 'No model has been trained.'} · {c.total_runs} run(s)
            </p>
          </Card>
        ))}
      </div>

      <Tabs
        active={tab}
        onChange={setTab}
        tabs={[
          { id: 'models', label: 'Train & Evaluate' },
          { id: 'datasets', label: 'Datasets', count: registry?.datasets.length || 0 },
          { id: 'registry', label: 'Model Registry & Metrics', count: registry?.models.length || 0 },
          { id: 'inference', label: 'Inference', count: trainedModels.length },
        ]}
      />

      {tab === 'models' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-5">
          <Card className="lg:col-span-2">
            <CardHeader title="1. Upload Training Dataset" subtitle="CSV or XLSX with real rows (min 10 rows)" />
            <form onSubmit={handleUploadDataset} className="p-5 space-y-4">
              <input
                type="text"
                value={dsName}
                onChange={(e) => setDsName(e.target.value)}
                placeholder="Dataset name (optional)"
                className="w-full rounded-xl border border-[#DFDAEE] px-3 py-2 text-sm"
              />
              <input
                ref={fileRef}
                type="file"
                accept=".csv,.xlsx,.xls"
                onChange={(e) => setDsFile(e.target.files?.[0] || null)}
                className="block w-full text-xs file:mr-3 file:rounded-lg file:border-0 file:bg-brand-500 file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-white"
              />
              <Button type="submit" loading={uploading}>
                <Upload className="h-4 w-4" /> Upload &amp; Profile Dataset
              </Button>
              <p className="text-[11px] text-navy-400">
                Need sample CSVs?{' '}
                <a href="/downloads/ml-datasets.html" target="_blank" rel="noreferrer" className="font-medium text-brand-600 hover:underline">
                  Download ML training datasets
                </a>
              </p>
            </form>
          </Card>

          <Card className="lg:col-span-3">
            <CardHeader title="2. Configure & Train Pipeline" subtitle="Leakage-safe train/test split; preprocessing fitted on train set only" />
            <form onSubmit={handleTrain} className="p-5 space-y-4 text-xs">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block font-medium text-navy-700">Model Workflow</label>
                  <select
                    value={modelKey}
                    onChange={(e) => {
                      const nextKey = e.target.value
                      setModelKey(nextKey)
                      autoSelectDefaults(selectedDataset, nextKey)
                    }}
                    className="w-full rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-sm"
                  >
                    {(registry?.catalog || []).map((c) => (
                      <option key={c.model_key} value={c.model_key}>{c.display_name}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-medium text-navy-700">Dataset</label>
                  <select
                    value={datasetId}
                    onChange={(e) => {
                      const nextId = e.target.value
                      setDatasetId(nextId)
                      const nextDs = registry?.datasets.find((d) => d.id === nextId) || null
                      autoSelectDefaults(nextDs, modelKey)
                    }}
                    className="w-full rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-sm"
                  >
                    <option value="">Select dataset...</option>
                    {(registry?.datasets || []).map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name} ({d.row_count} rows{d.row_count < 10 ? ' — too small' : ''})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {selectedDataset && (
                <>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                    {modelKey !== 'isolation_forest' && (
                      <div>
                        <label className="mb-1 block font-medium text-navy-700">Target Column</label>
                        <select
                          value={targetCol}
                          onChange={(e) => setTargetCol(e.target.value)}
                          className="w-full rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-xs"
                        >
                          <option value="">Select target...</option>
                          {selectedDataset.columns_schema.map((col) => (
                            <option key={col.name} value={col.name}>
                              {col.name} ({col.is_numeric ? 'numeric' : 'text/cat'})
                            </option>
                          ))}
                        </select>
                      </div>
                    )}
                    {modelKey === 'tfidf_logistic_regression' && (
                      <div>
                        <label className="mb-1 block font-medium text-navy-700">Text Column</label>
                        <select
                          value={textCol}
                          onChange={(e) => setTextCol(e.target.value)}
                          className="w-full rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-xs"
                        >
                          <option value="">Select text column...</option>
                          {selectedDataset.columns_schema.map((col) => (
                            <option key={col.name} value={col.name}>{col.name}</option>
                          ))}
                        </select>
                      </div>
                    )}
                    <div>
                      <label className="mb-1 block font-medium text-navy-700">Test Split ({Math.round(testSize * 100)}%)</label>
                      <input
                        type="range"
                        min={0.1}
                        max={0.4}
                        step={0.05}
                        value={testSize}
                        onChange={(e) => setTestSize(Number(e.target.value))}
                        className="w-full mt-2 accent-brand-500"
                      />
                    </div>
                  </div>

                  {modelKey !== 'tfidf_logistic_regression' && (
                    <div>
                      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                        <label className="font-medium text-navy-700">
                          Feature Columns <span className="text-brand-600">({featureCols.length} selected)</span>
                        </label>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() =>
                              setFeatureCols(
                                selectedDataset.columns_schema
                                  .filter((c) => c.is_numeric && c.name !== targetCol)
                                  .map((c) => c.name),
                              )
                            }
                            className="text-[11px] font-medium text-brand-600 hover:underline"
                          >
                            Select all numeric
                          </button>
                          <button
                            type="button"
                            onClick={() => setFeatureCols([])}
                            className="text-[11px] text-navy-400 hover:underline"
                          >
                            Clear
                          </button>
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {selectedDataset.columns_schema.map((col) => (
                          <button
                            key={col.name}
                            type="button"
                            onClick={() => toggleFeature(col.name)}
                            className={`rounded-lg border px-2.5 py-1 text-xs transition-colors ${featureCols.includes(col.name) ? 'border-brand-500 bg-brand-500 text-white' : 'border-[#DFDAEE] bg-white text-navy-600 hover:bg-lavender-50'}`}
                          >
                            {col.name} <span className="opacity-70">({col.is_numeric ? 'num' : 'cat'})</span>
                          </button>
                        ))}
                      </div>
                      <p className="mt-1 text-[11px] text-navy-400">
                        Click columns to toggle. Selected features are highlighted in purple.
                      </p>
                    </div>
                  )}
                </>
              )}

              <Button type="submit" loading={training} disabled={!datasetId}>
                <Play className="h-4 w-4" /> Train &amp; Evaluate Model
              </Button>
            </form>
          </Card>
        </div>
      )}

      {tab === 'datasets' && (
        <Card>
          <CardHeader title="Uploaded ML Datasets" subtitle="Profiles computed directly from uploaded CSV/XLSX files" />
          <div className="p-5">
            {!registry?.datasets.length ? (
              <EmptyState title="No datasets uploaded" description="Upload a valid CSV or XLSX file in the Train & Evaluate tab." />
            ) : (
              <div className="space-y-3">
                {registry.datasets.map((d) => (
                  <div key={d.id} className="rounded-xl border border-[#EAE6F6] p-4 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="text-sm font-semibold text-navy-900">{d.name}</p>
                        <p className="text-navy-400">{d.filename} · {d.row_count} rows × {d.column_count} cols · {formatDateTime(d.created_at)}</p>
                      </div>
                      <StatusBadge status={d.validation_status} />
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {d.columns_schema.map((c) => (
                        <Badge key={c.name} tone="neutral">
                          {c.name} ({c.dtype}, {c.missing_count} null)
                        </Badge>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>
      )}

      {tab === 'registry' && (
        <div className="space-y-4">
          {!registry?.models.length ? (
            <Card className="p-8">
              <EmptyState title="No model has been trained." description="Upload a dataset and train one of the four supported scikit-learn pipelines." />
            </Card>
          ) : (
            registry.models.map((m) => (
              <Card key={m.id}>
                <CardHeader
                  title={`${m.display_name} v${m.version}`}
                  subtitle={`Train: ${m.train_rows} · Test: ${m.test_rows} · ${formatDateTime(m.trained_at || m.created_at)}`}
                  action={
                    <div className="flex items-center gap-2">
                      {m.is_active && <Badge tone="brand">Active</Badge>}
                      <StatusBadge status={m.status} />
                    </div>
                  }
                />
                <div className="p-5 text-xs space-y-4">
                  {m.error_message && (
                    <p className="rounded-lg bg-rose-50 px-3 py-2 text-rose-700">{m.error_message}</p>
                  )}
                  {m.latest_evaluation && (
                    <>
                      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                        {Object.entries(m.latest_evaluation.metrics)
                          .filter(([, v]) => typeof v === 'number')
                          .map(([k, v]) => (
                            <div key={k} className="rounded-xl bg-lavender-50 p-3">
                              <p className="uppercase text-[10px] text-navy-400">{k.replace(/_/g, ' ')}</p>
                              <p className="mt-1 text-lg font-semibold text-navy-900">{String(v)}</p>
                            </div>
                          ))}
                      </div>

                      {m.latest_evaluation.feature_importance && m.latest_evaluation.feature_importance.length > 0 && (
                        <div className="h-56">
                          <p className="mb-2 font-semibold text-navy-800">Feature Importance / Top Weights</p>
                          <ResponsiveContainer width="100%" height="100%">
                            <BarChart data={m.latest_evaluation.feature_importance.slice(0, 10)} layout="vertical">
                              <CartesianGrid strokeDasharray="3 3" stroke="#EFECF8" />
                              <XAxis type="number" tick={{ fontSize: 10 }} />
                              <YAxis type="category" dataKey="feature" width={130} tick={{ fontSize: 10 }} />
                              <Tooltip />
                              <Bar dataKey="importance" fill="#6D4AFF" radius={[0, 4, 4, 0]} />
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      )}

                      {m.latest_evaluation.confusion_matrix && (
                        <div className="overflow-x-auto">
                          <p className="mb-2 font-semibold text-navy-800">Confusion Matrix</p>
                          <table className="border-collapse text-[11px]">
                            <thead>
                              <tr>
                                <th className="border p-2 bg-lavender-50">Actual \ Pred</th>
                                {m.latest_evaluation.confusion_matrix.labels.map((lbl) => (
                                  <th key={lbl} className="border p-2 bg-lavender-50">{lbl}</th>
                                ))}
                              </tr>
                            </thead>
                            <tbody>
                              {m.latest_evaluation.confusion_matrix.matrix.map((row, i) => (
                                <tr key={i}>
                                  <td className="border p-2 font-semibold bg-lavender-50">{m.latest_evaluation!.confusion_matrix!.labels[i]}</td>
                                  {row.map((cell, j) => (
                                    <td key={j} className="border p-2 text-center font-mono">{cell}</td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </>
                  )}
                </div>
              </Card>
            ))
          )}
        </div>
      )}

      {tab === 'inference' && (
        <Card>
          <CardHeader title="Run Supporting Inference" subtitle="ML predictions are supporting signals only — never verified root causes" />
          {trainedModels.length === 0 ? (
            <div className="p-8">
              <EmptyState title="No trained model available" description="Train a model first to enable inference." />
            </div>
          ) : (
            <form onSubmit={handlePredict} className="p-5 space-y-4">
              <select
                value={inferModelId}
                onChange={(e) => setInferModelId(e.target.value)}
                className="w-full max-w-md rounded-xl border border-[#DFDAEE] bg-white px-3 py-2 text-sm"
              >
                {trainedModels.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.display_name} v{m.version} (features: {m.feature_columns.join(', ')})
                  </option>
                ))}
              </select>
              <textarea
                rows={5}
                value={inferJson}
                onChange={(e) => setInferJson(e.target.value)}
                className="w-full rounded-xl border border-[#DFDAEE] bg-lavender-50/40 p-3 font-mono text-xs"
              />
              <Button type="submit" loading={inferring}>Run Prediction</Button>
              {inferResult && (
                <pre className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-900 overflow-x-auto">
                  {JSON.stringify(inferResult, null, 2)}
                </pre>
              )}
            </form>
          )}
        </Card>
      )}
    </div>
  )
}
