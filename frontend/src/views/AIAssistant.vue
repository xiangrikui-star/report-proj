<template>
  <div class="ai-container">
    <el-page-header @back="$router.push('/')" title="返回">
      <template #content>AI 写作助手</template>
    </el-page-header>

    <el-row :gutter="20" style="margin-top:20px; height: calc(100vh - 140px)">
      <!-- Left sidebar -->
      <el-col :span="6" style="height:100%;overflow-y:auto">
        <!-- Project selector -->
        <el-card header="项目选择" style="margin-bottom:12px">
          <el-select v-model="selectedProjectId" placeholder="选择项目" style="width:100%"
            @change="onProjectChange" filterable>
            <el-option v-for="p in store.projects" :key="p.id" :label="p.name" :value="p.id" />
          </el-select>
          <div v-if="selectedProjectId && projectInfo" style="margin-top:8px;font-size:12px;color:#666">
            <div v-if="projectInfo.owner">建设单位：{{ projectInfo.owner }}</div>
            <div v-if="projectInfo.building_area">建筑面积：{{ projectInfo.building_area }} m²</div>
          </div>
        </el-card>

        <!-- Core capabilities -->
        <el-card header="我能帮你做什么" style="margin-bottom:12px">
          <div style="font-size:12px;line-height:1.8">
            <div style="color:#409eff;cursor:pointer;margin-bottom:2px"
              @click="askTemplate('explain_data')">
              📊 解读数据含义（如"COP 3.54代表什么？"）
            </div>
            <div style="color:#409eff;cursor:pointer;margin-bottom:2px"
              @click="askTemplate('write_section')">
              ✍️ 撰写报告章节（如"帮我写项目概况"）
            </div>
            <div style="color:#409eff;cursor:pointer;margin-bottom:2px"
              @click="askTemplate('find_gaps')">
              🔍 检查数据缺口（如"还缺什么数据？"）
            </div>
            <div style="color:#409eff;cursor:pointer;margin-bottom:2px"
              @click="askTemplate('review')">
              ✅ 审查已有内容（如"帮我看看写得好不好"）
            </div>
            <div style="color:#409eff;cursor:pointer"
              @click="askTemplate('explain_standard')">
              📖 解释标准规范（如"GB 55015对窗墙比有什么要求？"）
            </div>
          </div>
        </el-card>

        <!-- Quick actions -->
        <el-card header="快捷操作" style="margin-bottom:12px">
          <div style="font-size:12px;color:#909399;margin-bottom:6px">章节撰写</div>
          <el-button style="width:100%;margin-bottom:4px" size="small"
            @click="quickAction('ch1')" :disabled="!selectedProjectId">
            第1章 项目概况
          </el-button>
          <el-button style="width:100%;margin-bottom:4px" size="small"
            @click="quickAction('ch3')" :disabled="!selectedProjectId">
            第3章 建设方案节能分析
          </el-button>
          <el-button style="width:100%;margin-bottom:4px" size="small"
            @click="quickAction('ch4')" :disabled="!selectedProjectId">
            第4章 能源消费情况
          </el-button>
          <el-button style="width:100%;margin-bottom:6px" size="small"
            @click="quickAction('ch6')" :disabled="!selectedProjectId">
            第6章 节能降碳措施
          </el-button>

          <div style="font-size:12px;color:#909399;margin-bottom:6px">辅助功能</div>
          <el-button style="width:100%;margin-bottom:4px" size="small" type="warning"
            @click="quickAction('review')" :disabled="!selectedProjectId">
            审查报告内容
          </el-button>
          <el-button style="width:100%;margin-bottom:4px" size="small" type="info"
            @click="quickAction('ai_extract')" :disabled="!selectedProjectId">
            AI 智能提取数据
          </el-button>
        </el-card>

        <!-- Calculation formulas -->
        <el-card header="系统内置计算公式" style="margin-top:12px">
          <div style="font-size:12px;color:#67c23a;margin-bottom:6px">
            以下计算由代码执行，100%可信任
          </div>
          <el-collapse>
            <el-collapse-item v-for="f in formulas" :key="f.id"
              :title="f.name" style="font-size:12px">
              <div style="font-size:11px;line-height:1.6">
                <div><strong>公式：</strong><code>{{ f.formula }}</code></div>
                <div><strong>参数：</strong>{{ f.parameters.join(', ') }}</div>
                <div><strong>单位：</strong>{{ f.unit }}</div>
                <div><strong>出处：</strong>{{ f.source }}</div>
              </div>
            </el-collapse-item>
          </el-collapse>
        </el-card>

        <!-- Data summary -->
        <el-card header="已提取数据" v-if="extractedSummary.length" style="max-height:350px;overflow-y:auto">
          <div v-for="(items, cat) in groupedSummary" :key="cat" style="margin-bottom:10px">
            <div style="font-size:13px;font-weight:bold;color:#409eff;margin-bottom:4px;cursor:pointer"
              @click="toggleCategory(cat)">
              {{ cat }} ({{ items.length }})
              <span style="font-size:10px;color:#999">{{ collapsedCats[cat] ? '[展开]' : '[收起]' }}</span>
            </div>
            <div v-if="!collapsedCats[cat]">
              <p v-for="item in items.slice(0, 6)" :key="item.data_key"
                style="font-size:11px;margin:1px 0;padding:2px 4px;background:#fafafa;border-radius:3px">
                <strong>{{ item.data_key }}</strong>：{{ item.data_value }}{{ item.data_unit ? ' ' + item.data_unit : '' }}
                <span v-if="item.confidence < 0.6" style="color:#f56c6c">⚠</span>
                <span v-else-if="item.confidence < 0.85" style="color:#e6a23c">~</span>
              </p>
              <p v-if="items.length > 6" style="font-size:11px;color:#999;margin:2px 0">
                ...还有 {{ items.length - 6 }} 条
              </p>
            </div>
          </div>
        </el-card>
        <el-card v-else header="已提取数据" style="max-height:200px">
          <el-empty description="暂无数据，请先上传资料" :image-size="40" />
        </el-card>
      </el-col>

      <!-- Right: Chat area -->
      <el-col :span="18" style="height:100%">
        <el-card class="chat-card" style="height:100%;display:flex;flex-direction:column">
          <template #header>
            <div style="display:flex;justify-content:space-between;align-items:center">
              <span>
                对话
                <span v-if="selectedProjectId" style="font-size:12px;color:#999;margin-left:8px">
                  {{ projectInfo?.name || '' }}
                </span>
              </span>
              <div>
                <el-button size="small" @click="clearChat" style="margin-right:6px">清空对话</el-button>
                <el-button size="small" type="success" @click="saveCurrentContent" :disabled="!lastAiContent">
                  保存到报告
                </el-button>
              </div>
            </div>
          </template>

          <div class="chat-messages" ref="chatBox">
            <!-- Welcome message -->
            <div v-if="messages.length === 0" class="welcome-area">
              <div style="font-size:24px;margin-bottom:8px">👋</div>
              <div style="font-size:16px;font-weight:bold;margin-bottom:12px">
                你好，我是你的节能报告撰写助手
              </div>
              <div style="font-size:13px;color:#666;line-height:1.8;text-align:left;max-width:500px;margin:0 auto">
                <p>选择项目后，我可以帮你：</p>
                <ul style="padding-left:20px">
                  <li>解读项目数据，告诉你每个数字意味着什么</li>
                  <li>撰写报告章节，按"数据陈述→对标分析→评价结论"结构组织</li>
                  <li>检查数据缺口，告诉你还需要补充哪些资料</li>
                  <li>审查已写好的内容，指出问题和改进方向</li>
                  <li>解释节能标准和规范的含义</li>
                </ul>
                <p style="color:#999;margin-top:12px">
                  提示：越具体的问题，我能给出的回答越有用。<br>
                  例如："帮我写项目概况" 比 "帮我写报告" 更好。
                </p>
              </div>
            </div>

            <!-- Chat messages -->
            <div v-for="(msg, idx) in messages" :key="idx"
              :class="['message', msg.role === 'user' ? 'user-msg' : 'ai-msg']">
              <div class="message-role">{{ msg.role === 'user' ? '你' : 'AI助手' }}</div>
              <div class="message-content" v-html="renderMarkdown(msg.content)"></div>
              <div v-if="msg.role === 'assistant'" class="msg-actions">
                <el-button size="small" @click="copyText(msg.content)">复制</el-button>
                <el-button size="small" type="success" @click="insertToReport(msg.content)">
                  插入报告
                </el-button>
                <el-button v-if="hasTable(msg.content)" size="small" type="warning" @click="downloadExcel(msg.content)">
                  下载Excel
                </el-button>
                <el-button size="small"
                  :type="msg._rated === 1 ? 'warning' : ''"
                  :icon="msg._rated === 1 ? null : null"
                  @click="rateMessage(msg, 1)"
                  :disabled="msg._rated !== undefined">
                  {{ msg._rated === 1 ? '已赞' : '点赞' }}
                </el-button>
                <el-button size="small"
                  :type="msg._rated === -1 ? 'danger' : ''"
                  @click="rateMessage(msg, -1)"
                  :disabled="msg._rated !== undefined">
                  {{ msg._rated === -1 ? '已踩' : '踩' }}
                </el-button>
                <template v-if="hasKBEnrichSuggestion(msg.content)">
                  <el-button size="small" type="warning" @click="indexToKB(msg.content, 'project')">
                    入项目库
                  </el-button>
                  <el-button size="small" type="primary" @click="indexToKB(msg.content, 'general')">
                    入通用库
                  </el-button>
                  <el-button size="small" type="primary" @click="indexToKB(msg.content, 'both')">
                    都入
                  </el-button>
                </template>
              </div>
            </div>

            <div v-if="loading" class="message ai-msg">
              <div class="message-role">AI助手</div>
              <div class="message-content">
                <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px">
                  <el-icon class="is-loading"><Loading /></el-icon>
                  <span>{{ loadingStatus }}</span>
                </div>
                <div v-if="streamingText" style="font-size:13px;color:#666;line-height:1.6"
                  v-html="renderMarkdown(streamingText)"></div>
              </div>
            </div>
          </div>

          <!-- Suggestion chips -->
          <div v-if="smartSuggestions.length > 0 && !loading" class="suggestion-chips">
            <span style="font-size:11px;color:#999;margin-right:6px">建议：</span>
            <el-tag v-for="s in smartSuggestions" :key="s.text"
              style="cursor:pointer;margin-right:6px;margin-bottom:4px"
              :type="s.type || 'info'"
              size="small"
              @click="useSuggestion(s)">
              {{ s.text }}
            </el-tag>
          </div>

          <!-- Input area -->
          <div class="chat-input">
            <el-input v-model="inputMsg" type="textarea" :rows="8"
              placeholder="输入你的问题，例如：请分析项目的暖通空调能耗是否合理..."
              @keydown.ctrl.enter="sendMessage" />
            <div style="display:flex;justify-content:space-between;align-items:center;margin-top:6px">
              <div style="display:flex;align-items:center;gap:8px">
                <span style="font-size:11px;color:#999">Ctrl+Enter 发送</span>
                <input ref="fileInput" type="file" style="display:none"
                  accept=".pdf,.docx,.doc,.xlsx,.xls,.txt,.csv"
                  @change="onChatFileSelected" />
                <el-button size="small" :disabled="!selectedProjectId || loading"
                  @click="$refs.fileInput.click()">
                  📎 上传数据文件
                </el-button>
                <span v-if="uploading" style="font-size:11px;color:#409eff">提取中...</span>
              </div>
              <el-button type="primary" @click="sendMessage"
                :disabled="!inputMsg.trim() || !selectedProjectId || loading"
                :loading="loading">
                {{ loading ? '分析中...' : '发送' }}
              </el-button>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, nextTick } from 'vue'
