<template>
  <div class="problem-set-detail">
    <Panel shadow :padding="20">
      <div slot="title">
        <a @click="$router.push({name: 'problem-set-list'})">
          <Icon type="arrow-left-c"></Icon>
        </a>
        {{problemSet.title}}
        <Tag v-if="problemSet.folder_name" color="blue">{{problemSet.folder_name}}</Tag>
      </div>
      <p v-if="problemSet.description" class="set-description">{{problemSet.description}}</p>
      <div class="progress-summary">
        <span>{{$t('m.Progress')}}: {{problemSet.solved}} / {{problemSet.total}}</span>
        <Progress :percent="progressPercent" :stroke-width="10"
                  :status="problemSet.total && problemSet.solved === problemSet.total ? 'success' : 'normal'"
                  style="flex: 1; margin: 0 20px"></Progress>
        <span>{{$t('m.Attempted')}}: {{problemSet.attempted}}</span>
      </div>
      <Table :columns="columns" :data="problemSet.problems || []" :loading="loading" style="width: 100%"></Table>
    </Panel>
  </div>
</template>

<script>
  import api from '@oj/api'
  import { ProblemMixin } from '@oj/components/mixins'

  export default {
    name: 'ProblemSetDetail',
    mixins: [ProblemMixin],
    data () {
      return {
        problemSet: {},
        loading: false
      }
    },
    mounted () {
      this.getProblemSet()
    },
    computed: {
      progressPercent () {
        return this.problemSet.total ? Math.round(this.problemSet.solved * 100 / this.problemSet.total) : 0
      },
      columns () {
        return [
          {
            title: '#',
            key: '_id',
            width: 90,
            render: (h, params) => h('Button', {
              props: {type: 'text', size: 'large'},
              on: {click: () => this.goProblem(params.row._id)}
            }, params.row._id)
          },
          {
            title: this.$t('m.Title'),
            render: (h, params) => h('Button', {
              props: {type: 'text', size: 'large'},
              on: {click: () => this.goProblem(params.row._id)},
              style: {whiteSpace: 'normal', textAlign: 'left'}
            }, params.row.title)
          },
          {
            title: this.$t('m.Level'),
            width: 100,
            render: (h, params) => {
              const level = params.row.difficulty
              const color = level === 'Low' ? 'green' : level === 'High' ? 'yellow' : 'blue'
              return h('Tag', {props: {color}}, this.$i18n.t('m.' + level))
            }
          },
          {
            title: this.$t('m.Status'),
            width: 120,
            render: (h, params) => {
              if (params.row.solved) {
                return h('Tag', {props: {color: 'green'}}, this.$t('m.Solved'))
              }
              if (params.row.my_status !== null && params.row.my_status !== undefined) {
                return h('Tag', {props: {color: 'red'}}, this.$t('m.Attempted'))
              }
              return h('span', '-')
            }
          },
          {
            title: this.$t('m.Total'),
            key: 'submission_number',
            width: 90
          },
          {
            title: this.$t('m.AC_Rate'),
            width: 110,
            render: (h, params) => h('span',
              this.getACRate(params.row.accepted_number, params.row.submission_number))
          }
        ]
      }
    },
    methods: {
      getProblemSet () {
        this.loading = true
        api.getProblemSet(this.$route.params.problemSetID).then(res => {
          this.loading = false
          this.problemSet = res.data.data
        }).catch(() => {
          this.loading = false
          this.problemSet = {}
        })
      },
      goProblem (problemID) {
        this.$router.push({name: 'problem-details', params: {problemID}})
      }
    }
  }
</script>

<style scoped lang="less">
  .problem-set-detail {
    .set-description {
      margin-bottom: 15px;
      color: #515a6e;
    }
    .progress-summary {
      display: flex;
      align-items: center;
      margin-bottom: 15px;
    }
  }
</style>
