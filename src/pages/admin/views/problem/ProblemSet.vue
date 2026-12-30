<template>
  <div class="view">
    <Panel :title="$t('m.Problem_Set_Folders')">
      <div slot="header">
        <el-row :gutter="20">
          <el-col :span="16">
            <el-input v-model="folderKeyword" prefix-icon="el-icon-search"
                      :placeholder="$t('m.Keywords')"></el-input>
          </el-col>
          <el-col :span="8">
            <el-button type="primary" icon="el-icon-plus" @click="openFolderDialog()">
              {{$t('m.Create_Problem_Set_Folder')}}
            </el-button>
          </el-col>
        </el-row>
      </div>
      <el-table v-loading="loadingFolder" :data="filteredFolders" style="width: 100%">
        <el-table-column prop="id" label="ID" width="80"></el-table-column>
        <el-table-column prop="name" :label="$t('m.Name')"></el-table-column>
        <el-table-column prop="description" :label="$t('m.Description')"></el-table-column>
        <el-table-column prop="order" :label="$t('m.Order')" width="90"></el-table-column>
        <el-table-column prop="visible" :label="$t('m.Visible')" width="100">
          <template slot-scope="{row}">
            <el-switch v-model="row.visible" @change="saveFolder(row)"></el-switch>
          </template>
        </el-table-column>
        <el-table-column :label="$t('m.Operation')" width="140" fixed="right">
          <template slot-scope="{row}">
            <icon-btn name="Edit" icon="edit" @click.native="openFolderDialog(row)"></icon-btn>
            <icon-btn name="Delete" icon="trash" @click.native="deleteFolder(row)"></icon-btn>
          </template>
        </el-table-column>
      </el-table>
    </Panel>

    <Panel :title="$t('m.Problem_Sets')" style="margin-top: 20px">
      <div slot="header">
        <el-row :gutter="20">
          <el-col :span="16">
            <el-input v-model="listKeyword" prefix-icon="el-icon-search"
                      :placeholder="$t('m.Keywords')"></el-input>
          </el-col>
          <el-col :span="8">
            <el-button type="primary" icon="el-icon-plus" @click="openListDialog()">
              {{$t('m.Create_Problem_Set')}}
            </el-button>
          </el-col>
        </el-row>
      </div>
      <el-table v-loading="loadingList" :data="filteredLists" style="width: 100%">
        <el-table-column prop="id" label="ID" width="80"></el-table-column>
        <el-table-column prop="title" :label="$t('m.Title')"></el-table-column>
        <el-table-column prop="folder_name" :label="$t('m.Problem_Set_Folder')">
          <template slot-scope="{row}">{{row.folder_name || '-'}}</template>
        </el-table-column>
        <el-table-column prop="problem_count" :label="$t('m.Problem_Count')" width="120"></el-table-column>
        <el-table-column prop="visible" :label="$t('m.Visible')" width="100">
          <template slot-scope="{row}">
            <el-switch v-model="row.visible" @change="saveList(row)"></el-switch>
          </template>
        </el-table-column>
        <el-table-column :label="$t('m.Operation')" width="220" fixed="right">
          <template slot-scope="{row}">
            <icon-btn name="Manage Problems" icon="bars" @click.native="openProblemsDialog(row)"></icon-btn>
            <icon-btn name="Edit" icon="edit" @click.native="openListDialog(row)"></icon-btn>
            <icon-btn name="Delete" icon="trash" @click.native="deleteList(row)"></icon-btn>
          </template>
        </el-table-column>
      </el-table>
      <div class="panel-options">
        <el-pagination class="page" layout="prev, pager, next"
                       @current-change="getLists" :page-size="pageSize" :total="total"></el-pagination>
      </div>
    </Panel>

    <el-dialog :title="folderDialogTitle" :visible.sync="showFolderDialog" width="500px">
      <el-form label-width="100px" :model="folderForm">
        <el-form-item :label="$t('m.Name')" required>
          <el-input v-model="folderForm.name"></el-input>
        </el-form-item>
        <el-form-item :label="$t('m.Description')">
          <el-input v-model="folderForm.description" type="textarea"></el-input>
        </el-form-item>
        <el-form-item :label="$t('m.Order')">
          <el-input-number v-model="folderForm.order" :min="0"></el-input-number>
        </el-form-item>
      </el-form>
      <span slot="footer">
        <cancel @click.native="showFolderDialog = false"></cancel>
        <save @click.native="saveFolder()"></save>
      </span>
    </el-dialog>

    <el-dialog :title="listDialogTitle" :visible.sync="showListDialog" width="500px">
      <el-form label-width="100px" :model="listForm">
        <el-form-item :label="$t('m.Title')" required>
          <el-input v-model="listForm.title"></el-input>
        </el-form-item>
        <el-form-item :label="$t('m.Description')">
          <el-input v-model="listForm.description" type="textarea"></el-input>
        </el-form-item>
        <el-form-item :label="$t('m.Problem_Set_Folder')">
          <el-select v-model="listForm.folder_id" clearable style="width: 100%">
            <el-option v-for="folder in folders" :key="folder.id"
                       :label="folder.name" :value="folder.id"></el-option>
          </el-select>
        </el-form-item>
      </el-form>
      <span slot="footer">
        <cancel @click.native="showListDialog = false"></cancel>
        <save @click.native="saveList()"></save>
      </span>
    </el-dialog>

    <el-dialog :title="$t('m.Manage_Problem_Set_Problems')" :visible.sync="showProblemsDialog" width="90%">
      <el-row :gutter="15">
        <el-col :span="12">
          <p class="dialog-label">{{$t('m.Problem_Set_Current_Problems')}} ({{currentProblems.length}})</p>
          <el-table v-loading="loadingProblems" :data="currentProblems" size="small" max-height="450">
            <el-table-column prop="_id" label="ID" width="90"></el-table-column>
            <el-table-column prop="title" :label="$t('m.Title')"></el-table-column>
            <el-table-column :label="$t('m.Operation')" width="150" fixed="right">
              <template slot-scope="{row, $index}">
                <el-button size="mini" :disabled="$index === 0"
                           @click="moveProblem($index, -1)">↑</el-button>
                <el-button size="mini" :disabled="$index === currentProblems.length - 1"
                           @click="moveProblem($index, 1)">↓</el-button>
                <el-button size="mini" type="danger" @click="removeProblem(row.id)">×</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-col>
        <el-col :span="12">
          <p class="dialog-label">{{$t('m.Add_Public_Problem')}}</p>
          <el-input v-model="problemKeyword" prefix-icon="el-icon-search"
                    :placeholder="$t('m.Keywords')" @keyup.enter.native="getPublicProblems(1)"></el-input>
          <el-table v-loading="loadingPublic" :data="publicProblems" size="small" max-height="400" style="margin-top: 10px">
            <el-table-column prop="_id" label="ID" width="90"></el-table-column>
            <el-table-column prop="title" :label="$t('m.Title')"></el-table-column>
            <el-table-column width="80" fixed="right">
              <template slot-scope="{row}">
                <el-button size="mini" type="primary" icon="el-icon-plus"
                           :disabled="isInCurrent(row.id)" @click="addProblem(row.id)"></el-button>
              </template>
            </el-table-column>
          </el-table>
          <el-pagination class="page" layout="prev, pager, next"
                         @current-change="getPublicProblems" :page-size="problemPageSize"
                         :total="publicTotal"></el-pagination>
        </el-col>
      </el-row>
    </el-dialog>
  </div>