import { useProjectStore } from '../stores/project'
import { aiChat, aiWriteSection, saveAiSection, getFormulas, indexToKB as apiIndexToKB, uploadChatFile, sendFeedback, exportExcel } from '../api'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Loading } from '@element-plus/icons-vue'

const store = useProjectStore()
const selectedProjectId = ref(null)
const inputMsg = ref('')
const loading = ref(false)
const uploading = ref(false)
const loadingStatus = ref('正在嗷嗷查资料...')
const streamingText = ref('')
const fileInput = ref(null)
const messages = ref([])
const chatBox = ref(null)
const extractedSummary = ref([])
const lastGeneratedSection = ref('')
const collapsedCats = ref({})
const formulas = ref([])
const projectInfo = ref(null)
const lastAiContent = ref('')

const groupedSummary = computed(() => {
  const cats = {}
  const labelMap = {
    project_basic_info: '项目基本信息',
    building_parameters: '建筑参数',
    energy_consumption: '能源消耗数据',
    energy_coefficients: '折标系数',
    equipment_list: '设备清单',
    energy_saving_measures: '节能措施',
    review_opinions: '审查意见',
    management_regulations: '管理制度',
    contracts: '合同文件',
  }
  for (const item of extractedSummary.value) {
    const label = labelMap[item.category] || item.category || '其他'
    if (!cats[label]) cats[label] = []
    cats[label].push(item)
  }
  return cats
})

