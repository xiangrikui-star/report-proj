<template>
  <div v-loading="loading">
    <el-page-header @back="$router.push(`/project/${projectId}`)" title="返回项目">
      <template #content>生成节能报告</template>
    </el-page-header>

    <el-card style="margin-top:20px">
      <template #header>报告生成配置</template>
      <el-form label-width="120px">
        <el-form-item label="包含章节">
          <el-checkbox-group v-model="selectedSections">
            <el-checkbox label="项目概况">项目概况</el-checkbox>
            <el-checkbox label="分析评价依据">分析评价依据</el-checkbox>
            <el-checkbox label="项目建设及运营方案节能低碳论证和比选">建设方案节能论证</el-checkbox>
            <el-checkbox label="项目能源消耗分析">能源消耗分析</el-checkbox>
          </el-checkbox-group>
        </el-form-item>
        <el-form-item label="使用AI辅助">
          <el-switch v-model="useAi" />
          <span style="margin-left:8px;color:#999">启用后AI将辅助撰写叙述性内容</span>
        </el-form-item>
      </el-form>
      <el-button type="primary" size="large" @click="handleGenerate" :loading="loading">
        生成报告
      </el-button>
    </el-card>

    <el-result v-if="generatedReport" icon="success" title="报告生成成功!" style="margin-top:20px">
      <template #extra>
        <el-button type="primary" @click="downloadReportFile">下载报告 (DOCX)</el-button>
        <el-button @click="$router.push(`/project/${projectId}/reports`)">查看所有报告</el-button>
      </template>
    </el-result>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { useRoute } from 'vue-router'
import { useProjectStore } from '../stores/project'
import { downloadReport as downloadApi } from '../api'
import { ElMessage } from 'element-plus'

const route = useRoute()
const store = useProjectStore()
const projectId = computed(() => parseInt(route.params.id))
const selectedSections = ref(['项目概况', '分析评价依据', '项目建设及运营方案节能低碳论证和比选', '项目能源消耗分析'])
const useAi = ref(false)
const loading = ref(false)
const generatedReport = ref(null)

async function handleGenerate() {
  loading.value = true
  generatedReport.value = null
  try {
    const result = await store.generateReport(projectId.value, {
      sections: selectedSections.value,
      use_ai: useAi.value,
    })
    generatedReport.value = result
  } catch (e) {
    ElMessage.error('生成失败: ' + (e.response?.data?.detail || e.message))
  } finally {
    loading.value = false
  }
}

async function downloadReportFile() {
  if (!generatedReport.value) return
  try {
    const res = await downloadApi(projectId.value, generatedReport.value.id)
    const url = URL.createObjectURL(new Blob([res.data]))
    const a = document.createElement('a')
    a.href = url
    a.download = `节能报告_v${generatedReport.value.version}.docx`
    a.click()
    URL.revokeObjectURL(url)
  } catch (e) {
    ElMessage.error('下载失败')
  }
}
</script>
