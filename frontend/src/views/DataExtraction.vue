<template>
  <div v-loading="loading">
    <el-page-header @back="$router.push(`/project/${projectId}`)" title="返回项目">
      <template #content>数据提取结果</template>
    </el-page-header>

    <div style="margin-top:20px;margin-bottom:20px">
      <el-radio-group v-model="selectedCategory" @change="loadData">
        <el-radio-button value="">全部</el-radio-button>
        <el-radio-button value="project_basic_info">项目基本信息</el-radio-button>
        <el-radio-button value="building_parameters">建筑参数</el-radio-button>
        <el-radio-button value="energy_consumption">能源消耗</el-radio-button>
        <el-radio-button value="equipment_list">设备清单</el-radio-button>
        <el-radio-button value="energy_saving_measures">节能措施</el-radio-button>
        <el-radio-button value="review_opinions">审查意见</el-radio-button>
      </el-radio-group>
    </div>

    <el-card>
      <el-table :data="dataItems" stripe max-height="500">
        <el-table-column prop="category" label="分类" width="140">
          <template #default="{ row }">
            <el-tag size="small">{{ categoryName(row.category) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="data_key" label="数据项" width="200" show-overflow-tooltip />
        <el-table-column prop="data_value" label="值" min-width="150" />
        <el-table-column prop="data_unit" label="单位" width="80" />
        <el-table-column prop="source_text" label="来源" min-width="200" show-overflow-tooltip />
        <el-table-column prop="confidence" label="置信度" width="90">
          <template #default="{ row }">
            <el-progress :percentage="Math.round(row.confidence * 100)" :stroke-width="6" />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100">
          <template #default="{ row }">
            <el-button size="small" @click="editRow(row)">编辑</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="editDialogVisible" title="编辑数据" width="400px">
      <el-form>
        <el-form-item label="数据值">
          <el-input v-model="editForm.data_value" />
        </el-form-item>
        <el-form-item label="单位">
          <el-input v-model="editForm.data_unit" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useProjectStore } from '../stores/project'
import { getExtractedData, updateExtractedData } from '../api'
import { ElMessage } from 'element-plus'

const route = useRoute()
const store = useProjectStore()
const projectId = computed(() => parseInt(route.params.id))
const selectedCategory = ref('')
const dataItems = ref([])
const loading = ref(false)
const editDialogVisible = ref(false)
const editForm = ref({ id: null, data_value: '', data_unit: '' })

onMounted(() => loadData())

async function loadData() {
  loading.value = true
  try {
    const res = await getExtractedData(projectId.value, selectedCategory.value || null)
    dataItems.value = res.data
  } catch (e) {
    dataItems.value = []
  } finally {
    loading.value = false
  }
}

function editRow(row) {
  editForm.value = { id: row.id, data_value: row.data_value, data_unit: row.data_unit }
  editDialogVisible.value = true
}

async function saveEdit() {
  try {
    await updateExtractedData(
      projectId.value, editForm.value.id,
      editForm.value.data_value, editForm.value.data_unit
    )
    editDialogVisible.value = false
    ElMessage.success('数据已更新')
    loadData()
  } catch (e) {
    ElMessage.error('更新失败')
  }
}

function categoryName(cat) {
  const map = {
    project_basic_info: '项目基本信息',
    building_parameters: '建筑参数',
    energy_consumption: '能源消耗',
    energy_coefficients: '折标系数',
    equipment_list: '设备清单',
    energy_saving_measures: '节能措施',
    review_opinions: '审查意见',
    management_regulations: '管理制度',
    contracts: '合同文件',
  }
  return map[cat] || cat
}
</script>