// Smart suggestion chips based on project state
const smartSuggestions = computed(() => {
  if (!selectedProjectId.value) return []
  const hasData = extractedSummary.value.length > 0
  const hasEquipment = extractedSummary.value.some(d => d.category === 'equipment_list')
  const hasEnergy = extractedSummary.value.some(d => d.category === 'energy_consumption')
  const hasBuilding = extractedSummary.value.some(d => d.category === 'building_parameters')

  const suggestions = []
  if (hasBuilding && hasEnergy) {
    suggestions.push({ text: '分析项目能耗水平', type: 'primary', msg: '请根据项目数据，分析项目的综合能耗水平是否合理，并与同类项目对比。' })
    suggestions.push({ text: '撰写能源消费章节', type: 'primary', msg: '请撰写第4章项目能源消费情况。', section: '项目能源消费情况' })
  }
  if (hasEquipment) {
    suggestions.push({ text: '分析主要设备能效', type: 'success', msg: '请逐一分析项目主要设备的能效水平，对标国标限值。' })
  }
  if (hasData) {
    suggestions.push({ text: '检查还缺什么数据', type: 'warning', msg: '请根据9章报告结构，检查当前项目数据还缺少哪些关键数据，列出需要补充的资料清单。' })
  }
  if (!hasData) {
    suggestions.push({ text: '如何开始？', type: '', msg: '我刚创建了项目，我应该先上传什么资料？怎么一步步完成节能报告？' })
  }
  return suggestions.slice(0, 4)
})

