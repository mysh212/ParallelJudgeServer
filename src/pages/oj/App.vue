<template>
  <div>
    <NavBar></NavBar>
    <div class="content-app">
      <transition name="fadeInUp" mode="out-in">
        <router-view></router-view>
      </transition>
      <div class="footer">
        <a href = 'https://citrc.tw/' target = '_blank'>
          <div class = 'footer_logo'>
            <img id = footer_logo max-height = '7vh' src = '../../assets/logo.png' alt = 'CJ' />
          </div>
        </a>
        <span id = footer-text>
          <p v-html="website.website_footer"></p>
          <p>Powered by <a href="https://github.com/mysh212/ParallelJudgeServer">ysh X CITRC</a>
            <span v-if="version">&nbsp; Version: {{ version }}</span>
          </p>
        </span>
      </div>
    </div>
    <BackTop></BackTop>
  </div>
</template>

<script>
  import { mapActions, mapState } from 'vuex'
  import NavBar from '@oj/components/NavBar.vue'

  export default {
    name: 'app',
    components: {
      NavBar
    },
    data () {
      return {
        version: process.env.VERSION
      }
    },
    created () {
      try {
        document.body.removeChild(document.getElementById('app-loader'))
      } catch (e) {
      }
    },
    mounted () {
      this.getWebsiteConfig()
      this.handleOIDCCallback()
    },
    methods: {
      ...mapActions(['getWebsiteConfig', 'changeDomTitle', 'getProfile']),
      handleOIDCCallback () {
        let error = null
        let loginState = null
        const kept = []
        window.location.search.slice(1).split('&').forEach(part => {
          if (part.startsWith('oidc_error=')) {
            error = decodeURIComponent(part.slice('oidc_error='.length).replace(/\+/g, ' '))
          } else if (part.startsWith('oidc_login=')) {
            loginState = part.slice('oidc_login='.length)
          } else if (part) {
            kept.push(part)
          }
        })
        if (error === null && loginState === null) {
          return
        }
        const query = kept.join('&')
        window.history.replaceState({}, '', window.location.pathname + (query ? '?' + query : '') + window.location.hash)
        if (error !== null) {
          this.$error(error)
        } else {
          this.getProfile()
          const msg = loginState === 'linked' ? this.$i18n.t('m.SSO_Link_Success') : this.$i18n.t('m.Welcome_back')
          this.$success(msg)
        }
      }
    },
    computed: {
      ...mapState(['website'])
    },
    watch: {
      'website' () {
        this.changeDomTitle()
      },
      '$route' () {
        this.changeDomTitle()
      }
    }
  }
</script>

<style lang="less">

  * {
    -webkit-box-sizing: border-box;
    -moz-box-sizing: border-box;
    box-sizing: border-box;
  }

  a {
    text-decoration: none;
    background-color: transparent;
    &:active, &:hover {
      outline-width: 0;
    }
  }


  @media screen and (max-width: 1200px) {
  .content-app {
    margin-top: 160px;
    padding: 0 2%;
  }
}

@media screen and (min-width: 1200px) {
  .content-app {
    margin-top: 80px;
    padding: 0 2%;
  }
}
  // .footer_logo {
  //   position: absolute;
  //   left: 0px;
  //   width: 100vw;
  //   text-align: center;
  // }
  
  #footer_logo {
    max-height: 7vh;
  }

  .footer {
    margin-top: 28px;
    margin-bottom: 16px;
    text-align: center;
    font-size: small;
    color: #7d8da3;
    transition: scale 0.7s ease, filter 0.5s ease, font-weight 0.7s ease, color 0.3s ease, opacity 0.7s ease;
    scale: 95%;
    opacity: 30%;
    filter: blur(2px);
  }

  .footer:hover {
    scale: 100%;
    filter: none;
    opacity: 100%;
  }
  
  #footer-text {
    transition: filter 0.5s ease;
  }

  #footer-text:hover {
    color: #495060;
  }

</style>
