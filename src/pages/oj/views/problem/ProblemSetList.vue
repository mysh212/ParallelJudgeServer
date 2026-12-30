<template>
  <div class="problem-set-list">
    <Panel shadow v-if="!loading && groups.length === 0" :padding="20">
      <p class="empty-group">{{$t('m.No_Problem_Set')}}</p>
    </Panel>
    <Panel shadow v-for="group in groups" :key="group.key" :padding="15" class="set-group">
      <div slot="title">{{group.title}}</div>
      <div v-if="group.description" class="group-desc">{{group.description}}</div>
      <Row v-if="group.lists.length" :gutter="16">
        <Col v-for="item in group.lists" :key="item.id" :span="8" class="set-col">
          <Card :bordered="false" class="set-card" @click.native="goDetail(item.id)">
            <p class="set-title">{{item.title}}</p>
            <p class="set-desc">{{item.description || '&nbsp;'}}</p>
            <Progress :percent="progressPercent(item)" :stroke-width="8"
                      :status="item.total && item.solved === item.total ? 'success' : 'normal'"></Progress>
            <div class="set-progress">
              <span>{{$t('m.Progress')}}: {{item.solved}} / {{item.total}}</span>
              <span>{{$t('m.Attempted')}}: {{item.attempted}}</span>
            </div>
          </Card>
        </Col>
      </Row>
      <p v-else class="empty-group">{{$t('m.No_Problem_Set')}}</p>
    </Panel>
  </div>
</template>

<script>
  import api from '@oj/api'

  export default {
    name: 'ProblemSetList',
    data () {
      return {
        folders: [],
        uncategorized: [],
        loading: false
      }
    },
    mounted () {
      this.getProblemSets()
    },
    computed: {
      groups () {
        const result = this.folders.map(folder => ({
          key: 'folder-' + folder.id,
          title: folder.name,
          description: folder.description,
          lists: folder.lists
        }))
        if (this.uncategorized.length) {
          result.push({
            key: 'uncategorized',
            title: this.$t('m.Uncategorized'),
            description: '',
            lists: this.uncategorized
          })
        }
        return result
      }
    },
    methods: {
      getProblemSets () {
        this.loading = true
        api.getProblemSets().then(res => {
          this.loading = false
          this.folders = res.data.data.results || []
          this.uncategorized = res.data.data.uncategorized || []
        }).catch(() => {
          this.loading = false
        })
      },
      progressPercent (item) {
        return item.total ? Math.round(item.solved * 100 / item.total) : 0
      },
      goDetail (id) {
        this.$router.push({name: 'problem-set-details', params: {problemSetID: id}})
      }
    }
  }
</script>

<style scoped lang="less">
  .problem-set-list {
    .set-group {
      margin-bottom: 20px;
    }
    .group-desc {
      margin-bottom: 12px;
      color: #808695;
    }
    .set-col {
      margin-bottom: 15px;
    }
    .set-card {
      cursor: pointer;
      border-radius: 4px;
      transition: box-shadow 0.2s;
      &:hover {
        box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1);
      }
    }
    .set-title {
      font-size: 16px;
      font-weight: 600;
      margin-bottom: 5px;
    }
    .set-desc {
      color: #808695;
      min-height: 22px;
      margin-bottom: 10px;
    }
    .set-progress {
      display: flex;
      justify-content: space-between;
      font-size: 12px;
      color: #808695;
    }
    .empty-group {
      color: #808695;
    }
  }
</style>
