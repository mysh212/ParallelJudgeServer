<template>
  <div class="setting-main">
    <div class="flex-container">
      <div class="left">
        <p class="section-title">{{$t('m.ChangePassword')}}</p>
        <Alert v-if="!user.has_usable_password" type="info" showIcon class="setting-content">{{$t('m.SSO_Set_Password_Hint')}}</Alert>
        <Form class="setting-content" ref="formPassword" :model="formPassword" :rules="rulePassword">
          <FormItem v-if="user.has_usable_password" label="Old Password" prop="old_password">
            <Input v-model="formPassword.old_password" type="password"/>
          </FormItem>
          <FormItem label="New Password" prop="new_password">
            <Input v-model="formPassword.new_password" type="password"/>
          </FormItem>
          <FormItem label="Confirm New Password" prop="again_password">
            <Input v-model="formPassword.again_password" type="password"/>
          </FormItem>
          <FormItem v-if="visible.tfaRequired" label="Two Factor Auth" prop="tfa_code">
            <Input v-model="formPassword.tfa_code"/>
          </FormItem>
          <FormItem v-if="visible.passwordAlert">
            <Alert type="success">You will need to login again after 5 seconds..</Alert>
          </FormItem>
          <Button type="primary" @click="changePassword">{{$t('m.Update_Password')}}</Button>
        </Form>
      </div>

      <div class="middle separator"></div>

      <div class="right">
        <p class="section-title">{{$t('m.ChangeEmail')}}</p>
        <Form class="setting-content" ref="formEmail" :model="formEmail" :rules="ruleEmail">
          <FormItem label="Current Password" prop="password">
            <Input v-model="formEmail.password" type="password"/>
          </FormItem>
          <FormItem label="Old Email">
            <Input v-model="formEmail.old_email" disabled/>
          </FormItem>
          <FormItem label="New Email" prop="new_email">
            <Input v-model="formEmail.new_email"/>
          </FormItem>
          <FormItem v-if="visible.tfaRequired" label="Two Factor Auth" prop="tfa_code">
            <Input v-model="formEmail.tfa_code"/>
          </FormItem>
          <Button type="primary" @click="changeEmail">{{$t('m.ChangeEmail')}}</Button>
        </Form>
      </div>
    </div>

    <div class="flex-container sso-setting" v-if="website.oidc_enabled">
      <div class="left">
        <p class="section-title">{{$t('m.SSO_Account')}}</p>
        <div class="setting-content">
          <Alert v-if="user.is_oidc_bound" type="success" showIcon>{{$t('m.SSO_Linked')}}</Alert>
          <Alert v-else type="info" showIcon>{{$t('m.SSO_Not_Linked')}}</Alert>
          <p class="sso-desc">{{$t('m.SSO_Link_Desc')}}</p>
          <Button v-if="!user.is_oidc_bound" type="primary" :loading="loading.btnSSO" @click="linkSSO">{{$t('m.Link_SSO')}}</Button>
          <template v-else-if="user.has_usable_password">
            <Input v-model="formUnlink.password" type="password"
                   :placeholder="$t('m.SSO_Current_Password')" style="width: 250px"/>
            <Button type="error" :loading="loading.btnUnlinkSSO" @click="unlinkSSO">{{$t('m.Unlink_SSO')}}</Button>
          </template>
          <p v-else class="sso-desc">{{$t('m.SSO_Unlink_Need_Password')}}</p>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
  import api from '@oj/api'
  import { mapState } from 'vuex'
  import { FormMixin } from '@oj/components/mixins'

  export default {
    mixins: [FormMixin],
    data () {
      const oldPasswordCheck = [{required: true, trigger: 'blur'}]
      const tfaCheck = [{required: true, trigger: 'change'}]
      return {
        loading: {
          btnPassword: false,
          btnEmail: false,
          btnSSO: false,
          btnUnlinkSSO: false
        },
        visible: {
          passwordAlert: false,
          emailAlert: false,
          tfaRequired: false
        },
        formPassword: {
          tfa_code: '',
          old_password: '',
          new_password: '',
          again_password: ''
        },
        formEmail: {
          tfa_code: '',
          password: '',
          old_email: '',
          new_email: ''
        },
        formUnlink: {
          password: ''
        },
        ruleEmail: {
          password: oldPasswordCheck,
          new_email: [{required: true, type: 'email', trigger: 'change'}],
          tfa_code: tfaCheck
        }
      }
    },
    computed: {
      ...mapState(['website']),
      user () {
        return this.$store.getters.user
      },
      rulePassword () {
        const CheckAgainPassword = (rule, value, callback) => {
          if (value !== this.formPassword.new_password) {
            callback(new Error('password does not match'))
          }
          callback()
        }
        const CheckNewPassword = (rule, value, callback) => {
          if (this.formPassword.old_password && this.formPassword.old_password === value) {
            callback(new Error('The new password doesn\'t change'))
          } else {
            this.$refs.formPassword.validateField('again_password')
          }
          callback()
        }
        const rules = {
          new_password: [{required: true, trigger: 'blur', min: 6, max: 20}],
          again_password: [{required: true, validator: CheckAgainPassword, trigger: 'change'}],
          tfa_code: [{required: true, trigger: 'change'}]
        }
        if (this.user.has_usable_password) {
          rules.old_password = [{required: true, trigger: 'blur'}]
          rules.new_password.push({validator: CheckNewPassword, trigger: 'blur'})
        }
        return rules
      }
    },
    watch: {
      // after a reload of the page the user is only known later
      '$store.getters.user.email': {
        immediate: true,
        handler (email) {
          this.formEmail.old_email = email || ''
        }
      }
    },
    methods: {
      changePassword () {
        this.validateForm('formPassword').then(valid => {
          this.loading.btnPassword = true
          let data = Object.assign({}, this.formPassword)
          delete data.again_password
          if (!this.visible.tfaRequired) {
            delete data.tfa_code
          }
          api.changePassword(data).then(res => {
            this.loading.btnPassword = false
            this.visible.passwordAlert = true
            this.$success('Update password successfully')
            setTimeout(() => {
              this.visible.passwordAlert = false
              this.$router.push({name: 'logout'})
            }, 5000)
          }, res => {
            if (res.data.data === 'tfa_required') {
              this.visible.tfaRequired = true
            }
            this.loading.btnPassword = false
          })
        })
      },
      changeEmail () {
        this.validateForm('formEmail').then(valid => {
          this.loading.btnEmail = true
          let data = Object.assign({}, this.formEmail)
          if (!this.visible.tfaRequired) {
            delete data.tfa_code
          }
          api.changeEmail(data).then(res => {
            this.loading.btnEmail = false
            this.visible.emailAlert = true
            this.$success('Change email successfully')
            this.$refs.formEmail.resetFields()
            this.$store.dispatch('getProfile')
          }, res => {
            this.loading.btnEmail = false
            if (res.data.data === 'tfa_required') {
              this.visible.tfaRequired = true
            }
          })
        })
      },
      linkSSO () {
        this.loading.btnSSO = true
        api.getOIDCLoginURL(true).then(res => {
          window.location.href = res.data.data.url
        }).catch(() => {
          this.loading.btnSSO = false
        })
      },
      unlinkSSO () {
        if (!this.formUnlink.password) {
          this.$warning(this.$i18n.t('m.SSO_Current_Password'))
          return
        }
        this.loading.btnUnlinkSSO = true
        api.unlinkSSO(this.formUnlink.password).then(() => {
          this.loading.btnUnlinkSSO = false
          this.formUnlink.password = ''
          this.$success(this.$i18n.t('m.SSO_Unlink_Success'))
          this.$store.dispatch('getProfile')
        }).catch(() => {
          this.loading.btnUnlinkSSO = false
        })
      }
    }
  }
</script>

<style lang="less" scoped>

  .flex-container {
    justify-content: flex-start;
    .left {
      flex: 1 0;
      width: 250px;
      padding-right: 5%;
    }
    > .middle {
      flex: none;
    }
    .right {
      flex: 1 0;
      width: 250px;
    }
  }
  .sso-setting {
    margin-top: 20px;
  }
  .sso-desc {
    margin: 10px 0 16px;
    color: #80848f;
  }
</style>

