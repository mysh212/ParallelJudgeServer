<template>
  <div class="view">
    <Panel :title="$t('m.Activity_Log_Title')">
      <div slot="header" class="panel-toolbar activity-toolbar">
        <el-input v-model="filters.username" :placeholder="$t('m.Activity_Log_Username_Placeholder')" @keyup.enter.native="search"></el-input>
        <el-input v-model="filters.action" :placeholder="$t('m.Activity_Log_Action_Placeholder')" @keyup.enter.native="search"></el-input>
        <el-input class="filter-keyword" v-model="filters.keyword" :placeholder="$t('m.Activity_Log_Keyword_Placeholder')" @keyup.enter.native="search"></el-input>
        <el-button type="primary" icon="el-icon-search" @click="search">{{$t('m.Activity_Log_Search')}}</el-button>
      </div>
      <el-table v-loading="loading" :data="logs" style="width: 100%">
        <el-table-column prop="id" label="ID" width="80"></el-table-column>
        <el-table-column prop="create_time" :label="$t('m.Activity_Log_Col_Time')" width="170">
          <template slot-scope="scope">{{scope.row.create_time | localtime}}</template>
        </el-table-column>
        <el-table-column prop="username" :label="$t('m.Activity_Log_Col_User')" width="140">
          <template slot-scope="scope">{{scope.row.username || '-'}}</template>
        </el-table-column>
        <el-table-column prop="action" :label="$t('m.Activity_Log_Col_Action')" width="220">
          <template slot-scope="scope">{{actionLabel(scope.row.action)}}</template>
        </el-table-column>
        <el-table-column prop="target" :label="$t('m.Activity_Log_Col_Target')" width="180">
          <template slot-scope="scope">{{scope.row.target || '-'}}</template>
        </el-table-column>
        <el-table-column prop="ip" label="IP" width="140">
          <template slot-scope="scope">{{scope.row.ip || '-'}}</template>
        </el-table-column>
        <el-table-column :label="$t('m.Activity_Log_Col_Detail')" min-width="220">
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
      actionLabel (action) {
        const key = 'm.Log_Action_' + action
        return this.$te(key) ? this.$t(key) : action
      },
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
  .activity-toolbar .el-input {
    width: 150px !important;
  }
  .activity-toolbar .filter-keyword {
    width: 210px !important;
  }
  .detail {
    word-break: break-all;
    font-size: 12px;
    color: #666;
  }
  @media (max-width: 1360px) {
    .activity-toolbar .el-input {
      width: 130px !important;
    }
    .activity-toolbar .filter-keyword {
      width: 170px !important;
    }
  }
</style>