function toggleCategory(cat) {
  collapsedCats.value[cat] = !collapsedCats.value[cat]
}

onMounted(() => {
  store.fetchProjects()
  getFormulas().then(r => { formulas.value = r.data.formulas }).catch(() => {})
})

async function onProjectChange(projectId) {
  if (!projectId) return
  await store.fetchExtractedData(projectId)
  extractedSummary.value = store.extractedData

  // Get project info from store
  const project = store.projects.find(p => p.id === projectId)
  projectInfo.value = project

  const dataCount = store.extractedData.length
  const catCount = Object.keys(groupedSummary.value).length

  messages.value = [] // reset chat for new project
  messages.value.push({
    role: 'assistant',
    content: [
      `已加载项目「**${project?.name || ''}**」。`,
      ``,
      `**数据概况**：共提取 ${dataCount} 条数据，覆盖 ${catCount} 个类别。`,
      ``,
      `**你可以这样开始**：`,
      `- 问我某个数据的具体含义（如"冷水机组 COP 3.54 这个值怎么样？"）`,
      `- 让我撰写报告章节（如"帮我写项目概况"）`,
      `- 让我检查数据缺口（如"要完成完整报告，还缺什么数据？"）`,
      ``,
      `你想从哪里开始？`,
    ].join('\n'),
  })
  lastAiContent.value = null
}

const CHAPTER_MAP = {
  ch1: { name: '项目概况', text: '请根据项目数据撰写第1章"项目概况"的完整内容。包含项目基本信息、建设内容与规模、主要用能系统概况。' },
  ch3: { name: '项目建设及运营方案节能降碳分析和比选', text: '请撰写第3章"项目建设及运营方案节能降碳分析和比选"。重点分析主要用能设备选型、暖通空调方案、照明方案的技术经济比选。' },
  ch4: { name: '项目能源消费情况', text: '请撰写第4章"项目能源消费情况"。包含电力、天然气、柴油、耗水等能源消费量的详细计算和汇总，按代码计算数据为准。' },
  ch6: { name: '项目拟采取的节能降碳措施', text: '请撰写第6章"项目拟采取的节能降碳措施"。列出项目拟采取的各项节能技术措施，并评估其节能效果。' },
}

