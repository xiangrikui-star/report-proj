import axios from 'axios'

const api = axios.create({
  baseURL: '/api/v1',
  timeout: 30000,
})

// Projects
export const getProjects = () => api.get('/projects')
export const createProject = (data) => api.post('/projects', data)
export const getProject = (id) => api.get(`/projects/${id}`)
export const updateProject = (id, data) => api.put(`/projects/${id}`, data)
export const deleteProject = (id) => api.delete(`/projects/${id}`)

// Materials
export const getMaterials = (projectId) => api.get(`/projects/${projectId}/materials`)
export const uploadMaterials = (projectId, files, subcategory = '') => {
  const formData = new FormData()
  if (Array.isArray(files)) {
    files.forEach(f => formData.append('files', f))
  } else {
    formData.append('files', files)
  }
  formData.append('subcategory', subcategory)
  return api.post(`/projects/${projectId}/materials/upload`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}
export const deleteMaterial = (projectId, materialId) =>
  api.delete(`/projects/${projectId}/materials/${materialId}`)

// Extraction
export const triggerExtraction = (projectId, materialIds = null) =>
  api.post(`/projects/${projectId}/extract`, { material_ids: materialIds })
export const getExtractedData = (projectId, category = null) =>
  api.get(`/projects/${projectId}/extracted-data`, { params: { category } })
export const updateExtractedData = (projectId, eid, dataValue, dataUnit) =>
  api.put(`/projects/${projectId}/extracted-data/${eid}`, null, { params: { data_value: dataValue, data_unit: dataUnit } })

// Reports — AI 生成需要较长时间，timeout 设为 10 分钟
export const generateReport = (projectId, options = {}) =>
  api.post(`/projects/${projectId}/reports/generate`, options, { timeout: 600000 })
export const getReports = (projectId) => api.get(`/projects/${projectId}/reports`)
export const downloadReport = (projectId, reportId) =>
  api.get(`/projects/${projectId}/reports/${reportId}/download`, { responseType: 'blob' })

// AI
export const aiExtract = (text) => api.post('/ai/extract', { text })
export const aiWriteSection = (projectId, sectionName, additionalContext = '') =>
  api.post('/ai/write-section', { project_id: projectId, section_name: sectionName, additional_context: additionalContext }, { timeout: 300000 })
export const aiClassify = (filename, contentPreview) =>
  api.post('/ai/classify', { filename, content_preview: contentPreview })
export const aiEnhance = (originalText, instruction = '') =>
  api.post('/ai/enhance', { original_text: originalText, instruction })
export const aiReview = (reportContent, requirements = '') =>
  api.post('/ai/review', { report_content: reportContent, requirements })
export const aiChat = (projectId, message, history = []) =>
  api.post('/ai/chat', { project_id: projectId, message, conversation_history: history }, { timeout: 300000 })

// Knowledge Base — General
export const kbStats = () => api.get('/kb/general/stats')
export const kbSearch = (query, topK = 8) => api.post('/kb/general/search', { query, top_k: topK })
export const kbAsk = (question, topK = 5) => api.post('/kb/general/ask', { question, top_k: topK, kb_type: 'general' }, { timeout: 120000 })
export const kbIndexText = (text, sourceName = 'manual') => api.post('/kb/general/index-text', { text, source_name: sourceName })
export const kbIndexPath = (path) => api.post('/kb/general/index-file', null, { params: { path } })
export const kbRebuild = () => api.post('/kb/general/rebuild')

// Knowledge Base — Project
export const kbProjectStats = (projectId) => api.get(`/kb/project/${projectId}/stats`)
export const kbProjectSearch = (projectId, query, topK = 8) => api.post(`/kb/project/${projectId}/search`, { query, top_k: topK })
export const kbProjectIndex = (projectId) => api.post(`/kb/project/${projectId}/index`)
export const kbProjectAsk = (projectId, question, topK = 5) => api.post(`/kb/project/${projectId}/ask`, { question, top_k: topK, kb_type: `project_${projectId}` }, { timeout: 120000 })
export const kbProjectRebuild = (projectId) => api.post(`/kb/project/${projectId}/rebuild`)

// Calculation — 内置公式白名单
export const getFormulas = () => api.get('/calc/formulas')

// AI Sections (save AI-generated content for report)
export const saveAiSection = (projectId, sectionName, generatedText, modelUsed = '') =>
  api.post('/ai/sections', { project_id: projectId, section_name: sectionName, generated_text: generatedText, model_used: modelUsed })
export const getAiSections = (projectId) => api.get(`/ai/sections/${projectId}`)
export const deleteAiSection = (sectionId) => api.delete(`/ai/sections/${sectionId}`)

// AI — KB enrichment (index AI-suggested content into knowledge base)
export const indexToKB = (projectId, content, sourceName, kbType = 'project') =>
  api.post('/ai/index-to-kb', { project_id: projectId, content, source_name: sourceName, kb_type: kbType })

// AI — upload file in chat session (max confidence + replace old data)
export const uploadChatFile = (projectId, file) => {
  const formData = new FormData()
  formData.append('file', file)
  return api.post('/ai/upload-chat-file', formData, {
    params: { project_id: projectId },
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

// AI — streaming chat (SSE)
export const aiChatStream = (projectId, message, history = []) =>
  fetch(`${api.defaults.baseURL}/ai/chat/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId, message, conversation_history: history }),
  })

// AI — export markdown table to Excel
export const exportExcel = (content) =>
  api.post('/ai/export-excel', { content }, { responseType: 'blob' })

// AI — feedback (thumbs-up/down for self-training)
export const sendFeedback = (projectId, question, answer, rating, sectionName = '', category = '') =>
  api.post('/ai/feedback', {
    project_id: projectId,
    question,
    answer,
    rating,
    section_name: sectionName,
    category,
  })
