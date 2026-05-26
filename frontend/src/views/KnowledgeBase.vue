<template>
  <div>
    <el-page-header @back="$router.push('/')" title="返回">
      <template #content>知识库检索</template>
    </el-page-header>

    <el-row :gutter="20" style="margin-top:20px">
      <el-col :span="8">
        <el-card header="知识库状态">
          <el-descriptions :column="1" v-if="stats">
            <el-descriptions-item label="已索引文档块">{{ stats.total_chunks }}</el-descriptions-item>
            <el-descriptions-item label="存储位置">{{ stats.storage_dir }}</el-descriptions-item>
          </el-descriptions>
          <div style="margin-top:12px">
            <el-button type="danger" @click="handleRebuild" :loading="indexing">清空知识库</el-button>
            <el-button @click="fetchStats">刷新状态</el-button>
          </div>
          <el-progress v-if="indexing" :percentage="100" :indeterminate="true" style="margin-top:10px" />
          <el-alert v-if="indexMsg" :title="indexMsg" type="info" show-icon style="margin-top:10px" closable />
          <div style="margin-top:10px">
            <el-input v-model="indexPath" placeholder="输入资料目录路径（可选）" size="small" />
            <el-button size="small" type="primary" style="margin-top:6px" @click="handleIndexPath" :disabled="!indexPath.trim()">
              索引目录
            </el-button>
          </div>
        </el-card>

        <el-card header="语义搜索" style="margin-top:16px">
          <el-input v-model="query" placeholder="输入你想查的内容，如：包装间的体形系数">
            <template #append>
              <el-button @click="doSearch" :loading="searching">搜索</el-button>
            </template>
          </el-input>
        </el-card>

        <el-card header="AI 问答" style="margin-top:16px">
          <el-input v-model="question" type="textarea" :rows="3"
            placeholder="向知识库提问题，如：本项目采用了哪些节能措施？" />
          <el-button type="primary" style="margin-top:8px;width:100%"
            @click="doAsk" :loading="asking">
            向知识库提问
          </el-button>
        </el-card>
      </el-col>

      <el-col :span="16">
        <!-- Search results -->
        <el-card v-if="searchResults.length">
          <template #header>
            <span>搜索结果 ({{ searchResults.length }} 条)</span>
          </template>
          <div v-for="(r, i) in searchResults" :key="i"
            style="margin-bottom:12px;padding:10px;background:#fafafa;border-radius:6px">
            <div style="font-size:12px;color:#999;margin-bottom:4px">
              来源: {{ r.source }}
            </div>
            <div style="font-size:14px;line-height:1.6">{{ r.content.substring(0, 300) }}...</div>
          </div>
        </el-card>

        <!-- AI Answer -->
        <el-card v-if="answer" style="margin-bottom:16px">
          <template #header>
            <span>AI 回答</span>
            <el-tag v-for="s in answerSources" :key="s" size="small" style="margin-left:6px">
              {{ s }}
            </el-tag>
          </template>
          <div v-html="renderMd(answer)" style="line-height:1.8;font-size:14px"></div>
        </el-card>

        <el-empty v-if="!searchResults.length && !answer" description="输入关键词搜索知识库，或提出你的问题" />
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import * as api from '../api'

const query = ref('')
const question = ref('')
const searchResults = ref([])
const answer = ref('')
const answerSources = ref([])
const stats = ref(null)
const searching = ref(false)
const asking = ref(false)
const indexing = ref(false)
const indexMsg = ref('')
const indexPath = ref('')

onMounted(() => fetchStats())

async function fetchStats() {
  try {
    const res = await api.kbStats()
    stats.value = res.data
  } catch {}
}

async function doSearch() {
  if (!query.value.trim()) return
  searching.value = true
  try {
    const res = await api.kbSearch(query.value.trim())
    searchResults.value = res.data.results
    answer.value = ''
  } catch (e) {
    ElMessage.error('搜索失败')
  } finally {
    searching.value = false
  }
}

async function doAsk() {
  if (!question.value.trim()) return
  asking.value = true
  answer.value = ''
  try {
    const res = await api.kbAsk(question.value.trim())
    answer.value = res.data.answer
    answerSources.value = res.data.sources || []
    searchResults.value = []
  } catch (e) {
    ElMessage.error('问答失败: ' + (e.response?.data?.detail || e.message))
  } finally {
    asking.value = false
  }
}

async function handleRebuild() {
  indexing.value = true
  try {
    await api.kbRebuild()
    ElMessage.success('知识库已清空')
    await fetchStats()
  } catch (e) {
    ElMessage.error('清空失败')
  } finally {
    indexing.value = false
  }
}

async function handleIndexPath() {
  if (!indexPath.value.trim()) return
  indexing.value = true
  indexMsg.value = '正在索引目录...'
  try {
    const res = await api.kbIndexPath(indexPath.value.trim())
    indexMsg.value = res.data.message || `已索引 ${res.data.total_files} 个文件，${res.data.total_chunks} 个文档块`
    setTimeout(() => fetchStats(), 2000)
  } catch (e) {
    ElMessage.error('索引失败: ' + (e.response?.data?.detail || e.message))
    indexMsg.value = ''
  } finally {
    indexing.value = false
  }
}

function renderMd(text) {
  if (!text) return ''
  return text
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\n/g, '<br>')
    .replace(/^### (.*$)/gm, '<h4>$1</h4>')
    .replace(/^## (.*$)/gm, '<h3>$1</h3>')
    .replace(/^# (.*$)/gm, '<h2>$1</h2>')
}
</script>