function quickAction(action) {
  if (!selectedProjectId.value) {
    ElMessage.warning('请先选择项目')
    return
  }

  if (action === 'review') {
    inputMsg.value = '请审查已生成报告的质量。逐条列出问题（标注严重程度），每条附修改建议。'
    lastGeneratedSection.value = ''
    return
  }
  if (action === 'ai_extract') {
    inputMsg.value = '请对上传的资料文档进行智能提取，识别关键项目参数、能耗数据和节能措施。'
    lastGeneratedSection.value = ''
    return
  }

  const ch = CHAPTER_MAP[action]
  if (ch) {
    inputMsg.value = ch.text
    lastGeneratedSection.value = ch.name
  }
  sendMessage()
}

function useSuggestion(s) {
  inputMsg.value = s.msg
  lastGeneratedSection.value = s.section || ''
  sendMessage()
}

// Template-based questions from "我能帮你做什么" section
const TEMPLATE_MAP = {
  explain_data: '请帮我分析当前项目的能耗数据：各项能耗指标是否合理？与同类项目相比处于什么水平？',
  write_section: '请根据项目数据撰写第1章"项目概况"。',
  find_gaps: '要完成一份完整的9章节能报告，当前项目还缺少哪些关键数据？请列出需要补充的资料清单。',
  review: '请审查我已经生成的内容，从数据来源、对标分析、结论明确性三个维度评价，逐条列出问题和修改建议。',
  explain_standard: 'GB 55015《建筑节能与可再生能源利用通用规范》对建筑的窗墙比、体形系数有什么具体要求？',
}

function askTemplate(key) {
  if (!selectedProjectId.value) {
    ElMessage.warning('请先选择项目')
    return
  }
  const msg = TEMPLATE_MAP[key]
  if (msg) {
    inputMsg.value = msg
    lastGeneratedSection.value = key === 'write_section' ? '项目概况' : ''
    sendMessage()
  }
}

async function sendMessage() {
  if (!inputMsg.value.trim() || !selectedProjectId.value) return

  const msg = inputMsg.value.trim()
  messages.value.push({ role: 'user', content: msg })
  inputMsg.value = ''
  loading.value = true
  loadingStatus.value = '正在嗷嗷查资料...'
  await scrollToBottom()

  const sectionName = lastGeneratedSection.value
  lastGeneratedSection.value = ''

  try {
    if (sectionName) {
      const res = await aiWriteSection(selectedProjectId.value, sectionName, msg)
      const content = res.data.content
      if (content) {
        messages.value.push({ role: 'assistant', content: content })
        lastAiContent.value = content
      } else {
        const chatRes = await aiChat(selectedProjectId.value, msg, messages.value.slice(0, -1))
        messages.value.push({ role: 'assistant', content: chatRes.data.message })
        lastAiContent.value = chatRes.data.message
      }
    } else {
      const res = await aiChat(selectedProjectId.value, msg, messages.value.slice(0, -1))
      messages.value.push({ role: 'assistant', content: res.data.message })
      lastAiContent.value = res.data.message
    }
  } catch (e) {
    messages.value.push({ role: 'assistant', content: '抱歉，AI 服务调用失败' })
  } finally {
    loading.value = false
    streamingText.value = ''
    await scrollToBottom()
  }
}

async function scrollToBottom() {
  await nextTick()
  await nextTick()
  if (chatBox.value) {
    chatBox.value.scrollTop = chatBox.value.scrollHeight
  }
}

function clearChat() {
  messages.value = []
  lastGeneratedSection.value = ''
  lastAiContent.value = null
}

function copyText(text) {
  navigator.clipboard.writeText(text).then(() => ElMessage.success('已复制'))
}

