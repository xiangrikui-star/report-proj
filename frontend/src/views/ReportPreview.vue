<template>
  <div v-loading="loading">
    <el-page-header @back="$router.push(`/project/${projectId}`)" title="返回项目">
      <template #content>已生成报告</template>
    </el-page-header>

    <el-card style="margin-top:20px">
      <el-table :data="reports" stripe>
        <el-table-column label="版本" width="80">
          <template #default="{ row }">v{{ row.version }}</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'completed' ? 'success' : 'warning'" size="small">
              {{ row.status === 'completed' ? '已完成' : row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="生成时间" width="180">
          <template #default="{ row }">
            {{ row.generated_at ? new Date(row.generated_at).toLocaleString('zh-CN') : '-' }}
          </template>
        </el-table-column>
        <el-table-column label="文件大小" width="100">
          <template #default="{ row }">
            {{ row.file_size ? (row.file_size / 1024).toFixed(1) + ' KB' : '-' }}
          </template>
        </el-table-column>
        <el-table-column label="操作" min-width="200">
          <template #default="{ row }">
            <el-button type="primary" size="small" @click="handleDownload(row.id)">
              下载报告
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-if="reports.length === 0" description="暂无报告，请先生成报告" />
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useProjectStore } from '../stores/project'
import { downloadReport } from '../api'
import { ElMessage } from 'element-plus'

const route = useRoute()
const store = useProjectStore()
const projectId = computed(() => parseInt(route.params.id))
const reports = computed(() => store.reports)
const loading = ref(false)

onMounted(async () => {
  loading.value = true
  try {
    await store.fetchReports(projectId.value)
  } finally {
    loading.value = false
  }
})

async function handleDownload(reportId) {
  try {
    const res = await downloadReport(projectId.value, reportId)
    const url = URL.createObjectURL(new Blob([res.data]))
    const a = document.createElement('a')
    a.href = url
    a.download = `节能报告.docx`
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success('下载成功')
  } catch (e) {
    ElMessage.error('下载失败')
  }
}
</script>
