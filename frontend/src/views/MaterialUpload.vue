<template>
  <div v-loading="loading">
    <el-page-header @back="$router.push(`/project/${projectId}`)" title="返回项目">
      <template #content>资料管理</template>
    </el-page-header>

    <el-card style="margin-top:20px">
      <template #header>
        <span>上传资料文件</span>
      </template>
      <div
        class="upload-drop-zone"
        @dragover.prevent="dragover = true"
        @dragleave.prevent="dragover = false"
        @drop.prevent="handleDrop"
        :class="{ 'is-dragover': dragover }"
        @click="$refs.fileInput.click()"
      >
        <el-icon :size="40"><UploadFilled /></el-icon>
        <div style="margin-top:8px">拖拽文件到此处或 <em>点击选择文件</em></div>
        <div style="color:#999;font-size:12px;margin-top:4px">
          支持 PDF、DOC/DOCX、XLS/XLSX、DWG、ZIP 等格式
        </div>
        <input
          ref="fileInput"
          type="file"
          multiple
          style="display:none"
          @change="handleFileSelect"
        />
      </div>

      <div v-if="pendingFiles.length > 0" style="margin-top:12px">
        <el-tag
          v-for="(f, i) in pendingFiles"
          :key="i"
          closable
          style="margin:4px"
          @close="pendingFiles.splice(i, 1)"
        >
          {{ f.name }} ({{ (f.size / 1024).toFixed(1) }} KB)
        </el-tag>
      </div>

      <div style="margin-top:10px">
        <el-input v-model="subcategory" placeholder="输入分类名称（可选）" style="width:200px;margin-right:10px" />
        <el-button type="primary" @click="handleUpload" :disabled="pendingFiles.length === 0">
          上传 {{ pendingFiles.length }} 个文件
        </el-button>
      </div>
    </el-card>

    <el-card style="margin-top:20px">
      <template #header>
        <span>已上传资料 ({{ materials.length }} 个文件)</span>
        <el-button type="primary" size="small" style="float:right" @click="handleExtractAll">
          全部提取
        </el-button>
      </template>
      <el-table :data="materials" stripe>
        <el-table-column prop="original_name" label="文件名" min-width="300" show-overflow-tooltip />
        <el-table-column prop="file_type" label="类型" width="80" />
        <el-table-column prop="subcategory" label="分类" width="150" />
        <el-table-column label="大小" width="100">
          <template #default="{ row }">
            {{ row.file_size ? (row.file_size / 1024).toFixed(1) + ' KB' : '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="extraction_status" label="提取状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusType(row.extraction_status)" size="small">
              {{ statusText(row.extraction_status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="120">
          <template #default="{ row }">
            <el-button size="small" @click="handleExtractOne(row.id)">提取</el-button>
            <el-button size="small" type="danger" @click="handleDelete(row.id)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted, computed } from 'vue'
import { useRoute } from 'vue-router'
import { useProjectStore } from '../stores/project'
import { UploadFilled } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'

const route = useRoute()
const store = useProjectStore()
const projectId = computed(() => parseInt(route.params.id))
const materials = computed(() => store.materials)
const pendingFiles = ref([])
const dragover = ref(false)
const subcategory = ref('')
const loading = ref(false)
const fileInput = ref(null)

onMounted(() => store.fetchMaterials(projectId.value))

function handleFileSelect(e) {
  const files = Array.from(e.target.files || [])
  pendingFiles.value = [...pendingFiles.value, ...files]
  e.target.value = ''
}

function handleDrop(e) {
  dragover.value = false
  const files = Array.from(e.dataTransfer.files || [])
  pendingFiles.value = [...pendingFiles.value, ...files]
}

async function handleUpload() {
  loading.value = true
  try {
    await store.uploadFiles(projectId.value, pendingFiles.value, subcategory.value)
    ElMessage.success('上传成功')
    pendingFiles.value = []
    subcategory.value = ''
  } catch (e) {
    ElMessage.error('上传失败: ' + (e.response?.data?.detail || e.message))
  } finally {
    loading.value = false
  }
}

async function handleExtractAll() {
  loading.value = true
  try {
    const res = await store.extractData(projectId.value)
    ElMessage.success(res.message || '数据提取已开始')
    setTimeout(() => store.fetchMaterials(projectId.value), 2000)
  } catch (e) {
    ElMessage.error('提取失败')
  } finally {
    loading.value = false
  }
}

async function handleExtractOne(materialId) {
  loading.value = true
  try {
    const res = await store.extractData(projectId.value, [materialId])
    ElMessage.success(res.message || '提取已开始')
    setTimeout(() => store.fetchMaterials(projectId.value), 2000)
  } catch (e) {
    ElMessage.error('提取失败')
  } finally {
    loading.value = false
  }
}

async function handleDelete(materialId) {
  try {
    const { deleteMaterial } = await import('../api')
    await deleteMaterial(projectId.value, materialId)
    await store.fetchMaterials(projectId.value)
    ElMessage.success('文件已删除')
  } catch (e) {
    ElMessage.error('删除失败')
  }
}

function statusType(status) {
  return { pending: 'info', processing: 'warning', done: 'success', failed: 'danger' }[status] || 'info'
}
function statusText(status) {
  return { pending: '待提取', processing: '提取中', done: '已完成', failed: '失败' }[status] || status
}
</script>

<style scoped>
.upload-drop-zone {
  border: 2px dashed #d9d9d9;
  border-radius: 8px;
  padding: 40px 20px;
  text-align: center;
  cursor: pointer;
  transition: all 0.3s;
  background: #fafafa;
}
.upload-drop-zone:hover,
.upload-drop-zone.is-dragover {
  border-color: #409eff;
  background: #ecf5ff;
}
.upload-drop-zone em {
  color: #409eff;
  font-style: normal;
}
</style>