async function insertToReport(text) {
  if (!selectedProjectId.value) {
    ElMessage.warning('请先选择项目')
    return
  }
  try {
    const sectionName = await ElMessageBox.prompt('请输入此内容所属的章节名称', '插入报告', {
      confirmButtonText: '保存',
      cancelButtonText: '取消',
      inputValue: lastGeneratedSection.value || '项目概况',
      inputValidator: (v) => v ? true : '章节名称不能为空',
    })
    await saveAiSection(selectedProjectId.value, sectionName.value, text)
    lastGeneratedSection.value = sectionName.value
    ElMessage.success(`内容已保存到"${sectionName.value}"章节，生成报告时将自动使用`)
  } catch {
    // 用户取消
  }
}

async function saveCurrentContent() {
  if (lastAiContent.value) {
    await insertToReport(lastAiContent.value)
  }
}

async function rateMessage(msg, rating) {
  if (!selectedProjectId.value) return
  try {
    // Find the preceding user message as the question
    const msgIdx = messages.value.indexOf(msg)
    const userMsg = msgIdx > 0 ? messages.value[msgIdx - 1] : null
    const question = userMsg?.role === 'user' ? userMsg.content : ''

    await sendFeedback(
      selectedProjectId.value,
      question,
      msg.content,
      rating,
      lastGeneratedSection.value || '',
      ''
    )
    msg._rated = rating
    ElMessage.success(rating === 1 ? '感谢反馈！该回答将作为优质示例用于模型自训练' : '已记录，我们会改进回答质量')
  } catch (e) {
    ElMessage.error('反馈提交失败')
  }
}

async function onChatFileSelected(event) {
  const file = event.target.files?.[0]
  if (!file || !selectedProjectId.value) return

  uploading.value = true
  try {
    const res = await uploadChatFile(selectedProjectId.value, file)
    const data = res.data
    messages.value.push({
      role: 'assistant',
      content: [
        `**📎 数据文件已处理：${data.file_name}**`,
        ``,
        `- 提取 **${data.extracted_count}** 条数据（置信度 **100%**）`,
        `- 分类: ${Object.entries(data.by_category).map(([k,v]) => `${k}(${v})`).join(', ')}`,
        data.replaced_count > 0 ? `- ⚠️ 替换了 **${data.replaced_count}** 条旧数据` : '',
        ``,
        `数据已入库，现在可以基于这些数据继续撰写报告。`,
      ].filter(Boolean).join('\n'),
    })
    // Refresh extracted data
    await store.fetchExtractedData(selectedProjectId.value)
    extractedSummary.value = store.extractedData
  } catch (e) {
    messages.value.push({
      role: 'assistant',
      content: `❌ 文件处理失败：${e.response?.data?.detail || e.message}`,
    })
  } finally {
    uploading.value = false
    if (fileInput.value) fileInput.value.value = ''
  }
}

function hasTable(text) {
  return text && text.includes('|') && text.includes('---')
}

