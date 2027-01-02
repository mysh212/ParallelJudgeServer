<template>
  <el-menu class="vertical_menu"
           :collapse="collapsed"
           :collapse-transition="false"
           :router="true"
           :default-active="currentPath">
    <div class="brand" :class="{'brand-collapsed': collapsed}">
      <img src="../../../assets/logo.svg" alt="oj admin" class="brand-logo"/>
      <div v-if="!collapsed" class="brand-text">
        <span class="brand-name">OnlineJudge</span>
        <span class="brand-sub">{{$t('m.Admin_Console')}}</span>
      </div>
    </div>
    <el-menu-item index="/">
      <i class="el-icon-fa-dashboard"></i>
      <span slot="title">{{$t('m.Dashboard')}}</span>
    </el-menu-item>
    <el-submenu v-if="isSuperAdmin || isStaff" index="general">
      <template slot="title"><i class="el-icon-menu"></i><span>{{$t('m.General')}}</span></template>
      <el-menu-item index="/user">{{$t('m.User')}}</el-menu-item>
      <el-menu-item index="/announcement">{{$t('m.Announcement')}}</el-menu-item>
      <el-menu-item v-if="isSuperAdmin" index="/user-activity-log">{{$t('m.Activity_Log')}}</el-menu-item>
      <el-menu-item v-if="isSuperAdmin" index="/conf">{{$t('m.System_Config')}}</el-menu-item>
      <el-menu-item v-if="isSuperAdmin" index="/judge-server">{{$t('m.Judge_Server')}}</el-menu-item>
      <el-menu-item v-if="isSuperAdmin" index="/prune-test-case">{{$t('m.Prune_Test_Case')}}</el-menu-item>
    </el-submenu>
    <el-submenu index="problem" v-if="hasProblemPermission">
      <template slot="title"><i class="el-icon-fa-bars"></i><span>{{$t('m.Problem')}}</span></template>
      <el-menu-item index="/problems">{{$t('m.Problem_List')}}</el-menu-item>
      <el-menu-item index="/problem-sets">{{$t('m.Problem_Sets')}}</el-menu-item>
      <el-menu-item index="/problem/create">{{$t('m.Create_Problem')}}</el-menu-item>
      <el-menu-item index="/problem/batch_ops">{{$t('m.Export_Import_Problem')}}</el-menu-item>

    </el-submenu>
    <el-submenu index="contest">
      <template slot="title"><i class="el-icon-fa-trophy"></i><span>{{$t('m.Contest')}}</span></template>
      <el-menu-item index="/contest">{{$t('m.Contest_List')}}</el-menu-item>
      <el-menu-item index="/contest/create">{{$t('m.Create_Contest')}}</el-menu-item>
    </el-submenu>
  </el-menu>
</template>

<script>
  import {mapGetters} from 'vuex'

  export default {
    name: 'SideMenu',
    props: {
      collapsed: {
        type: Boolean,
        default: false
      }
    },
    data () {
      return {
        currentPath: ''
      }
    },
    mounted () {
      this.currentPath = this.$route.path
    },
    watch: {
      '$route' (to) {
        this.currentPath = to.path
      }
    },
    computed: {
      ...mapGetters(['user', 'isSuperAdmin', 'isStaff', 'hasProblemPermission'])
    }
  }
</script>

<style scoped lang="less">
  .vertical_menu {
    overflow-x: hidden;
    overflow-y: auto;
    width: 232px;
    height: 100%;
    position: fixed !important;
    z-index: 100;
    top: 0;
    bottom: 0;
    left: 0;
    transition: width .18s ease;

    &.el-menu--collapse {
      width: 64px;
    }

    .brand {
      height: 60px;
      display: flex;
      align-items: center;
      gap: 11px;
      padding: 0 18px;
      margin-bottom: 8px;
      border-bottom: 1px solid var(--adm-border);
      overflow: hidden;

      .brand-logo {
        width: 34px;
        height: 34px;
        flex: 0 0 34px;
        border-radius: 9px;
        object-fit: contain;
      }

      .brand-text {
        display: flex;
        flex-direction: column;
        line-height: 1.25;
        min-width: 0;
      }

      .brand-name {
        font-size: 15px;
        font-weight: 800;
        letter-spacing: -.01em;
        color: var(--adm-text);
        white-space: nowrap;
      }

      .brand-sub {
        font-size: 11px;
        color: var(--adm-text-3);
        white-space: nowrap;
        letter-spacing: .04em;
        text-transform: uppercase;
      }

      &.brand-collapsed {
        justify-content: center;
        padding: 0;
      }
    }
  }
</style>