</template>

<script>
  import api from '../../api.js'

  export default {
    name: 'ProblemSet',
    data () {
      return {
        folders: [],
        lists: [],
        loadingFolder: false,
        loadingList: false,
        folderKeyword: '',
        listKeyword: '',
        pageSize: 10,
        page: 1,
        total: 0,
        showFolderDialog: false,
        folderForm: {},
        showListDialog: false,
        listForm: {},
        showProblemsDialog: false,
        currentList: {},
        loadingProblems: false,
        loadingPublic: false,
        currentProblems: [],
        publicProblems: [],
        publicTotal: 0,
        problemPage: 1,
        problemPageSize: 10,
        problemKeyword: ''
      }
    },
    mounted () {
      this.getFolders()
      this.getLists(1)
    },
    computed: {
      filteredFolders () {
        return this.folders.filter(f => !this.folderKeyword ||
          f.name.toLowerCase().includes(this.folderKeyword.toLowerCase()))
      },
      filteredLists () {
        return this.lists.filter(l => !this.listKeyword ||
          l.title.toLowerCase().includes(this.listKeyword.toLowerCase()))
      },
      folderDialogTitle () {
        return this.folderForm.id ? this.$i18n.t('m.Edit_Problem_Set_Folder') : this.$i18n.t('m.Create_Problem_Set_Folder')
      },
      listDialogTitle () {
        return this.listForm.id ? this.$i18n.t('m.Edit_Problem_Set') : this.$i18n.t('m.Create_Problem_Set')
      }
    },
    methods: {
      getFolders () {
        this.loadingFolder = true
        api.getProblemListFolders().then(res => {
          this.loadingFolder = false
          this.folders = res.data.data
        }).catch(() => {
          this.loadingFolder = false
        })
      },
      getLists (page = 1) {
        this.loadingList = true
        this.page = page
        api.getProblemLists({offset: (page - 1) * this.pageSize, limit: this.pageSize}).then(res => {
          this.loadingList = false
          this.lists = res.data.data.results
          this.total = res.data.data.total
        }).catch(() => {
          this.loadingList = false
        })
      },
      openFolderDialog (folder) {
        this.folderForm = folder ? Object.assign({}, folder) : {name: '', description: '', order: 0}
        this.showFolderDialog = true
      },
      saveFolder (row) {
        const data = row ? {
          id: row.id,
          name: row.name,
          description: row.description || '',
          visible: row.visible,
          order: row.order || 0
        } : this.folderForm
        if (!data.name) {
          this.$warning(this.$i18n.t('m.Name'))
          return
        }
        const request = data.id ? api.editProblemListFolder(data) : api.createProblemListFolder(data)
        request.then(() => {
          this.showFolderDialog = false
          this.getFolders()
        }).catch(() => {
          if (row) {
            row.visible = !row.visible
          }
        })
      },
      deleteFolder (folder) {
        this.$confirm(this.$i18n.t('m.Delete_Problem_Set_Folder_Confirm'), 'confirm', {type: 'warning'}).then(() => {
          api.deleteProblemListFolder(folder.id).then(() => {
            this.folders = this.folders.filter(f => f.id !== folder.id)
            this.getLists(this.page)
          }).catch(() => {
          })
        }, () => {
        })
      },
      openListDialog (list) {
        this.listForm = list ? {
          id: list.id,
          title: list.title,
          description: list.description || '',
          folder_id: list.folder || null,
          visible: list.visible
        } : {title: '', description: '', folder_id: null}
        this.showListDialog = true
      },
      saveList (row) {
        const data = row ? {
          id: row.id,
          title: row.title,
          description: row.description || '',
          folder_id: row.folder || null,
          visible: row.visible
        } : this.listForm
        if (row) {
          api.editProblemList(data).then(() => {
            this.getLists(this.page)
          }).catch(() => {
            row.visible = !row.visible
            this.getLists(this.page)
          })
          return
        }
        if (!data.title) {
          this.$warning(this.$i18n.t('m.Title'))
          return
        }
        api.createProblemList(data).then(() => {
          this.showListDialog = false
          this.getLists(1)
        }).catch(() => {
        })
      },
      deleteList (list) {
        this.$confirm(this.$i18n.t('m.Delete_Problem_Set_Confirm'), 'confirm', {type: 'warning'}).then(() => {
          api.deleteProblemList(list.id).then(() => {
            this.getLists(this.page)
          }).catch(() => {
          })
        }, () => {
        })
      },
      openProblemsDialog (list) {
        this.currentList = list
        this.problemKeyword = ''
        this.showProblemsDialog = true
        this.getCurrentProblems()
        this.getPublicProblems(1)
      },
      getCurrentProblems () {
        this.loadingProblems = true
        api.getProblemListDetail(this.currentList.id).then(res => {
          this.loadingProblems = false
          this.currentProblems = res.data.data.problems || []
        }).catch(() => {
          this.loadingProblems = false
        })
      },
      getPublicProblems (page = 1) {
        this.loadingPublic = true
        this.problemPage = page
        api.getVisiblePublicProblems({
          offset: (page - 1) * this.problemPageSize,
          limit: this.problemPageSize,
          keyword: this.problemKeyword
        }).then(res => {
          this.loadingPublic = false
          this.publicProblems = res.data.data.results
          this.publicTotal = res.data.data.total
        }).catch(() => {
          this.loadingPublic = false
        })
      },
      isInCurrent (problemId) {
        return this.currentProblems.some(p => p.id === problemId)
      },
      addProblem (problemId) {
        api.addProblemListProblems({
          problem_list_id: this.currentList.id,
          problem_ids: [problemId]
        }).then(() => {
          this.getCurrentProblems()
          this.getLists(this.page)
        }).catch(() => {
        })
      },
      removeProblem (problemId) {
        api.deleteProblemListProblem(this.currentList.id, problemId).then(() => {
          this.getCurrentProblems()
          this.getLists(this.page)
        }).catch(() => {
        })
      },
      moveProblem (index, delta) {
        const ids = this.currentProblems.map(p => p.id)
        const target = index + delta
        if (target < 0 || target >= ids.length) return
        [ids[index], ids[target]] = [ids[target], ids[index]]
        api.setProblemListProblems({
          problem_list_id: this.currentList.id,
          problem_ids: ids
        }).then(() => {
          this.getCurrentProblems()
        }).catch(() => {
        })
      }
    },
    watch: {
      problemKeyword () {
        this.getPublicProblems(1)
      }
    }
  }
</script>

<style scoped lang="less">
  .panel-options {
    .page {
      text-align: right;
      margin-top: 10px;
    }
  }

  .dialog-label {
    font-weight: bold;
    margin-bottom: 8px;
  }

  .page {
    margin-top: 10px;
    text-align: right;
  }
</style>