async function downloadExcel(content) {
  try {
    const res = await exportExcel(content)
    const blob = new Blob([res.data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = 'report_table.xlsx'; a.click()
    URL.revokeObjectURL(url)
    ElMessage.success('Excel 已下载')
  } catch { ElMessage.error('下载失败') }
}

function hasKBEnrichSuggestion(text) {
  if (!text) return false
  const keywords = ['入库', '知识库 enrichment', '入通用库', '入项目库', '都入']
  return keywords.some(kw => text.includes(kw))
}

async function indexToKB(msgContent, kbType) {
  if (!selectedProjectId.value) {
    ElMessage.warning('请先选择项目')
    return
  }
  try {
    // Extract the relevant data content from the AI message
    // Use the full message as the content to index
    const sourceName = `AI助手建议 (${new Date().toLocaleDateString()})`
    const res = await apiIndexToKB(selectedProjectId.value, msgContent, sourceName, kbType)
    if (res.data.status === 'ok') {
      const labels = { project: '项目知识库', general: '通用知识库', both: '项目库+通用库' }
      ElMessage.success(`已入库到 ${labels[kbType] || kbType}`)
    } else {
      ElMessage.error('入库失败: ' + (res.data.errors?.join(', ') || '未知错误'))
    }
  } catch (e) {
    ElMessage.error('入库请求失败: ' + (e.response?.data?.detail || e.message))
  }
}

function renderMarkdown(text) {
  let html = text
  const lines = html.split('\n')
  const result = []
  let inTable = false
  let tableRows = []
  let inCodeBlock = false
  let codeLines = []

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim()

    // Code blocks
    if (line.startsWith('```')) {
      if (inCodeBlock) {
        result.push('<pre style="background:#f5f5f5;padding:8px;border-radius:4px;font-size:12px;overflow-x:auto">' + codeLines.join('\n') + '</pre>')
        codeLines = []
        inCodeBlock = false
      } else {
        inCodeBlock = true
      }
      continue
    }
    if (inCodeBlock) {
      codeLines.push(lines[i])
      continue
    }

    // Table handling
    if (line.startsWith('|') && line.endsWith('|')) {
      if (!inTable) { inTable = true; tableRows = [] }
      if (!/^\|[\s\-:|]+\|$/.test(line)) {
        tableRows.push(line)
      }
    } else {
      if (inTable) {
        result.push(renderTable(tableRows))
        inTable = false; tableRows = []
      }
      result.push(line)
    }
  }
  if (inTable && tableRows.length) {
    result.push(renderTable(tableRows))
  }
  if (inCodeBlock && codeLines.length) {
    result.push('<pre>' + codeLines.join('\n') + '</pre>')
  }

  html = result.join('\n')

  // Inline formatting
  html = html
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code style="background:#f0f0f0;padding:1px 4px;border-radius:3px;font-size:12px">$1</code>')
    .replace(/\n/g, '<br>')
    .replace(/^### (.*$)/gm, '<h4 style="margin:12px 0 4px">$1</h4>')
    .replace(/^## (.*$)/gm, '<h3 style="margin:16px 0 6px;font-size:15px">$1</h3>')
    .replace(/^# (.*$)/gm, '<h2 style="margin:20px 0 8px;font-size:17px">$1</h2>')
    .replace(/^> (.*$)/gm, '<blockquote style="border-left:3px solid #ddd;padding-left:12px;color:#666;margin:4px 0">$1</blockquote>')
    .replace(/^- (.*$)/gm, '<li style="margin-left:20px">$1</li>')

  return html
}

function renderTable(rows) {
  if (rows.length === 0) return ''
  let table = '<table style="border-collapse:collapse;width:100%;margin:8px 0;font-size:12px">'
  for (let i = 0; i < rows.length; i++) {
    const tag = i === 0 ? 'th' : 'td'
    const cells = rows[i].split('|').filter(c => c.trim() !== '')
    table += '<tr>'
    for (const cell of cells) {
      const style = i === 0
        ? 'border:1px solid #ddd;padding:4px 8px;background:#f5f7fa;font-weight:bold'
        : 'border:1px solid #ddd;padding:4px 8px'
      table += `<${tag} style="${style}">${cell.trim()}</${tag}>`
    }
    table += '</tr>'
  }
  table += '</table>'
  return table
}
</script>

<style scoped>
.ai-container { height: calc(100vh - 100px); }
.chat-card :deep(.el-card__body) {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 10px;
}
.chat-messages {
  flex: 1;
  overflow-y: auto;
  padding: 10px 0;
}
.chat-input {
  flex-shrink: 0;
  padding-top: 10px;
  border-top: 1px solid #ebeef5;
}
.welcome-area {
  text-align: center;
  padding: 40px 20px;
}
.message {
  margin-bottom: 16px;
  padding: 10px 14px;
  border-radius: 8px;
  max-width: 85%;
}
.user-msg {
  background: #409eff;
  color: white;
  margin-left: auto;
}
.ai-msg {
  background: #f0f2f5;
  margin-right: auto;
}
.message-role {
  font-size: 12px;
  font-weight: bold;
  margin-bottom: 4px;
  opacity: 0.7;
}
.message-content {
  font-size: 14px;
  line-height: 1.6;
  word-break: break-word;
}
.msg-actions {
  margin-top: 8px;
  display: flex;
  gap: 8px;
}
.suggestion-chips {
  padding: 6px 12px;
  border-top: 1px solid #ebeef5;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
}
</style>
