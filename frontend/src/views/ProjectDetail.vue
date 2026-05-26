<template>
  <div v-loading="store.loading">
    <el-page-header @back="$router.push('/')" title="返回">
      <template #content>
        <span>{{ project?.name || '项目详情' }}</span>
      </template>
    </el-page-header>

    <el-descriptions v-if="project" :column="2" border style="margin-top:20px">
      <el-descriptions-item label="项目名称">{{ project.name }}</el-descriptions-item>
      <el-descriptions-item label="建设单位">{{ project.owner }}</el-descriptions-item>
      <el-descriptions-item label="建设地点">{{ project.location }}</el-descriptions-item>
      <el-descriptions-item label="建设性质">{{ project.project_type }}</el-descriptions-item>
      <el-descriptions-item label="行业类型">{{ project.industry_type }}</el-descriptions-item>
      <el-descriptions-item label="状态">
        <el-tag :type="project.status === 'draft' ? 'info' : 'success'">{{ project.status }}</el-tag>
      </el-descriptions-item>
      <el-descriptions-item label="建筑面积">{{ project.building_area }} ㎡</el-descriptions-item>
      <el-descriptions-item label="资料文件数">{{ project.material_count }} 个</el-descriptions-item>
    </el-descriptions>

    <el-row :gutter="20" style="margin-top:30px">
      <el-col :span="6" v-for="action in actions" :key="action.label">
        <el-card shadow="hover" class="action-card" @click="$router.push(action.route)">
          <div class="action-content">
            <el-icon :size="32" :color="action.color"><component :is="action.icon" /></el-icon>
            <span>{{ action.label }}</span>
            <small>{{ action.desc }}</small>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useProjectStore } from '../stores/project'

const route = useRoute()
const store = useProjectStore()
const projectId = computed(() => parseInt(route.params.id))
const project = computed(() => store.currentProject)

const actions = [
  { label: '资料管理', desc: '上传/管理资料文件', icon: 'Folder', color: '#409eff', route: `/project/${route.params.id}/materials` },
  { label: '数据提取', desc: '查看/编辑提取数据', icon: 'DataAnalysis', color: '#67c23a', route: `/project/${route.params.id}/extract` },
  { label: '生成报告', desc: '生成节能报告文档', icon: 'DocumentAdd', color: '#e6a23c', route: `/project/${route.params.id}/generate` },
  { label: '已生成报告', desc: '预览/下载报告', icon: 'Files', color: '#f56c6c', route: `/project/${route.params.id}/reports` },
  { label: 'AI写作助手', desc: 'AI辅助撰写报告章节', icon: 'ChatDotRound', color: '#ff69b4', route: '/ai-assistant' },
]

onMounted(() => store.fetchProject(projectId.value))
</script>

<style scoped>
.action-card { cursor: pointer; text-align: center; padding: 10px; }
.action-content { display: flex; flex-direction: column; align-items: center; gap: 8px; }
.action-content span { font-size: 16px; font-weight: bold; }
.action-content small { color: #999; }
</style>
