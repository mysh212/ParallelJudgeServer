<template>
  <div class="container" :class="{'is-collapsed': sidebarCollapsed}">
    <SideMenu :collapsed="sidebarCollapsed"></SideMenu>
    <header id="header">
      <div class="header-left">
        <button type="button" class="header-icon-btn collapse-btn"
                :title="sidebarCollapsed ? $t('m.Expand_Sidebar') : $t('m.Collapse_Sidebar')"
                @click="toggleSidebar">
          <i :class="sidebarCollapsed ? 'el-icon-s-unfold' : 'el-icon-s-fold'"></i>
        </button>
        <h1 class="header-page-title">{{ pageTitle }}</h1>
      </div>
      <div class="header-actions">
        <button type="button" class="header-icon-btn" :title="$t('m.Latex_Editor')" @click="katexVisible=true">
          <i class="el-icon-fa-font"></i>
        </button>
        <screen-full :width="17" :height="17" class="header-fullscreen"></screen-full>
        <el-dropdown trigger="click" @command="handleCommand">
          <span class="user-chip">
            <span class="user-avatar">{{ (user.username || '?').charAt(0).toUpperCase() }}</span>
            <span class="user-name">{{ user.username }}</span>
            <i class="el-icon-arrow-down user-caret"></i>
          </span>
          <el-dropdown-menu slot="dropdown">
            <el-dropdown-item command="logout" icon="el-icon-switch-button">{{$t('m.Logout')}}</el-dropdown-item>
          </el-dropdown-menu>
        </el-dropdown>
      </div>
    </header>
    <main class="content-app">
      <transition name="fadeInUp" mode="out-in">
        <router-view :key="$route.path"></router-view>
      </transition>
      <div class="footer">
        Build Version: {{ version }}
      </div>
    </main>

    <el-dialog :title="$t('m.Latex_Editor')" :visible.sync="katexVisible">
      <KatexEditor></KatexEditor>
    </el-dialog>
  </div>
</template>

<script>
  import { types } from '@/store'
  import { mapGetters } from 'vuex'
  import SideMenu from '../components/SideMenu.vue'
  import ScreenFull from '@admin/components/ScreenFull.vue'
  import KatexEditor from '@admin/components/KatexEditor.vue'
  import api from '../api'

  const SIDEBAR_STORAGE_KEY = 'admin_sidebar_collapsed'

  export default {
    name: 'app',
    data () {
      return {
        version: process.env.VERSION,
        katexVisible: false,
        sidebarCollapsed: window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === '1'
      }
    },
    components: {
      SideMenu,
      KatexEditor,
      ScreenFull
    },
    beforeRouteEnter (to, from, next) {
      api.getProfile().then(res => {
        if (!res.data.data) {
          // not login
          next({name: 'login'})
        } else {
          next(vm => {
            vm.$store.commit(types.CHANGE_PROFILE, {profile: res.data.data})
          })
        }
      })
    },
    methods: {
      handleCommand (command) {
        if (command === 'logout') {
          api.logout().then(() => {
            this.$router.push({name: 'login'})
          })
        }
      },
      toggleSidebar () {
        this.sidebarCollapsed = !this.sidebarCollapsed
        window.localStorage.setItem(SIDEBAR_STORAGE_KEY, this.sidebarCollapsed ? '1' : '0')
      }
    },
    computed: {
      ...mapGetters(['user']),
      pageTitle () {
        const path = this.$route.path
        const t = (key) => this.$t('m.' + key)
        if (path === '/') return t('Dashboard')
        if (path === '/user') return t('User')
        if (path === '/user-activity-log') return t('Activity_Log')
        if (path === '/announcement') return t('Announcement')
        if (path === '/conf') return t('System_Config')
        if (path === '/judge-server') return t('Judge_Server')
        if (path === '/prune-test-case') return t('Prune_Test_Case')
        if (path === '/problems') return t('Problem_List')
        if (path === '/problem-sets') return t('Problem_Sets')
        if (path === '/problem/create') return t('Create_Problem')
        if (path.indexOf('/problem/edit/') === 0) return t('Edit_Problem')
        if (path === '/problem/batch_ops') return t('Export_Import_Problem')
        if (path === '/contest') return t('Contest_List')
        if (path === '/contest/create') return t('Create_Contest')
        if (path.indexOf('/contest/') === 0 && /\/edit$/.test(path)) return t('Edit_Contest')
        if (path.indexOf('/contest/') === 0 && path.indexOf('/problem') !== -1) return t('Contest_Problem_List')
        if (path.indexOf('/contest/') === 0) return t('Contest')
        return t('Dashboard')
      }
    }
  }
</script>

<style lang="less">
  a {
    background-color: transparent;
  }

  a:active, a:hover {
    outline-width: 0
  }

  img {
    border-style: none
  }

  * {
    box-sizing: border-box;
  }

  .container {
    font-weight: 400;
    height: 100%;
    -webkit-font-smoothing: antialiased;
    background: var(--adm-bg);
    overflow-y: auto;
    min-width: 1024px;
  }

  #header {
    position: sticky;
    top: 0;
    z-index: 90;
    height: 60px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 0 28px 0 256px;
    background: rgba(255, 255, 255, .86);
    backdrop-filter: saturate(180%) blur(10px);
    border-bottom: 1px solid var(--adm-border);
    transition: padding-left .18s ease;

    .header-left {
      display: flex;
      align-items: center;
      gap: 14px;
      min-width: 0;
    }

    .header-page-title {
      margin: 0;
      font-size: 16px;
      font-weight: 700;
      color: var(--adm-text);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .header-actions {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-shrink: 0;
    }

    .header-icon-btn {
      width: 36px;
      height: 36px;
      border: none;
      border-radius: 10px;
      background: transparent;
      color: var(--adm-text-2);
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-size: 16px;
      transition: background-color .15s ease, color .15s ease;

      &:hover {
        background: #eef1f6;
        color: var(--adm-text);
      }
    }

    .header-fullscreen {
      padding: 9px;
      border-radius: 10px;
      cursor: pointer;
      transition: background-color .15s ease;

      &:hover {
        background: #eef1f6;
      }
    }

    .user-chip {
      display: inline-flex;
      align-items: center;
      gap: 9px;
      padding: 4px 10px 4px 5px;
      border-radius: 999px;
      cursor: pointer;
      outline: none;
      transition: background-color .15s ease;

      &:hover {
        background: #eef1f6;
      }

      .user-avatar {
        width: 30px;
        height: 30px;
        border-radius: 50%;
        background: linear-gradient(135deg, #5aa9ff, #2f7fe0);
        color: #fff;
        font-size: 13px;
        font-weight: 700;
        display: inline-flex;
        align-items: center;
        justify-content: center;
      }

      .user-name {
        font-size: 13.5px;
        font-weight: 600;
        color: var(--adm-text);
        max-width: 160px;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }

      .user-caret {
        font-size: 11px;
        color: var(--adm-text-3);
      }
    }
  }

  .container.is-collapsed #header {
    padding-left: 88px;
  }

  .content-app {
    padding: 24px 28px 40px 256px;
    transition: padding-left .18s ease;
  }

  .container.is-collapsed .content-app {
    padding-left: 88px;
  }

  .footer {
    margin: 22px 0 4px;
    text-align: center;
    font-size: 12px;
    color: var(--adm-text-3);
  }

  @keyframes fadeInUp {
    from {
      opacity: 0;
      transform: translate3d(0, 10px, 0);
    }

    to {
      opacity: 1;
      transform: none;
    }
  }

  .fadeInUp-enter-active {
    animation: fadeInUp .24s ease-out;
  }
</style>
