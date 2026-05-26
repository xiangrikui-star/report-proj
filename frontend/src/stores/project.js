import { defineStore } from 'pinia'
import { ref } from 'vue'
import * as api from '../api'

export const useProjectStore = defineStore('project', () => {
  const projects = ref([])
  const currentProject = ref(null)
  const materials = ref([])
  const extractedData = ref([])
  const reports = ref([])
  const loading = ref(false)

  async function fetchProjects() {
    loading.value = true
    try {
      const res = await api.getProjects()
      projects.value = res.data.items
    } finally {
      loading.value = false
    }
  }

  async function createProject(data) {
    const res = await api.createProject(data)
    projects.value.unshift(res.data)
    return res.data
  }

  async function fetchProject(id) {
    loading.value = true
    try {
      const res = await api.getProject(id)
      currentProject.value = res.data
      return res.data
    } finally {
      loading.value = false
    }
  }

  async function updateProject(id, data) {
    const res = await api.updateProject(id, data)
    currentProject.value = res.data
    return res.data
  }

  async function deleteProject(id) {
    await api.deleteProject(id)
    projects.value = projects.value.filter(p => p.id !== id)
  }

  async function fetchMaterials(projectId) {
    const res = await api.getMaterials(projectId)
    materials.value = res.data
    return res.data
  }

  async function uploadFiles(projectId, files, subcategory = '') {
    const res = await api.uploadMaterials(projectId, files, subcategory)
    await fetchMaterials(projectId)
    return res.data
  }

  async function extractData(projectId, materialIds = null) {
    const res = await api.triggerExtraction(projectId, materialIds)
    return res.data
  }

  async function fetchExtractedData(projectId, category = null) {
    const res = await api.getExtractedData(projectId, category)
    extractedData.value = res.data
    return res.data
  }

  async function generateReport(projectId, options = {}) {
    loading.value = true
    try {
      const res = await api.generateReport(projectId, options)
      return res.data
    } finally {
      loading.value = false
    }
  }

  async function fetchReports(projectId) {
    const res = await api.getReports(projectId)
    reports.value = res.data
    return res.data
  }

  return {
    projects, currentProject, materials, extractedData, reports, loading,
    fetchProjects, createProject, fetchProject, updateProject, deleteProject,
    fetchMaterials, uploadFiles, extractData, fetchExtractedData,
    generateReport, fetchReports,
  }
})
