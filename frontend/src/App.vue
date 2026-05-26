<template>
  <el-container class="app-container">
    <el-header class="app-header">
      <div class="header-left">
        <h2 @click="$router.push('/')" style="cursor:pointer">节能报告系统</h2>
      </div>
      <div class="header-right">
        <el-button @click="$router.push('/')">项目列表</el-button>
        <el-button type="success" @click="$router.push('/knowledge-base')">知识库</el-button>
        <el-button type="warning" @click="$router.push('/ai-assistant')">AI助手</el-button>
      </div>
    </el-header>
    <el-main>
      <router-view />
    </el-main>
  </el-container>
</template>

<script setup>
</script>

<style>
body { margin: 0; font-family: 'Microsoft YaHei', sans-serif; }
.app-container { min-height: 100vh; background: #f0f2f5; }
.app-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #409eff;
  color: white;
  padding: 0 20px;
}
.app-header h2 { color: white; margin: 0; }
.header-right .el-button { margin-left: 10px; }
</style>
