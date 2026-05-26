<template>
  <div>
    <div class="page-header">
      <h3>项目管理</h3>
      <el-button type="primary" @click="dialogVisible = true">新建项目</el-button>
    </div>

    <el-row :gutter="20">
      <el-col :span="8" v-for="p in store.projects" :key="p.id" style="margin-bottom:20px">
        <el-card shadow="hover" @click="$router.push(`/project/${p.id}`)" style="cursor:pointer">
          <template #header>
            <div class="card-header">
              <span>{{ p.name || '未命名项目' }}</span>
              <el-tag :type="p.status === 'draft' ? 'info' : 'success'" size="small">
                {{ p.status === 'draft' ? '草稿' : p.status }}
              </el-tag>
            </div>
          </template>
          <div class="card-body">
            <p v-if="p.owner"><el-icon><User /></el-icon> {{ p.owner }}</p>
            <p v-if="p.location"><el-icon><Location /></el-icon> {{ p.location }}</p>
            <p><el-icon><Document /></el-icon> 资料文件: {{ p.material_count }} 个</p>
            <p><el-icon><Clock /></el-icon> {{ new Date(p.updated_at).toLocaleDateString('zh-CN') }}</p>
          </div>
          <div class="card-actions" @click.stop>
            <el-button size="small" @click="$router.push(`/project/${p.id}/materials`)">资料</el-button>
            <el-button size="small" @click="$router.push(`/project/${p.id}/extract`)">提取</el-button>
            <el-button size="small" type="success" @click="$router.push(`/project/${p.id}/generate`)">生成报告</el-button>
            <el-button size="small" type="danger" @click="handleDelete(p.id)">删除</el-button>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-empty v-if="store.projects.length === 0 && !store.loading" description="暂无项目，请点击右上角新建">
    </el-empty>

    <el-dialog v-model="dialogVisible" title="新建项目" width="600px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="项目名称">
          <el-input v-model="form.name" placeholder="请输入项目名称" />
        </el-form-item>
        <el-form-item label="建设单位">
          <el-input v-model="form.owner" placeholder="请输入建设单位" />
        </el-form-item>
        <el-form-item label="建设地点">
          <el-input v-model="form.location" placeholder="请输入建设地点" />
        </el-form-item>
        <el-form-item label="建设性质">
          <el-select v-model="form.project_type" placeholder="请选择">
            <el-option label="新建" value="新建" />
            <el-option label="改建" value="改建" />
            <el-option label="扩建" value="扩建" />
          </el-select>
        </el-form-item>
        <el-form-item label="行业类型">
          <el-input v-model="form.industry_type" placeholder="请输入行业类型" />
        </el-form-item>
        <el-form-item label="建筑面积(㎡)">
          <el-input-number v-model="form.building_area" :min="0" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleCreate">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useProjectStore } from '../stores/project'
import { ElMessage, ElMessageBox } from 'element-plus'
import { User, Location, Document, Clock } from '@element-plus/icons-vue'

const store = useProjectStore()
const dialogVisible = ref(false)
const form = ref({
  name: '', owner: '', location: '', project_type: '新建',
  industry_type: '', building_area: null,
})

onMounted(() => store.fetchProjects())

async function handleCreate() {
  await store.createProject(form.value)
  dialogVisible.value = false
  ElMessage.success('项目创建成功')
  form.value = { name: '', owner: '', location: '', project_type: '新建', industry_type: '', building_area: null }
}

async function handleDelete(id) {
  try {
    await ElMessageBox.confirm('确定删除该项目及所有资料？', '警告', { type: 'warning' })
    await store.deleteProject(id)
    ElMessage.success('项目已删除')
  } catch {}
}
</script>

<style scoped>
.page-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; }
.card-header { display: flex; justify-content: space-between; align-items: center; }
.card-body p { margin: 6px 0; font-size: 13px; color: #666; display: flex; align-items: center; gap: 4px; }
.card-actions { margin-top: 8px; display: flex; gap: 6px; flex-wrap: wrap; }
</style>
