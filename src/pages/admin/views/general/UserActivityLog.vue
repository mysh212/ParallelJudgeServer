<template>
  <div class="view">
    <Panel title="User Activity Logs">
      <div slot="header">
        <el-row :gutter="16">
          <el-col :span="6">
            <el-input v-model="filters.username" placeholder="Username" @keyup.enter.native="search"></el-input>
          </el-col>
          <el-col :span="6">
            <el-input v-model="filters.action" placeholder="Action" @keyup.enter.native="search"></el-input>
          </el-col>
          <el-col :span="8">
            <el-input v-model="filters.keyword" placeholder="Keyword" @keyup.enter.native="search"></el-input>
          </el-col>
          <el-col :span="4">
            <el-button type="primary" icon="el-icon-search" @click="search">Search</el-button>
          </el-col>
        </el-row>
      </div>
      <el-table v-loading="loading" :data="logs" style="width: 100%">
        <el-table-column prop="id" label="ID" width="80"></el-table-column>
        <el-table-column prop="create_time" label="Time" width="170">
          <template slot-scope="scope">{{scope.row.create_time | localtime}}</template>
        </el-table-column>
        <el-table-column prop="username" label="User" width="140">
          <template slot-scope="scope">{{scope.row.username || '-'}}</template>
        </el-table-column>
        <el-table-column prop="action" label="Action" width="220"></el-table-column>
        <el-table-column prop="target" label="Target" width="180">
          <template slot-scope="scope">{{scope.row.target || '-'}}</template>
        </el-table-column>
        <el-table-column prop="ip" label="IP" width="140">
          <template slot-scope="scope">{{scope.row.ip || '-'}}</template>
        </el-table-column>
        <el-table-column label="Detail" min-width="220">
          <template slot-scope="scope">
            <span class="detail">{{formatDetail(scope.row.detail)}}</span>
          </template>
        </el-table-column>
      </el-table>
      <div class="panel-options">
        <el-pagination
          class="page"
          layout="prev, pager, next"
          @current-change="currentChange"
          :page-size="pageSize"
          :total="total">
        </el-pagination>
      </div>
    </Panel>
  </div>
</template>

<script>
  import api from '../../api.js'

  export default {
    name: 'UserActivityLog',
    data () {
      return {
        loading: false,
        logs: [],
        total: 0,
        pageSize: 20,
        page: 1,
        filters: {
          username: '',
          action: '',
          keyword: ''
        }
      }
    },
    mounted () {
      this.getLogs()
    },
    methods: {
      currentChange (page) {
        this.page = page
        this.getLogs()
      },
      search () {
        this.page = 1
        this.getLogs()
      },
      formatDetail (detail) {
        if (!detail || (typeof detail === 'object' && Object.keys(detail).length === 0)) {
          return '-'
        }
        try {
          return JSON.stringify(detail)
        } catch (e) {
          return String(detail)
        }
      },
      getLogs () {
        this.loading = true
        const params = {}
        if (this.filters.username) params.username = this.filters.username
        if (this.filters.action) params.action = this.filters.action
        if (this.filters.keyword) params.keyword = this.filters.keyword
        api.getUserActivityLogs((this.page - 1) * this.pageSize, this.pageSize, params).then(res => {
          this.loading = false
          this.logs = res.data.data.results
          this.total = res.data.data.total
        }, () => {
          this.loading = false
        })
      }
    }
  }
</script>

<style scoped>
  .detail {
    word-break: break-all;
    font-size: 12px;
    color: #666;
  }
</style>
