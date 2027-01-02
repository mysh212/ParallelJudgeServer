<template>
  <el-row type="flex" :gutter="20">
    <el-col :md="10" :lg="8">
      <el-card class="admin-info">
        <el-row :gutter="20">
          <el-col :span="10">
            <img class="avatar" :src="profile.avatar"/>
          </el-col>
          <el-col :span="14">
            <p class="admin-info-name">{{user.username}}</p>
            <p>{{user.admin_type | adminType}}</p>
          </el-col>
        </el-row>
        <hr/>
        <div class="last-info">
          <p class="last-info-title">{{$t('m.Last_Login')}}</p>
          <el-form label-width="80px" class="last-info-body">
            <el-form-item label="Time:">
              <span>{{session.last_activity | localtime}}</span>
            </el-form-item>
            <el-form-item label="IP:">
              <span>{{session.ip}}</span>
            </el-form-item>
            <el-form-item label="OS">
              <span>{{os}}</span>
            </el-form-item>
            <el-form-item label="Browser:">
              <span>{{browser}}</span>
            </el-form-item>
          </el-form>
        </div>
      </el-card>
      <panel :title="$t('m.System_Overview')" v-if="isStaff || isSuperAdmin">
        <p>{{$t('m.DashBoardJudge_Server')}}:  {{infoData.judge_server_count}}</p>
        <p>{{$t('m.HTTPS_Status')}}:
          <el-tag :type="https ? 'success' : 'danger'" size="small">
            {{ https ? 'Enabled' : 'Disabled'}}
          </el-tag>
        </p>
        <p>{{$t('m.Force_HTTPS')}}:
          <el-tag :type="forceHttps ? 'success' : 'danger'" size="small">
            {{forceHttps ? 'Enabled' : 'Disabled'}}
          </el-tag>
        </p>
        <p>{{$t('m.CDN_HOST')}}:
          <el-tag :type="cdn ? 'success' : 'warning'" size="small">
            {{cdn ? cdn : 'Not Use'}}
          </el-tag>
        </p>
      </panel>
    </el-col>

    <el-col :md="14" :lg="16" v-if="isStaff || isSuperAdmin">
      <div class="info-container">
        <info-card color="#409eff" icon="el-icon-fa-users" :message="$t('m.Total_Users')" iconSize="21px" class="info-item"
                   :value="infoData.user_count"></info-card>
        <info-card color="#22c55e" icon="el-icon-fa-list" :message="$t('m.Today_Submissions')" iconSize="21px" class="info-item"
                   :value="infoData.today_submission_count"></info-card>
        <info-card color="#f59e0b" icon="el-icon-fa-trophy" :message="$t('m.Recent_Contests')" iconSize="21px" class="info-item"
                   :value="infoData.recent_contest_count"></info-card>
      </div>
      <panel style="margin-top: 5px">
        <span slot="title">{{$t('m.Commit_Log')}}</span>
        <el-tabs v-model="activeBranch" v-loading="loadingBranches" class="commit-tabs">
          <el-tab-pane v-for="branch in branches" :key="branch" :label="branch" :name="branch">
            <div v-if="branch === activeBranch" v-loading="loadingCommits" class="commit-list-wrap">
              <div v-if="logError" class="commit-error">
                <span>{{$t('m.Commit_Log_Load_Failed')}}</span>
                <el-button type="text" @click="loadCommits(activeBranch)">{{$t('m.Commit_Log_Retry')}}</el-button>
              </div>
              <ul v-else-if="commits.length" class="commit-list">
                <li v-for="commit in commits" :key="commit.sha" class="commit-item">
                  <img v-if="commit.avatar_url" :src="commit.avatar_url" class="commit-avatar" alt="">
                  <span v-else class="commit-avatar commit-avatar-placeholder">
                    <i class="el-icon-fa-user-circle"></i>
                  </span>
                  <div class="commit-content">
                    <a :href="commit.url" target="_blank" rel="noopener noreferrer"
                       class="commit-title" :title="commit.message">{{commit.title}}</a>
                    <div class="commit-meta">
                      <a :href="commit.url" target="_blank" rel="noopener noreferrer"
                         class="commit-sha" :title="$t('m.Commit_Log_View')">{{commit.short_sha}}</a>
                      <span class="commit-author">{{commit.author}}</span>
                      <span class="commit-date">{{commit.date | localtime}}</span>
                    </div>
                  </div>
                </li>
              </ul>
              <div v-else-if="!loadingCommits" class="commit-empty">{{$t('m.Commit_Log_Empty')}}</div>
            </div>
          </el-tab-pane>
        </el-tabs>
      </panel>
    </el-col>
  </el-row>
</template>


