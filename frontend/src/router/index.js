import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/',
    name: 'ProjectList',
    component: () => import('../views/ProjectList.vue'),
  },
  {
    path: '/project/:id',
    name: 'ProjectDetail',
    component: () => import('../views/ProjectDetail.vue'),
  },
  {
    path: '/project/:id/materials',
    name: 'MaterialUpload',
    component: () => import('../views/MaterialUpload.vue'),
  },
  {
    path: '/project/:id/extract',
    name: 'DataExtraction',
    component: () => import('../views/DataExtraction.vue'),
  },
  {
    path: '/project/:id/generate',
    name: 'ReportGenerator',
    component: () => import('../views/ReportGenerator.vue'),
  },
  {
    path: '/project/:id/reports',
    name: 'ReportPreview',
    component: () => import('../views/ReportPreview.vue'),
  },
  {
    path: '/ai-assistant',
    name: 'AIAssistant',
    component: () => import('../views/AIAssistant.vue'),
  },
  {
    path: '/knowledge-base',
    name: 'KnowledgeBase',
    component: () => import('../views/KnowledgeBase.vue'),
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router