<script>
  import { mapGetters } from 'vuex'
  import browserDetector from 'browser-detect'
  import InfoCard from '@admin/components/infoCard.vue'
  import api from '@admin/api'

  export default {
    name: 'dashboard',
    components: {
      InfoCard
    },
    data () {
      return {
        infoData: {
          user_count: 0,
          recent_contest_count: 0,
          today_submission_count: 0,
          judge_server_count: 0,
          env: {}
        },
        session: {},
        branches: [],
        activeBranch: '',
        commits: [],
        branchCommits: {},
        loadingBranches: false,
        loadingCommits: false,
        logError: false
      }
    },
    mounted () {
      if (this.isStaff || this.isSuperAdmin) {
        api.getDashboardInfo().then(resp => {
          this.infoData = resp.data.data
        }, () => {
        })
        this.loadBranches()
      }
      api.getSessions().then(resp => {
        this.parseSession(resp.data.data)
      }, () => {
      })
    },
    watch: {
      activeBranch (branch) {
        if (!branch) {
          return
        }
        if (this.branchCommits[branch]) {
          this.commits = this.branchCommits[branch]
          this.logError = false
          return
        }
        this.loadCommits(branch)
      }
    },
    methods: {
      parseSession (sessions) {
        let session = sessions[0]
        if (sessions.length > 1) {
          session = sessions.filter(s => !s.current_session).sort((a, b) => {
            return new Date(b.last_activity) - new Date(a.last_activity)
          })[0]
        }
        this.session = session
      },
      loadBranches () {
        this.loadingBranches = true
        api.getCommitBranches().then(resp => {
          this.loadingBranches = false
          const data = resp.data.data || {}
          this.branches = data.branches || []
          const preferred = data.default_branch || this.branches[0]
          // assigning the active branch triggers the watcher which loads its commits
          this.activeBranch = this.branches.includes(preferred) ? preferred : (this.branches[0] || '')
        }, () => {
          this.loadingBranches = false
          this.logError = true
        })
      },
      loadCommits (branch) {
        if (!branch) {
          return
        }
        this.loadingCommits = true
        this.logError = false
        api.getBranchCommits(branch).then(resp => {
          this.loadingCommits = false
          const commits = (resp.data.data && resp.data.data.commits) || []
          this.$set(this.branchCommits, branch, commits)
          // a branch switch may have happened while the request was in flight
          if (branch === this.activeBranch) {
            this.commits = commits
          }
        }, () => {
          this.loadingCommits = false
          if (branch === this.activeBranch) {
            this.logError = true
          }
        })
      }
    },
    computed: {
      ...mapGetters(['profile', 'user', 'isStaff', 'isSuperAdmin']),
      cdn () {
        return this.infoData.env.STATIC_CDN_HOST
      },
      https () {
        return document.URL.slice(0, 5) === 'https'
      },
      forceHttps () {
        return this.infoData.env.FORCE_HTTPS
      },
      browser () {
        let b = browserDetector(this.session.user_agent)
        if (b.name && b.version) {
          return b.name + ' ' + b.version
        } else {
          return 'Unknown'
        }
      },
      os () {
        let b = browserDetector(this.session.user_agent)
        return b.os ? b.os : 'Unknown'
      }
    }
  }
</script>

<style lang="less">
  .admin-info {
    margin-bottom: 20px;
    &-name {
      font-size: 20px;
      font-weight: 800;
      margin-bottom: 8px;
      color: var(--adm-text);
      letter-spacing: -.01em;
    }
    .avatar {
      max-width: 100%;
      border-radius: 16px;
    }
    .last-info {
      &-title {
        font-size: 16px;
      }
      &-body {
        .el-form-item {
          margin-bottom: 5px;
        }
      }
    }
  }

  .info-container {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 14px;
    margin-bottom: 20px;

    .info-item {
      min-width: 0;
      margin: 0;
    }
  }

  .commit-tabs {
    .el-tabs__header {
      margin-bottom: 10px;
    }
    .el-tab-pane {
      min-height: 120px;
    }
  }

  .commit-list-wrap {
    min-height: 120px;
  }

  .commit-list {
    list-style: none;
    margin: 0;
    padding: 0;
  }

  .commit-item {
    display: flex;
    align-items: flex-start;
    padding: 8px 0;
    border-bottom: 1px solid #ebeef5;

    &:last-child {
      border-bottom: none;
    }
  }

  .commit-avatar {
    width: 28px;
    height: 28px;
    border-radius: 50%;
    margin-right: 10px;
    flex: 0 0 28px;
    object-fit: cover;
  }

  .commit-avatar-placeholder {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 24px;
    color: #c0c4cc;
  }

  .commit-content {
    min-width: 0;
    flex: 1;
  }

  .commit-title {
    display: block;
    color: #303133;
    font-size: 13px;
    line-height: 1.4;
    word-break: break-word;

    &:hover {
      color: #409eff;
    }
  }

  .commit-meta {
    margin-top: 3px;
    font-size: 12px;
    color: #909399;
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .commit-sha {
    font-family: Menlo, Consolas, monospace;
    color: #409eff;
  }

  .commit-empty,
  .commit-error {
    padding: 24px 0;
    text-align: center;
    color: #909399;
    font-size: 13px;
  }

  .commit-error .el-button {
    margin-left: 8px;
  }

</style>
